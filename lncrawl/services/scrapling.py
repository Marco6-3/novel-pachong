"""Scrapling-based fetcher service for bypassing Cloudflare protection."""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
import logging
from queue import Queue
import threading
from typing import Dict, List, Optional

from lncrawl.core.soup import PageSoup

logger = logging.getLogger(__name__)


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
                    challenge_text = html[:5000].lower()
                    if response.status == 403 or any(
                        marker in challenge_text
                        for marker in (
                            "just a moment",
                            "cf-chl-",
                            "enable javascript and cookies to continue",
                        )
                    ):
                        logger.info(
                            "Cloudflare challenge detected for %s; invoking solver", job.url
                        )
                        response = session.fetch(job.url, solve_cloudflare=True)
                        html = response.html_content
                    if response.status >= 400:
                        raise ConnectionError(
                            f"Scrapling request failed with status {response.status}: {job.url}"
                        )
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
        logger.info("Scrapling service closed")
