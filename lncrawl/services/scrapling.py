"""Scrapling-based fetcher service for bypassing Cloudflare protection."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
import logging
from queue import Queue
import threading
from typing import Dict, List, Optional, Union

from lncrawl.core.soup import PageSoup

logger = logging.getLogger(__name__)


class FastPathRejected(ConnectionError):
    """The lightweight transport was blocked or returned a challenge page."""


@dataclass
class _FetchJob:
    url: str
    headless: bool
    future: Future[str]


class ScraplingService:
    """Run persistent Scrapling browser sessions on dedicated worker threads.

    Playwright's synchronous API is thread-affine, so a session cannot safely be
    created in one crawler thread and used from another.  The worker pool keeps
    every browser on its owner thread while callers submit blocking fetch jobs.
    Sessions are created lazily and reused for subsequent requests.
    """

    def __init__(self, max_sessions: int = 4) -> None:
        self._max_sessions = max(1, max_sessions)
        self._job_queues: List[Queue[Optional[_FetchJob]]] = [
            Queue() for _ in range(self._max_sessions)
        ]
        self._threads: List[threading.Thread] = []
        self._affinity: Dict[int, int] = {}
        self._next_worker = 0
        self._start_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._browser_headers: Dict[str, str] = {}
        self._browser_cookies: Dict[str, str] = {}
        self._browser_state_version = 0
        self._fast_local = threading.local()
        self._fast_sessions: Dict[int, object] = {}
        self._started = False
        self._closed = False

    @property
    def enabled(self) -> bool:
        """Check if Scrapling with browser-session support is available."""
        try:
            from scrapling.fetchers import StealthySession  # noqa: F401

            return True
        except ImportError:
            return False

    @property
    def fast_path_ready(self) -> bool:
        """Whether a browser request has supplied reusable HTTP identity state."""
        with self._state_lock:
            return bool(self._browser_headers)

    @staticmethod
    def _is_challenge(content: Union[str, bytes]) -> bool:
        markers = (
            "just a moment",
            "cf-chl-",
            "enable javascript and cookies to continue",
        )
        if isinstance(content, bytes):
            sample = content[:10000].lower()
            return any(marker.encode() in sample for marker in markers)
        sample = content[:5000].lower()
        return any(marker in sample for marker in markers)

    def _capture_browser_state(self, response) -> None:
        headers = {
            str(key): str(value)
            for key, value in dict(getattr(response, "request_headers", {}) or {}).items()
            if str(key).lower() not in {"content-length", "cookie", "host"}
        }
        cookies = {}
        for cookie in getattr(response, "cookies", ()) or ():
            if isinstance(cookie, dict) and cookie.get("name"):
                cookies[str(cookie["name"])] = str(cookie.get("value", ""))
        if not headers:
            return
        with self._state_lock:
            self._browser_headers = headers
            self._browser_cookies = cookies
            self._browser_state_version += 1

    def invalidate_fast_path(self) -> None:
        """Discard browser identity after a challenge or invalid fast response."""
        with self._state_lock:
            self._browser_headers.clear()
            self._browser_cookies.clear()
            self._browser_state_version += 1

    def _ensure_workers(self) -> None:
        if self._closed:
            raise RuntimeError("Scrapling service is closed")
        if self._started:
            return

        with self._start_lock:
            if self._started:
                return
            if not self.enabled:
                raise RuntimeError(
                    "Scrapling not available; install the optional 'scrapling' dependency"
                )

            for index in range(self._max_sessions):
                thread = threading.Thread(
                    target=self._worker,
                    args=(self._job_queues[index],),
                    name=f"lncrawl_scrapling_{index + 1}",
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)
            self._started = True
            logger.info(
                "Started Scrapling pool with up to %d persistent sessions", self._max_sessions
            )

    def _worker(self, jobs: Queue[Optional[_FetchJob]]) -> None:
        from scrapling.fetchers import StealthySession

        session = None
        session_headless: Optional[bool] = None
        try:
            while True:
                job = jobs.get()
                try:
                    if job is None:
                        return
                    if not job.future.set_running_or_notify_cancel():
                        continue

                    if session is None or session_headless != job.headless:
                        if session is not None:
                            session.close()
                        session_options = dict(
                            headless=job.headless,
                            disable_resources=True,
                            block_ads=True,
                            retries=1,
                        )
                        session = StealthySession(**session_options)
                        try:
                            session.start()
                        except Exception as exc:
                            if "executable doesn't exist" not in str(exc).lower():
                                raise
                            logger.warning(
                                "Managed Chromium is missing; retrying with installed Chrome"
                            )
                            session = StealthySession(**session_options, real_chrome=True)
                            session.start()
                        session_headless = job.headless

                    logger.debug("Scrapling GET: %s", job.url)
                    response = session.fetch(job.url)
                    html = response.html_content
                    if response.status == 403 or self._is_challenge(html):
                        logger.info(
                            "Cloudflare challenge detected for %s; invoking solver", job.url
                        )
                        response = session.fetch(job.url, solve_cloudflare=True)
                        html = response.html_content
                    if response.status >= 400:
                        raise ConnectionError(
                            f"Scrapling request failed with status {response.status}: {job.url}"
                        )
                    self._capture_browser_state(response)
                    job.future.set_result(html)
                except BaseException as exc:
                    if job is not None and not job.future.done():
                        job.future.set_exception(exc)
                    # A failed Playwright operation can leave its browser context
                    # unusable. Recreate it for the next queued request.
                    if session is not None:
                        try:
                            session.close()
                        except Exception:
                            logger.debug("Failed to close broken Scrapling session", exc_info=True)
                        session = None
                        session_headless = None
                finally:
                    jobs.task_done()
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    logger.debug("Failed to close Scrapling session", exc_info=True)

    def get_html(self, url: str, headless: bool = True) -> str:
        """Fetch *url* through a persistent browser session and return HTML."""
        self._ensure_workers()
        future: Future[str] = Future()
        with self._start_lock:
            if self._closed:
                raise RuntimeError("Scrapling service is closed")
            caller_id = threading.get_ident()
            worker_index = self._affinity.get(caller_id)
            if worker_index is None:
                worker_index = self._next_worker
                self._next_worker = (self._next_worker + 1) % self._max_sessions
                self._affinity[caller_id] = worker_index
            self._job_queues[worker_index].put(_FetchJob(url=url, headless=headless, future=future))
        try:
            return future.result()
        except Exception:
            logger.error("Scrapling fetch failed for %s", url, exc_info=True)
            raise

    def get_soup(self, url: str, parser=None, headless=True):
        """Fetch a URL and return a parsed :class:`PageSoup`."""
        html = self.get_html(url, headless=headless)
        return PageSoup.create(html, parser=parser or "lxml")

    def get_fast_content(self, url: str, timeout: float = 20.0) -> bytes:
        """Reuse browser identity with curl-cffi for a low-latency HTTP request.

        A successful browser fetch must happen first.  Callers should fall back
        to :meth:`get_html` if the identity expires or the site challenges this
        lightweight request.
        """
        from curl_cffi import requests as curl_requests

        return self._request_fast_thread_local(curl_requests, url, timeout)

    def _browser_identity(self):
        with self._state_lock:
            headers = dict(self._browser_headers)
            cookies = dict(self._browser_cookies)
            state_version = self._browser_state_version
        if not headers:
            raise RuntimeError("No browser identity is available for the fast path")
        return headers, cookies, state_version

    def _request_fast_thread_local(self, curl_requests, url: str, timeout: float) -> bytes:
        headers, cookies, state_version = self._browser_identity()
        session = getattr(self._fast_local, "session", None)
        if session is None or getattr(self._fast_local, "state_version", None) != state_version:
            if session is not None:
                session.close()
            session = curl_requests.Session(impersonate="chrome")
            self._fast_local.session = session
            self._fast_local.state_version = state_version
            with self._state_lock:
                self._fast_sessions[threading.get_ident()] = session
        return self._perform_fast_request(session, url, headers, cookies, timeout)

    def _perform_fast_request(self, session, url, headers, cookies, timeout) -> bytes:
        response = session.get(
            url,
            headers=headers,
            cookies=cookies,
            timeout=timeout,
        )
        if response.status_code >= 400 or self._is_challenge(response.content):
            self.invalidate_fast_path()
            raise FastPathRejected(
                f"Fast HTTP request was challenged with status {response.status_code}: {url}"
            )
        return response.content

    def get_fast_soup(self, url: str, encoding=None, parser=None, timeout: float = 20.0):
        """Fetch using reusable browser identity and return a parsed PageSoup."""
        content = self.get_fast_content(url, timeout=timeout)
        return PageSoup.create(content, encoding=encoding, parser=parser or "lxml")

    def close(self) -> None:
        """Drain queued work and close every browser on its owner thread."""
        with self._start_lock:
            if self._closed:
                return
            self._closed = True
            threads = list(self._threads)

        for jobs in self._job_queues:
            jobs.put(None)
        for thread in threads:
            thread.join()

        self._threads.clear()
        self._affinity.clear()
        with self._state_lock:
            fast_sessions = list(self._fast_sessions.values())
            self._fast_sessions.clear()
        for fast_session in fast_sessions:
            try:
                fast_session.close()
            except Exception:
                logger.debug("Failed to close curl-cffi session", exc_info=True)
        self.invalidate_fast_path()
        logger.info("Scrapling service closed")
