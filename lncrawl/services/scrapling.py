"""Scrapling-based fetcher service for bypassing Cloudflare protection."""

from __future__ import annotations

import logging
from typing import Optional

from lncrawl.core.soup import PageSoup

logger = logging.getLogger(__name__)


class ScraplingService:
    """Wraps Scrapling's StealthyFetcher for Cloudflare bypass.

    Uses persistent browser session for efficiency.
    """

    def __init__(self) -> None:
        self._fetcher = None
        self._session_id: Optional[str] = None

    @property
    def fetcher(self):
        """Lazy-init the StealthyFetcher."""
        if self._fetcher is None:
            try:
                from scrapling import StealthyFetcher

                self._fetcher = StealthyFetcher()
                logger.info("Scrapling StealthyFetcher initialized")
            except ImportError:
                logger.warning(
                    "Scrapling not installed. Install with: uv pip install scrapling[all]"
                )
                return None
        return self._fetcher

    @property
    def session_id(self) -> Optional[str]:
        """Get or create a persistent browser session."""
        if self._session_id is None and self.fetcher is not None:
            try:
                # Create a new session by making an initial request
                # The session will be reused for subsequent requests
                logger.info("Scrapling session will be created on first request")
            except Exception as e:
                logger.warning(f"Failed to create Scrapling session: {e}")
        return self._session_id

    @property
    def enabled(self) -> bool:
        """Check if Scrapling is available."""
        try:
            from scrapling import StealthyFetcher  # noqa: F401

            return True
        except ImportError:
            return False

    def get_html(self, url: str, headless: bool = True) -> str:
        """Fetch a URL and return HTML content.

        Args:
            url: The URL to fetch
            headless: Whether to run browser in headless mode

        Returns:
            HTML content as string

        Raises:
            ConnectionError: If fetch fails
            RuntimeError: If Scrapling not available
        """
        if not self.fetcher:
            raise RuntimeError("Scrapling not available")

        try:
            logger.debug(f"Scrapling GET: {url}")
            resp = self.fetcher.fetch(url, headless=headless)

            if resp.status >= 400:
                raise ConnectionError(f"Scrapling request failed with status {resp.status}: {url}")

            # Update session ID if returned
            if hasattr(resp, "session_id") and resp.session_id:
                self._session_id = resp.session_id

            return resp.html_content

        except Exception as e:
            logger.error(f"Scrapling fetch failed for {url}: {e}")
            raise

    def get_soup(self, url: str, parser=None, headless=True):
        """Fetch a URL and return a parsed PageSoup.

        Args:
            url: The URL to fetch
            parser: BeautifulSoup parser to use (default: lxml)
            headless: Whether to run browser in headless mode

        Returns:
            PageSoup instance
        """
        html = self.get_html(url, headless=headless)
        return PageSoup.create(html, parser=parser or "lxml")

    def close(self) -> None:
        """Clean up resources."""
        self._fetcher = None
        self._session_id = None
        logger.info("Scrapling service closed")
