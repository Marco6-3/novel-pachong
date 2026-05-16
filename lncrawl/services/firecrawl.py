import html
import logging
from typing import Any, Dict, Optional

import requests

from ..context import ctx
from ..core.cleaner import TextCleaner
from ..core.soup import PageSoup

logger = logging.getLogger(__name__)


class FirecrawlService:
    def __init__(self) -> None:
        self.cleaner = TextCleaner()

    @property
    def enabled(self) -> bool:
        return bool(ctx.config.crawler.firecrawl_fallback_enabled and self.api_key)

    @property
    def api_key(self) -> str:
        return ctx.config.crawler.firecrawl_api_key

    @property
    def api_url(self) -> str:
        return ctx.config.crawler.firecrawl_api_url.rstrip("/")

    @property
    def timeout(self) -> int:
        return ctx.config.crawler.firecrawl_timeout

    def scrape_chapter(self, url: str, title: str = "") -> str:
        if not self.enabled or not url:
            return ""

        logger.info("Trying Firecrawl fallback for %s", url)
        data = self._scrape(url)
        body = self._extract_html(data) or self._extract_markdown(data, title=title)
        if body:
            logger.info("Firecrawl fallback returned %d characters for %s", len(body), url)
        else:
            logger.warning("Firecrawl fallback returned no chapter body for %s", url)
        return body

    def _scrape(self, url: str) -> Dict[str, Any]:
        response = requests.post(
            f"{self.api_url}/v2/scrape",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "url": url,
                "formats": ["markdown", "html"],
                "onlyMainContent": True,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("success") is False:
            message = payload.get("error") or payload.get("message") or "Firecrawl scrape failed"
            raise RuntimeError(message)
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        if not isinstance(data, dict):
            return {}
        return data

    def _extract_html(self, data: Dict[str, Any]) -> str:
        html_content = data.get("html") or data.get("rawHtml")
        if not isinstance(html_content, str) or not html_content.strip():
            return ""
        soup = PageSoup.create(html_content)
        body = soup.body if soup.body else soup
        return self.cleaner.extract_contents(body)

    def _extract_markdown(self, data: Dict[str, Any], title: str = "") -> str:
        markdown = data.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            return ""

        paragraphs = []
        current = []
        normalized_title = title.strip().lstrip("#").strip()
        for raw_line in markdown.splitlines():
            line = raw_line.strip()
            if not line:
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
                continue
            if self._is_noise_line(line, normalized_title):
                continue
            current.append(line)
        if current:
            paragraphs.append(" ".join(current))

        return "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs if p)

    @staticmethod
    def _is_noise_line(line: str, title: Optional[str]) -> bool:
        plain = line.lstrip("#").strip()
        if title and plain == title:
            return True
        return line.startswith(("![", "[", "http://", "https://"))
