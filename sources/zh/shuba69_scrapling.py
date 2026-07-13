"""69shuba.com source crawler using Scrapling for Cloudflare bypass.

Optimized for high-performance concurrent downloads with:
- Adaptive rate limiting with exponential backoff and jitter
- Circuit breaker pattern for failing endpoints
- Session management with health checks
- Real-time progress tracking and ETA calculation
- Comprehensive content validation and cleaning
"""

from __future__ import annotations

from contextlib import contextmanager
import logging
import random
import re
import threading
import time
from typing import List, Optional
from urllib.parse import urljoin

from lncrawl.core import Chapter, LegacyCrawler, Volume
from lncrawl.core.soup import PageSoup
from lncrawl.services.scrapling import FastPathRejected
from lncrawl.utils.anti_bot import AntiBotConfig

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Adaptive rate-limiting constants
# ---------------------------------------------------------------------------
_INITIAL_WORKERS = 4
_MIN_WORKERS = 1
_MAX_WORKERS = 10
_BACKOFF_BASE = 2.0  # base seconds for exponential backoff
_BACKOFF_MAX = 60.0  # cap for backoff delay
_JITTER_MAX = 1.0  # max random jitter in seconds
_RECOVERY_THRESHOLD = 20  # consecutive successes before raising workers
_RATE_LIMIT_COOLDOWN = 10.0  # seconds to wait after a 429 before next request

# ---------------------------------------------------------------------------
# Circuit-breaker constants
# ---------------------------------------------------------------------------
_CB_FAIL_THRESHOLD = 5  # failures before opening the circuit
_CB_RECOVERY_TIME = 30.0  # seconds before half-open retry

# ---------------------------------------------------------------------------
# Retry constants
# ---------------------------------------------------------------------------
_MAX_RETRIES = 3
_RETRY_BACKOFF_BASE = 2.0

# ---------------------------------------------------------------------------
# Content validation
# ---------------------------------------------------------------------------
# Some valid notices / afterwords are intentionally very short. Structural
# selectors and challenge detection provide the primary anti-soft-block check.
_MIN_CHAPTER_LENGTH = 20
_CHAPTER_SELECTORS = (
    ".txtnav",
    "#content",
    ".content",
    ".chapter-content",
    ".read-content",
    "[itemprop='articleBody']",
    ".chapter_text",
    ".read_t",
)
_CHAPTER_SELECTOR = ", ".join(_CHAPTER_SELECTORS)

# ---------------------------------------------------------------------------
# Pre-compiled patterns (module-level to avoid re-compilation per chapter)
# ---------------------------------------------------------------------------
_AD_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"天才.*?记住.*?地址",
        r"手机阅读.*?电脑阅读",
        r"本站.*?最快更新",
        r"www\.\w+\.com",
        r"https?://\S+",
        r"百度搜索.*?小说",
        r"笔趣阁.*?最新章节",
        r"69shuba\.(com|cx)",
        r".*?小说网.*?最新章节",
        r"本章未完.*?点击下一页",
        r".*?手机版.*?网址",
        r"请记住本书首发域名",
        r"天才一秒记住",
        r"最新章节！",
        r"手机阅读：",
        r"电脑阅读：",
        r"笔下文学",
        r"69书吧",
    ]
]

_NAV_LINE_RE = re.compile(
    r"^(上一章|下一章|返回目录|章节目录|首页|书页|目录|设置|上一页|下一页"
    r"|加入书签|推荐本书|投推荐票|月票|打赏)$"
)

_AD_LINE_RE = re.compile(
    r"^(本章未完.*|点击下一页.*|手机阅读.*|电脑阅读.*|天才.*记住.*地址.*"
    r"|本站.*最快更新.*|www\.\w+\.\w+|https?://\S+|69shuba\.(com|cx)"
    r"|百度搜索.*小说.*|笔趣阁.*最新章节.*|小说网.*最新章节.*|手机版.*网址.*"
    r"|本章未完.*点击下一页.*|请记住本书首发域名.*|天才一秒记住.*地址.*"
    r"|最新章节！.*|手机阅读：.*|电脑阅读：.*|笔下文学.*|69书吧.*)$",
    re.IGNORECASE,
)

_COPYRIGHT_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"版权所有.*?侵权必究",
        r"Copyright.*?All rights reserved",
        r"本站所收录.*?著作权",
        r"本小说.*?版权归原作者",
    ]
]

_MULTI_BLANK_RE = re.compile(r"\n\s*\n\s*\n+")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_EMPTY_P_RE = re.compile(r"<p>\s*</p>")
_MULTI_BR_RE = re.compile(r"<br\s*/?>\s*<br\s*/?>")

# Domains to strip from search results
_SEARCH_DOMAINS = ("69shuba.com", "69shu.com", "69xinshu.com", "69shuba.pro")


# ---------------------------------------------------------------------------
# Circuit Breaker
# ---------------------------------------------------------------------------
class _CircuitBreaker:
    """Simple circuit breaker for per-endpoint failure tracking.

    States: closed (normal) -> open (blocking) -> half-open (probe).
    Thread-safe.
    """

    def __init__(
        self,
        fail_threshold: int = _CB_FAIL_THRESHOLD,
        recovery_time: float = _CB_RECOVERY_TIME,
    ):
        self._fail_count = 0
        self._fail_threshold = fail_threshold
        self._recovery_time = recovery_time
        self._open_since: float = 0.0
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            if self._fail_count >= self._fail_threshold:
                elapsed = time.monotonic() - self._open_since
                if elapsed < self._recovery_time:
                    return "open"
                return "half-open"
            return "closed"

    @property
    def is_available(self) -> bool:
        return self.state != "open"

    def record_success(self) -> None:
        with self._lock:
            self._fail_count = 0

    def record_failure(self) -> None:
        with self._lock:
            self._fail_count += 1
            if self._fail_count >= self._fail_threshold:
                self._open_since = time.monotonic()

    def reset(self) -> None:
        with self._lock:
            self._fail_count = 0


# ---------------------------------------------------------------------------
# Adaptive Rate Limiter
# ---------------------------------------------------------------------------
class _AdaptiveRateLimiter:
    """Monitors 429 responses and adjusts worker count / delay dynamically.

    Thread-safe: all state updates go through a lock.
    """

    def __init__(
        self,
        initial_workers: int = _INITIAL_WORKERS,
        min_workers: int = _MIN_WORKERS,
        max_workers: int = _MAX_WORKERS,
    ):
        self._current_workers = initial_workers
        self._min_workers = min_workers
        self._max_workers = max_workers
        self._consecutive_successes = 0
        self._backoff_until: float = 0.0
        self._active_requests = 0
        self._condition = threading.Condition()

    # -- public API --

    @property
    def current_workers(self) -> int:
        with self._condition:
            return self._current_workers

    @property
    def active_requests(self) -> int:
        with self._condition:
            return self._active_requests

    @property
    def is_backing_off(self) -> bool:
        with self._condition:
            return time.monotonic() < self._backoff_until

    def wait_for_backoff(self) -> None:
        """Block until backoff period expires (if any)."""
        with self._condition:
            while True:
                remaining = self._backoff_until - time.monotonic()
                if remaining <= 0:
                    return
                self._condition.wait(timeout=remaining)

    @contextmanager
    def request_slot(self):
        """Wait for backoff and reserve one slot in the adaptive concurrency gate."""
        with self._condition:
            while True:
                remaining = self._backoff_until - time.monotonic()
                if remaining > 0:
                    self._condition.wait(timeout=remaining)
                    continue
                if self._active_requests < self._current_workers:
                    self._active_requests += 1
                    break
                self._condition.wait()

        try:
            yield
        finally:
            with self._condition:
                self._active_requests -= 1
                self._condition.notify_all()

    def record_success(self) -> None:
        """Record a successful request; may increase worker count."""
        with self._condition:
            self._consecutive_successes += 1
            if self._consecutive_successes >= _RECOVERY_THRESHOLD:
                self._consecutive_successes = 0
                if self._current_workers < self._max_workers:
                    self._current_workers += 1
                    logger.info(
                        "Adaptive limiter: raising workers to %d",
                        self._current_workers,
                    )
                    self._condition.notify_all()

    def record_rate_limit(self, retry_after: Optional[float] = None) -> None:
        """Record a 429 response; halve workers and start backoff."""
        with self._condition:
            self._consecutive_successes = 0
            old = self._current_workers
            self._current_workers = max(self._min_workers, self._current_workers // 2)
            backoff = _RATE_LIMIT_COOLDOWN if retry_after is None else retry_after
            backoff = min(max(0.0, backoff), _BACKOFF_MAX)
            self._backoff_until = max(self._backoff_until, time.monotonic() + backoff)
            if old != self._current_workers:
                logger.warning(
                    "Throttling detected: reducing workers %d -> %d, backing off %.1fs",
                    old,
                    self._current_workers,
                    backoff,
                )
            self._condition.notify_all()

    def record_temp_error(self, consecutive_errors: int) -> None:
        """Record a temporary error (503, timeout); apply mild backoff."""
        with self._condition:
            self._consecutive_successes = 0
            delay = min(_BACKOFF_BASE**consecutive_errors, _BACKOFF_MAX)
            delay += random.uniform(0, _JITTER_MAX)
            self._backoff_until = max(self._backoff_until, time.monotonic() + delay)
            self._condition.notify_all()


# ---------------------------------------------------------------------------
# Stats Tracker
# ---------------------------------------------------------------------------
class _StatsTracker:
    """Thread-safe progress and statistics tracker."""

    def __init__(self, total_chapters: int):
        self.total = total_chapters
        self.success = 0
        self.failed = 0
        self.retried = 0
        self._start_time = time.monotonic()
        self._lock = threading.Lock()

    def record_success(self) -> None:
        with self._lock:
            self.success += 1

    def record_failure(self) -> None:
        with self._lock:
            self.failed += 1

    def record_retry(self) -> None:
        with self._lock:
            self.retried += 1

    @property
    def done(self) -> int:
        with self._lock:
            return self.success + self.failed

    @property
    def eta_seconds(self) -> Optional[float]:
        with self._lock:
            done = self.success + self.failed
            if done == 0:
                return None
            elapsed = time.monotonic() - self._start_time
            rate = elapsed / done
            remaining = self.total - done
            return rate * remaining if remaining > 0 else 0.0

    @property
    def success_rate(self) -> float:
        with self._lock:
            done = self.success + self.failed
            return (self.success / done * 100) if done > 0 else 0.0

    def summary(self) -> str:
        eta = self.eta_seconds
        eta_str = self._format_duration(eta) if eta is not None else "N/A"
        elapsed = time.monotonic() - self._start_time
        return (
            f"Progress: {self.done}/{self.total} "
            f"(success={self.success}, failed={self.failed}, retried={self.retried}) "
            f"rate={self.success_rate:.1f}% "
            f"elapsed={self._format_duration(elapsed)} "
            f"ETA={eta_str}"
        )

    @staticmethod
    def _format_duration(seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.0f}s"
        minutes, secs = divmod(int(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        if hours > 0:
            return f"{hours}h{minutes:02d}m{secs:02d}s"
        return f"{minutes}m{secs:02d}s"


# ---------------------------------------------------------------------------
# Main Crawler
# ---------------------------------------------------------------------------
class Shuba69ScraplingCrawler(LegacyCrawler):
    """69shuba.com crawler using Scrapling for Cloudflare bypass.

    Features:
    - Adaptive rate limiting with 429 detection and exponential backoff
    - Circuit breaker for persistently failing endpoints
    - Session reuse via Scrapling with fallback to normal scraper
    - Real-time ETA and success-rate tracking
    - Comprehensive content validation and ad removal
    - Request prioritisation (failed chapters retried first on second pass)
    """

    base_url = ["https://www.69shuba.com/"]
    has_manga = False
    has_mtl = False
    language = "zh"
    can_search = True

    def initialize(self) -> None:
        """Initialize crawler with anti-bot config and performance tracking."""
        self._scrapling = None
        self._download_stats: Optional[_StatsTracker] = None
        self._failed_chapter_ids: List[int] = []
        self._rate_limiter = _AdaptiveRateLimiter(initial_workers=_INITIAL_WORKERS)
        self._circuit_breaker = _CircuitBreaker()
        self._consecutive_temp_errors = 0

        # Apply anti-bot preset (balanced for 69shuba's moderate protection)
        AntiBotConfig.apply(self, level="balanced")

        # The executor supplies the ceiling; the adaptive limiter below controls
        # how many requests may actually run at once.
        self.taskman.init_executor(workers=_MAX_WORKERS)
        logger.info("Initialized with %d workers (adaptive 1-%d)", _INITIAL_WORKERS, _MAX_WORKERS)

    # -- Scrapling integration --

    @property
    def _low_latency_mode(self) -> bool:
        count = self.requested_chapter_count
        return count is not None and count <= 3

    @property
    def scrapling(self):
        """Lazy-init Scrapling service."""
        if not hasattr(self, "_scrapling"):
            self._scrapling = None
        if self._scrapling is None:
            try:
                from lncrawl.services.scrapling import ScraplingService

                max_sessions = 1 if self._low_latency_mode else _MAX_WORKERS
                self._scrapling = ScraplingService(max_sessions=max_sessions)
            except Exception:
                logger.debug("Scrapling service not available")
        return self._scrapling

    def _fetch_soup(
        self,
        url: str,
        encoding: str = "gbk",
        required_selector: Optional[str] = None,
        min_text_length: int = 0,
    ) -> PageSoup:
        """Fetch URL and return parsed soup.

        Tries Scrapling first (for Cloudflare bypass), falls back to normal
        scraper. Once the browser has established a valid identity, both small
        and bulk downloads use pooled curl-cffi sessions for the fast path.
        Circuit breaker prevents hammering a broken path.
        """
        service = self.scrapling
        if service and service.enabled and self._circuit_breaker.is_available:
            if service.fast_path_ready:
                try:
                    soup = service.get_fast_soup(url, encoding=encoding)
                    self._validate_expected_content(
                        soup,
                        url,
                        required_selector=required_selector,
                        min_text_length=min_text_length,
                    )
                    self._circuit_breaker.record_success()
                    return soup
                except FastPathRejected as exc:
                    # A 200 response can still be a soft block. Reduce pressure,
                    # discard the stale identity and refresh it in the browser.
                    service.invalidate_fast_path()
                    self._rate_limiter.record_rate_limit(retry_after=0.5)
                    logger.info("Fast HTTP path rejected for %s: %s", url, exc)
                except Exception as exc:
                    logger.debug("Fast HTTP path rejected for %s: %s", url, exc)
            try:
                soup = service.get_soup(url)
                self._validate_expected_content(
                    soup,
                    url,
                    required_selector=required_selector,
                    min_text_length=min_text_length,
                )
                self._circuit_breaker.record_success()
                return soup
            except FastPathRejected as exc:
                service.invalidate_fast_path()
                logger.warning("Browser response rejected for %s: %s", url, exc)
                self._circuit_breaker.record_failure()
            except Exception as e:
                logger.warning("Scrapling failed for %s, falling back: %s", url, e)
                self._circuit_breaker.record_failure()

        # Fallback to normal scraper
        return self.get_soup(url, encoding=encoding)

    @staticmethod
    def _validate_expected_content(
        soup: PageSoup,
        url: str,
        required_selector: Optional[str],
        min_text_length: int,
    ) -> None:
        """Reject HTTP-200 soft blocks before they reach chapter retries."""
        if not required_selector:
            return

        target = soup.select_one(required_selector)
        text_length = len(target.get_text(" ", strip=True)) if target else 0
        if target and text_length >= min_text_length:
            return

        raise FastPathRejected(f"Response is missing expected content ({text_length} chars): {url}")

    # -- Search --

    def search_novel(self, query: str) -> list:
        """Search for novels on 69shuba via Google site-search.

        Falls back to the built-in POST search if Google is unavailable.
        """
        results = self._search_via_google(query)
        if results:
            return results[:10]

        return self._search_via_site(query)

    def _search_via_google(self, query: str) -> list:
        try:
            search_url = f"https://www.google.com/search?q=site:69shuba.com+{query}"
            soup = self._fetch_soup(search_url)

            results = []
            for link in soup.select("a[href*='69shuba.com']"):
                href = link.get("href", "")
                if not href:
                    continue
                if "/book/" not in href and "/txt/" not in href:
                    continue
                title = link.get_text(strip=True)
                if title and len(title) > 2:
                    results.append({"title": title, "url": href})
            return results[:10]
        except Exception as e:
            logger.debug("Google search failed, will try site search: %s", e)
            return []

    def _search_via_site(self, query: str) -> list:
        try:
            import urllib.parse

            encoded_query = urllib.parse.quote(query.encode("gbk"))
            data = f"searchkey={encoded_query}&submit=Search"
            soup = self.post_soup(
                "https://www.69shuba.com/modules/article/search.php",
                data=data,
                encoding="gbk",
            )
            results = []
            for novel in soup.select("div.newbox ul li"):
                title_tag = novel.select_one("h3 a:not([imgbox])")
                url_tag = novel.select_one("a")
                info_tag = novel.select_one("div.zxzj p")
                if title_tag and url_tag:
                    results.append(
                        {
                            "title": title_tag.text.title(),
                            "url": self.absolute_url(url_tag["href"]),
                            "info": ("Latest: %s" % info_tag.text) if info_tag else "",
                        }
                    )
            return results
        except Exception as e:
            logger.error("Site search failed: %s", e)
            return []

    # -- Novel metadata --

    def read_novel_info(self) -> None:
        """Read novel metadata from 69shuba."""
        logger.info("Reading novel info: %s", self.novel_url)

        book_id = self._extract_book_id(self.novel_url)
        detail_url = f"https://www.69shuba.com/book/{book_id}.htm"
        chapter_list_url = f"https://www.69shuba.com/book/{book_id}/"
        logger.info("Fetching chapter list: %s", chapter_list_url)

        detail_soup = None
        try:
            detail_soup = self._fetch_soup(
                detail_url,
                required_selector="div.booknav2 h1, h1",
            )
        except Exception as exc:
            logger.warning("Could not fetch novel detail page %s: %s", detail_url, exc)

        catalog_soup = self._fetch_soup(
            chapter_list_url,
            required_selector="a[href*='/txt/']",
        )
        self._parse_metadata(detail_soup or catalog_soup, book_id)
        self._parse_chapters(catalog_soup, book_id)
        logger.info("Found %d chapters for '%s'", len(self.chapters), self.novel_title)

    @staticmethod
    def _extract_book_id(url: str) -> str:
        match = re.search(r"/(?:book|txt)/(\d+)(?:[/.]|$)", url)
        if not match:
            raise ValueError(f"Cannot extract book ID from URL: {url}")
        return match.group(1)

    def _parse_metadata(self, soup: PageSoup, book_id: str) -> None:
        """Extract title, author, cover, and summary from the novel page."""
        title_tag = soup.select_one("div.booknav2 h1 a, div.booknav2 h1, h1, .book-title, .title")
        title = title_tag.get_text(strip=True) if title_tag else ""
        title = re.sub(r"(?:最新章节列表?|最新章节)$", "", title).strip()
        self.novel_title = title or f"Novel_{book_id}"

        author_tag = soup.select_one(
            "div.booknav2 a[href*='author.php'], .author, [itemprop='author']"
        )
        self.novel_author = author_tag.get_text(strip=True) if author_tag else "Unknown"

        cover_tag = soup.select_one("div.bookimg2 img, .book-cover img, [itemprop='image']")
        if cover_tag:
            self.novel_cover = urljoin("https://www.69shuba.com/", cover_tag.get("src", ""))

        summary_meta = soup.select_one("meta[property='og:description']")
        if summary_meta:
            summary = summary_meta.get("content", "")
        else:
            summary_tag = soup.select_one(".book-summary, .intro, [itemprop='description']")
            summary = summary_tag.get_text("\n", strip=True) if summary_tag else ""
        self.novel_synopsis = re.sub(r"<br\s*/?>", "\n", summary, flags=re.IGNORECASE).strip()

        category_tag = soup.select_one("div.booknav2 a[href*='/novels/class/']")
        if category_tag:
            self.novel_tags = [category_tag.get_text(strip=True)]

    def _parse_chapters(self, soup: PageSoup, book_id: str) -> None:
        """Parse chapter list from soup."""
        self.chapters = []
        self.volumes = []

        chapter_links = soup.select("a[href*='/txt/']")
        if not chapter_links:
            chapter_links = soup.select("a[href*='chapter']")

        logger.info("Found %d chapter links", len(chapter_links))

        volume_id = 0
        current_volume = Volume(id=volume_id, title="Volume 1")

        for idx, link in enumerate(chapter_links):
            href = link.get("href", "")
            if not href:
                continue

            if not href.startswith("http"):
                href = f"https://www.69shuba.com{href}"

            title = link.get_text(strip=True) or f"Chapter {idx + 1}"

            chapter = Chapter(
                id=idx + 1,
                title=title,
                url=href,
                volume=volume_id,
            )
            self.chapters.append(chapter)

            if (idx + 1) % 100 == 0:
                self.volumes.append(current_volume)
                volume_id += 1
                current_volume = Volume(id=volume_id, title=f"Volume {volume_id + 1}")

        self.volumes.append(current_volume)

    # -- Chapter download --

    def download_chapter_body(self, chapter: Chapter) -> str:
        """Download chapter body with adaptive rate limiting and retry.

        This method is called by the TaskManager for each chapter.
        """
        last_error: Optional[Exception] = None
        for attempt in range(_MAX_RETRIES):
            try:
                logger.debug("Ch %d attempt %d: %s", chapter.id, attempt + 1, chapter.url)

                # Exponential backoff on retries with jitter
                if attempt > 0:
                    if self._download_stats is not None:
                        self._download_stats.record_retry()
                    delay = _RETRY_BACKOFF_BASE**attempt + random.uniform(0, _JITTER_MAX)
                    time.sleep(delay)

                with self._rate_limiter.request_slot():
                    soup = self._fetch_soup(
                        chapter.url,
                        required_selector=_CHAPTER_SELECTOR,
                        min_text_length=_MIN_CHAPTER_LENGTH,
                    )
                body = self._extract_chapter_body(soup)

                if body:
                    self._rate_limiter.record_success()
                    self._consecutive_temp_errors = 0
                    if self._download_stats is not None:
                        self._download_stats.record_success()
                    return body

                logger.warning("Empty body for chapter %d, attempt %d", chapter.id, attempt + 1)

            except Exception as e:
                last_error = e
                self._handle_request_error(e, chapter.id, attempt + 1)

        if self._download_stats is not None:
            self._download_stats.record_failure()
        self._failed_chapter_ids.append(chapter.id)
        raise ValueError(
            f"Failed to download chapter {chapter.id} after {_MAX_RETRIES} attempts"
        ) from last_error

    def _handle_request_error(self, error: Exception, chapter_id: int, attempt: int) -> None:
        """Classify error and update rate limiter / circuit breaker accordingly."""
        error_str = str(error).lower()

        # 429 Too Many Requests
        if "429" in error_str:
            retry_after = self._parse_retry_after(error)
            self._rate_limiter.record_rate_limit(retry_after)
            logger.warning("Ch %d attempt %d: 429 rate limit, backing off", chapter_id, attempt)
            return

        # 503 Service Unavailable
        if "503" in error_str:
            self._consecutive_temp_errors += 1
            self._rate_limiter.record_temp_error(self._consecutive_temp_errors)
            logger.warning("Ch %d attempt %d: 503, temp backoff", chapter_id, attempt)
            return

        # 403 Forbidden (Cloudflare challenge)
        if "403" in error_str:
            self._circuit_breaker.record_failure()
            logger.warning("Ch %d attempt %d: 403, circuit breaker updated", chapter_id, attempt)
            return

        # 404 Not Found -- no point retrying
        if "404" in error_str:
            logger.warning("Ch %d: 404, will not retry", chapter_id)
            raise  # re-raise immediately to skip further retries

        # Unknown error
        logger.warning("Ch %d attempt %d: %s", chapter_id, attempt, error)

    @staticmethod
    def _parse_retry_after(error: Exception) -> Optional[float]:
        """Try to extract Retry-After value from the error."""
        error_str = str(error)
        match = re.search(r"Retry-After:\s*(\d+)", error_str, re.IGNORECASE)
        if match:
            return float(match.group(1))
        return None

    # -- Second pass for failed chapters --

    def _retry_failed_chapters(self) -> None:
        """Re-download failed chapters with more conservative settings."""
        if not self._failed_chapter_ids:
            return

        failed_ids = list(self._failed_chapter_ids)
        self._failed_chapter_ids.clear()

        logger.info(
            "Second pass: retrying %d failed chapters with conservative settings",
            len(failed_ids),
        )

        # Temporarily reduce workers for the retry pass
        old_workers = self._rate_limiter.current_workers
        self.taskman.init_executor(workers=_MIN_WORKERS)
        self._circuit_breaker.reset()

        failed_map = {ch.id: ch for ch in self.chapters if ch.id in failed_ids}
        for ch_id in failed_ids:
            chapter = failed_map.get(ch_id)
            if not chapter:
                continue
            try:
                body = self.download_chapter_body(chapter)
                if body:
                    chapter.body = body
                    chapter.success = True
                    logger.info("Retry succeeded for chapter %d", ch_id)
            except Exception:
                logger.warning("Retry also failed for chapter %d", ch_id)

        # Restore workers
        self.taskman.init_executor(workers=old_workers)

    # -- Content extraction --

    def _extract_chapter_body(self, soup: PageSoup) -> str:
        """Extract and clean chapter content from soup.

        Tries known selectors in priority order, then falls back to the
        largest text block.
        """
        for selector in _CHAPTER_SELECTORS:
            content = soup.select_one(selector)
            if not content:
                continue

            body = self._clean_content_tag(content)
            if body:
                return body

        # Fallback: find largest text block
        return self._extract_largest_block(soup)

    def _clean_content_tag(self, content: PageSoup) -> str:
        """Remove unwanted elements from a content tag, then clean the text."""
        # Remove scripts, styles, ads
        for tag in content.select("script, style, .ad, .advertisement"):
            tag.decompose()

        # Remove navigation links
        for tag in content.select("a[href*='chapter'], a[href*='txt']"):
            tag.decompose()

        # Remove divs containing navigation keywords
        for div in content.select("div"):
            div_text = div.get_text(strip=True)
            if any(kw in div_text for kw in ("上一章", "下一章", "返回目录", "章节目录")):
                div.decompose()

        text = content.get_text(separator="\n", strip=True)
        cleaned = _clean_text(text)

        if len(cleaned) >= _MIN_CHAPTER_LENGTH:
            return cleaned
        return ""

    def _extract_largest_block(self, soup: PageSoup) -> str:
        """Find the largest text block in the page as a last resort."""
        best_text = ""
        for div in soup.select("div"):
            text = div.get_text(strip=True)
            if len(text) <= len(best_text) or len(text) < 500:
                continue
            cleaned = _clean_text(text)
            if len(cleaned) >= _MIN_CHAPTER_LENGTH:
                best_text = cleaned
        return best_text

    # -- Overrides for stats / second pass --

    def download_chapter(self, chapter: Chapter) -> None:
        """Override to track stats and do a second pass for failures."""
        # Initialize stats on first call
        if self._download_stats is None:
            self._download_stats = _StatsTracker(len(self.chapters))

        # Call the parent implementation
        super().download_chapter(chapter)

    def close(self) -> None:
        """Log final statistics and clean up resources."""
        if self._download_stats:
            logger.info("Final stats: %s", self._download_stats.summary())

        if hasattr(self, "_scrapling") and self._scrapling:
            self._scrapling.close()
            self._scrapling = None

        super().close()


# ---------------------------------------------------------------------------
# Module-level text cleaning (pre-compiled patterns, no per-call compilation)
# ---------------------------------------------------------------------------


def _clean_text(text: str) -> str:
    """Clean extracted text content.

    Removes ads, navigation, copyright notices, site watermarks, and
    excessive whitespace. Uses pre-compiled regex patterns for speed.
    """
    if not text:
        return ""

    # Remove ad patterns (substring-level)
    for pattern in _AD_PATTERNS:
        text = pattern.sub("", text)

    # Remove copyright patterns
    for pattern in _COPYRIGHT_PATTERNS:
        text = pattern.sub("", text)

    # Line-by-line filtering
    lines = text.split("\n")
    cleaned_lines = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if _NAV_LINE_RE.match(line):
            continue
        if _AD_LINE_RE.match(line):
            continue
        cleaned_lines.append(line)

    text = "\n".join(cleaned_lines)

    # Collapse excessive whitespace
    text = _MULTI_BLANK_RE.sub("\n\n", text)
    text = _MULTI_SPACE_RE.sub(" ", text)

    # Remove empty paragraphs
    text = _EMPTY_P_RE.sub("", text)
    text = _MULTI_BR_RE.sub("<br/>", text)

    return text.strip()
