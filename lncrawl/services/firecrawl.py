import html
import logging
import re
from typing import Any, Dict, List, Optional

import requests

from ..context import ctx
from ..core.cleaner import TextCleaner
from ..core.soup import PageSoup

logger = logging.getLogger(__name__)

# Regex patterns for noise lines in Firecrawl markdown output
NOISE_PATTERNS: List[re.Pattern] = [
    re.compile(r"^\s*[-*+]\s*\["),  # markdown list links: - [首页](...)
    re.compile(r"^\s*[-*+]\s*$"),  # bare list markers
    re.compile(r"^\s*!\["),  # images
    re.compile(r"^\s*#{1,6}\s*\["),  # heading links: ### [首页](...)
    re.compile(r"^\s*\[.*\]\(https?://"),  # standalone markdown links
    re.compile(r"^https?://"),  # bare URLs
    re.compile(r"^[小]?贴士[：:]"),  # tips
    re.compile(r"^Copyright"),  # copyright footer
    re.compile(r"^阅读设置"),  # reader settings
    re.compile(r"^报错"),  # report error
    re.compile(r"^手机上看"),  # mobile view
    re.compile(r"^\d{4}-\d{2}-\d{2}\s*作者[：:]"),  # date + author
    re.compile(r"^\d{4}-\d{2}-\d{2}\s*\d{2}:\d{2}"),  # datetime stamps
    re.compile(r"^(上一章|下一章|书签|目录)\s*$"),  # nav buttons
    re.compile(r"^\s*(首页|排行榜|最近更新|全部小说|热门小说标签)\s*$"),  # nav text
    # Reader UI controls (e.g. "- 收藏 - 设置 - 白天 - 报错")
    re.compile(r"^[-\s]*(收藏|设置|白天|夜间|护眼|报错|字体|行距|背景|主题)[-\s]*$"),
    re.compile(r"^\s*[-*+]\s*(收藏|设置|白天|夜间|护眼|报错|字体|行距|背景|主题|手机上看)\s*$"),
    re.compile(r"^\d+px\s*$"),  # font size controls
    re.compile(r"^\d+(\.\d+)?倍\s*$"),  # line spacing controls
    re.compile(r"^[-+]$"),  # single +/- buttons
]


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
        # Prefer markdown extraction (better noise filtering) over raw HTML
        body = self._extract_markdown(data, title=title) or self._extract_html(data)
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
        for pattern in NOISE_PATTERNS:
            if pattern.search(line):
                return True
        return False
