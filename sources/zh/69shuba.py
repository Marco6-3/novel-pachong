# -*- coding: utf-8 -*-
import logging
import re
import urllib.parse
from urllib.parse import urljoin

from lncrawl.core import Chapter, LegacyCrawler, Volume
from lncrawl.exceptions import LNException
from lncrawl.utils.anti_bot import AntiBotConfig

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:101.0) Gecko/20100101 Firefox/101.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,"
    "application/signed-exchange;v=b3;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Accept-Language": "en-US,en;q=0.9,de-CH;q=0.8,de;q=0.7",
    "Cache-Control": "no-cache",
    "Content-Type": "application/x-www-form-urlencoded",
    "Origin": "https://www.69shuba.com",
    "DNT": "1",
    "Referer": "https://www.69shuba.com/modules/article/search.php",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Opera GX";v="106"',
    "Sec-Ch-Ua-Platform": "Windows",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
}

logger = logging.getLogger(__name__)
search_url = "https://www.69shuba.com/modules/article/search.php"
mirror_url = "https://www.69hsw.com"


class sixnineshu(LegacyCrawler):
    base_url = [
        "https://www.69shuba.com/",
        "https://www.69shu.com/",
        "https://www.69xinshu.com/",
        "https://www.69shu.pro/",
        "https://www.69shuba.pro/",
        "https://www.69hsw.com/",
    ]

    def initialize(self):
        # the default lxml parser cannot handle the huge gbk encoded sites (fails after 4.3k chapters)
        self.parser = "html.parser"
        self._mirror_chapters = {}
        # 69shuba has active anti-bot; use balanced preset with moderate delays
        # and auto mirror fallback for blocked chapters.
        AntiBotConfig.apply(self, level="balanced")

    def search_novel(self, query):
        try:
            return self._search_mirror(query)
        except Exception:
            logger.warning("Could not search 69hsw mirror; trying 69shuba", exc_info=True)

        encoded_query = urllib.parse.quote(query.encode("gbk"))
        data = f"searchkey={encoded_query}&submit=Search"
        soup = self.post_soup(search_url, headers=headers, data=data, encoding="gbk")

        results = []
        for novel in soup.select("div.newbox ul li"):
            results.append(
                {
                    "title": novel.select_one("h3 a:not([imgbox])").text.title(),
                    "url": self.absolute_url(novel.select_one("a")["href"]),
                    "info": "Latest: %s" % novel.select_one("div.zxzj p").text,
                }
            )

        return results

    def _search_mirror(self, query):
        self._clear_mirror_search_cookie()
        search_key = urllib.parse.quote(query)
        url = f"{mirror_url}/ss/?searchkey={search_key}"
        soup = self.get_soup(url, encoding="utf-8")

        verify_code = soup.select_one(".modal-code")
        if verify_code:
            soup = self.post_soup(
                url,
                data={
                    "searchkey": query,
                    "verifycode": verify_code.get_text(strip=True),
                },
                encoding="utf-8",
            )
        self._clear_mirror_search_cookie()

        results = []
        seen = set()
        for a in soup.select("a[href]"):
            title = a.get_text(strip=True)
            absolute = urljoin(mirror_url, a["href"])
            if not title or not re.search(r"/\d+/$", urllib.parse.urlparse(absolute).path):
                continue
            if absolute in seen:
                continue
            seen.add(absolute)
            results.append({"title": title, "url": absolute, "info": ""})
        return results

    def read_novel_info(self):
        logger.debug("Visiting %s", self.novel_url)
        if urllib.parse.urlparse(self.novel_url).netloc.endswith("69hsw.com"):
            self._read_mirror_novel_info(self.novel_url)
            return

        try:
            soup = self.get_soup(self.novel_url, encoding="gbk")
            if self._is_security_challenge(soup):
                raise LNException("69shuba returned security verification page")
            self._parse_shuba_detail(soup)
        except Exception as e:
            logger.warning("Could not read 69shuba directly (%s); using HTTP reader fallback", e)
            self._read_reader_metadata(self.novel_url)

        mirror_novel_url = self._find_mirror_novel_url()
        if mirror_novel_url:
            self._read_mirror_novel_info(mirror_novel_url)
            return

        # Last resort: use the original catalog when direct HTTP is available.
        catalog_url = self.novel_url.replace(".htm", "/")
        soup = self.get_soup(catalog_url, encoding="gbk")

        volumes = set([])
        for li in soup.select("div.catalog#catalog ul li"):
            a = li.select_one("a")
            if not a:
                continue
            ch_id = len(self.chapters) + 1
            vol_id = 1 + len(self.chapters) // 100
            volumes.add(vol_id)
            self.chapters.append(
                Chapter(
                    id=ch_id, volume=vol_id, title=a.text.strip(), url=self.absolute_url(a["href"])
                )
            )
        self.volumes = [Volume(id=x, title="") for x in sorted(volumes)]
        self._load_mirror_chapters()
        for chapter in self.chapters:
            mirror_chapter_url = self._mirror_chapters.get(self._normalize_title(chapter.title))
            if mirror_chapter_url:
                chapter.mirror_url = mirror_chapter_url

    def download_chapter_body(self, chapter):
        if "69hsw.com" in chapter.url:
            return self._download_mirror_chapter(chapter)

        soup = self.get_soup(chapter.url, encoding="gbk")

        contents = soup.select_one("div.txtnav")
        if not contents:
            if self._is_security_challenge(soup):
                return self._download_mirror_chapter(chapter)
            raise LNException(f"Could not find chapter content container for {chapter.url}")

        # Remove unwanted elements
        for selector in ["h1", "div.txtinfo", "div#txtright"]:
            elem = contents.select_one(selector)
            if elem:
                elem.decompose()

        return self.cleaner.extract_contents(contents)

    def _parse_shuba_detail(self, soup):
        possible_title = soup.select_one("div.booknav2 h1 a")
        assert possible_title, "No novel title"
        self.novel_title = possible_title.text.strip()
        logger.info("Novel title: %s", self.novel_title)

        possible_image = soup.select_one("div.bookimg2 img")
        if possible_image:
            self.novel_cover = self.absolute_url(possible_image["src"])
        logger.info("Novel cover: %s", self.novel_cover)

        possible_author = soup.select_one("div.booknav2 p a")
        if possible_author:
            self.novel_author = possible_author.text.strip()
        logger.info("Novel Author: %s", self.novel_author)

        meta_desc = soup.select_one('meta[property="og:description"]')
        if meta_desc:
            self.novel_synopsis = meta_desc.get("content", "").replace("<br />", "\n").strip()
        logger.info("Novel Synopsis: %s", self.novel_synopsis)

        possible_tag = soup.select_one('div.booknav2 p a[href*="/class/"]')
        if possible_tag:
            self.novel_tags = [possible_tag.text.strip()]
        logger.info("Novel Tag: %s", self.novel_tags)

    def _read_reader_metadata(self, url):
        markdown = self._get_reader_markdown(url)

        title = self._search_markdown(r"^Title:\s*(.+?)\s*$", markdown)
        if title:
            self.novel_title = self._parse_reader_title(title)

        author = self._search_markdown(r"作者：\[([^\]]+)\]", markdown)
        if author:
            self.novel_author = author

        cover = self._search_markdown(r"!\[Image \d+: [^\]]+\]\((https?://[^)]+)\)", markdown)
        if cover:
            self.novel_cover = cover

        tag = self._search_markdown(r"分类：\[([^\]]+)\]", markdown)
        if tag:
            self.novel_tags = [tag]

        summary = self._search_markdown(
            r"\*\s+\d+\s+章节数\s*(.*?)\n\n小说关键词：", markdown, re.S
        )
        if summary:
            self.novel_synopsis = "\n".join(
                line.strip() for line in summary.splitlines() if line.strip()
            )

    @staticmethod
    def _search_markdown(pattern, markdown, flags=0):
        match = re.search(pattern, markdown, flags | re.M)
        return match.group(1).strip() if match else ""

    def _get_reader_markdown(self, url):
        response = self.get_response(f"https://r.jina.ai/http://{url}", timeout=(7, 60))
        return response.text

    @staticmethod
    def _parse_reader_title(title):
        title = re.sub(r"[-_—|｜]\s*69书吧\s*$", "", title.strip())
        title = re.split(r"[-_—|｜]\s*第\s*.+?\s*[章节回卷].*$", title, maxsplit=1)[0]
        return title.strip()

    def _read_mirror_novel_info(self, url):
        soup = self.get_soup(url, encoding="utf-8")

        self.novel_title = self._meta_content(soup, 'meta[property="og:title"]') or self.novel_title
        self.novel_cover = self._meta_content(soup, 'meta[property="og:image"]') or self.novel_cover
        self.novel_author = (
            self._meta_content(soup, 'meta[property="og:novel:author"]') or self.novel_author
        )
        self.novel_synopsis = (
            self._meta_content(soup, 'meta[property="og:description"]') or self.novel_synopsis
        )
        tag = self._meta_content(soup, 'meta[property="og:novel:category"]')
        if tag:
            self.novel_tags = [tag]

        prefix = urllib.parse.urlparse(url).path.rstrip("/") + "/"
        chapters = []
        seen = set()
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            title = a.get_text(strip=True)
            if not title:
                continue
            absolute = urljoin(url, href)
            path = urllib.parse.urlparse(absolute).path
            if not path.startswith(prefix) or not path.endswith(".html"):
                continue
            if absolute in seen:
                continue
            seen.add(absolute)
            chapters.append((title, absolute))

        first_chapter = next(
            (i for i, (title, _) in enumerate(chapters) if re.match(r"第\s*1\s*[章节]", title)),
            0,
        )
        if first_chapter:
            chapters = chapters[first_chapter:] + list(reversed(chapters[:first_chapter]))

        self.chapters = []
        volumes = set()
        for title, chapter_url in chapters:
            ch_id = len(self.chapters) + 1
            vol_id = 1 + len(self.chapters) // 100
            volumes.add(vol_id)
            self.chapters.append(Chapter(id=ch_id, volume=vol_id, title=title, url=chapter_url))
        self.volumes = [Volume(id=x, title="") for x in sorted(volumes)]
        logger.info("Loaded %d chapters from 69hsw mirror", len(self.chapters))

    @staticmethod
    def _meta_content(soup, selector):
        meta = soup.select_one(selector)
        return meta.get("content", "").strip() if meta else ""

    @staticmethod
    def _normalize_title(title):
        return re.sub(r"\s+", "", title or "")

    @staticmethod
    def _is_security_challenge(soup):
        title = soup.select_one("title")
        title_text = title.get_text(" ", strip=True).lower() if title else ""
        page_text = soup.get_text(" ", strip=True).lower()[:500]
        return (
            "just a moment" in title_text
            or "security verification" in page_text
            or "enable javascript and cookies" in page_text
        )

    def _load_mirror_chapters(self):
        if not self.novel_title:
            return

        mirror_novel_url = self._find_mirror_novel_url()
        if not mirror_novel_url:
            logger.warning("Could not find 69hsw mirror for %s", self.novel_title)
            return

        try:
            soup = self.get_soup(mirror_novel_url)
        except Exception:
            logger.warning(
                "Could not load 69hsw mirror catalog for %s", self.novel_title, exc_info=True
            )
            return

        prefix = urllib.parse.urlparse(mirror_novel_url).path.rstrip("/") + "/"
        chapters = {}
        for a in soup.select("a[href]"):
            href = a.get("href", "")
            title = a.get_text(strip=True)
            if not title:
                continue
            absolute = urljoin(mirror_novel_url, href)
            path = urllib.parse.urlparse(absolute).path
            if not path.startswith(prefix) or not path.endswith(".html"):
                continue
            chapters.setdefault(self._normalize_title(title), absolute)

        self._mirror_chapters = chapters
        logger.info("Loaded %d chapters from 69hsw mirror", len(chapters))

    def _find_mirror_novel_url(self):
        if not self.novel_title:
            return ""
        self._clear_mirror_search_cookie()
        search_key = urllib.parse.quote(self.novel_title)
        url = f"{mirror_url}/ss/?searchkey={search_key}"
        soup = self.get_soup(url)

        verify_code = soup.select_one(".modal-code")
        if verify_code:
            soup = self.post_soup(
                url,
                data={
                    "searchkey": self.novel_title,
                    "verifycode": verify_code.get_text(strip=True),
                },
            )
        self._clear_mirror_search_cookie()

        for a in soup.select("a[href]"):
            if a.get_text(strip=True) == self.novel_title:
                return urljoin(mirror_url, a["href"])
        return ""

    def _clear_mirror_search_cookie(self):
        for cookie in list(self.scraper.cookies):
            if cookie.name == "ss_search_delay":
                self.scraper.cookies.clear(cookie.domain, cookie.path, cookie.name)

    def _download_mirror_chapter(self, chapter):
        url = chapter.get("mirror_url", "")
        if not url and "69hsw.com" in chapter.url:
            url = chapter.url
        if not url:
            url = self._mirror_chapters.get(self._normalize_title(chapter.title), "")
        if not url:
            raise LNException(f"69shuba security challenge and no mirror chapter for {chapter.url}")

        parts = []
        seen = set()
        next_url = url
        while next_url and next_url not in seen:
            seen.add(next_url)
            soup = self.get_soup(next_url)
            body = soup.select_one("#content")
            if not body:
                break
            part = self.cleaner.extract_contents(body)
            title_markup = f"<p>{chapter.title}</p>"
            if part.startswith(title_markup):
                part = part[len(title_markup) :]
            if part:
                parts.append(part)

            next_page = None
            for a in soup.select("a[href]"):
                if a.get_text(strip=True) == "下一页":
                    next_page = urljoin(next_url, a["href"])
                    break
            next_url = next_page or ""

        if not parts:
            raise LNException(f"Could not download 69hsw mirror chapter for {chapter.url}")
        return "".join(parts)
