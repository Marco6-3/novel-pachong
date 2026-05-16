# -*- coding: utf-8 -*-
import html
import logging
import re

from lncrawl.core import Chapter, LegacyCrawler, Volume

logger = logging.getLogger(__name__)


def clean_biquge_noise(text):
    text = html.unescape(text)
    text = re.sub(r"</?font\b[^>]*>", "", text, flags=re.I)
    text = re.sub(
        r"<p>[^<]*(?:笔神阁已启用最新域名|请记住最新域名|最新章节地址|全文阅读地址|txt下载地址|手机阅读|请大家牢记)[^<]*</p>",
        "",
        text,
    )
    text = re.sub(r"\s*www\.[^<\s]+", "", text)
    text = re.sub(r"\n\s*www\.\S+\.\w+\s*\n", "\n", text)
    return text


class DushugexsCrawler(LegacyCrawler):
    base_url = [
        "https://www.dushugexs.com/",
        "https://www.bishenge.com/",
    ]

    def read_novel_info(self):
        logger.debug("Visiting %s", self.novel_url)
        soup = self.get_soup(self.novel_url)

        possible_title = soup.select_one("#info h1")
        assert possible_title, "No novel title"
        self.novel_title = possible_title.text.strip()
        logger.info("Novel title: %s", self.novel_title)

        possible_cover = soup.select_one("#fmimg img")
        if possible_cover:
            self.novel_cover = self.absolute_url(possible_cover["src"])
        logger.info("Novel cover: %s", self.novel_cover)

        author_link = soup.select_one("#info p a")
        if author_link:
            self.novel_author = author_link.text.strip()
        else:
            for p in soup.select("#info p"):
                text = p.get_text(strip=True)
                match = re.search(r"作[\s\xa0]*者[：:]\s*(.+)", text)
                if match:
                    self.novel_author = match.group(1).strip()
                    break
        logger.info("Novel author: %s", self.novel_author)

        possible_synopsis = soup.select_one("#intro p")
        if possible_synopsis:
            self.novel_synopsis = possible_synopsis.get_text(strip=True)
        logger.info("Novel synopsis: %s", self.novel_synopsis)

        catalog_url = self.novel_url.rstrip("/") + "/index.html"
        logger.debug("Fetching catalog from %s", catalog_url)
        soup = self.get_soup(catalog_url)

        volumes = set([])
        for a in soup.select("#list dd a"):
            title = a.text.strip()
            title = re.sub(r"\s+\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}$", "", title)

            ch_id = len(self.chapters) + 1
            vol_id = 1 + len(self.chapters) // 100
            volumes.add(vol_id)
            self.chapters.append(
                Chapter(
                    id=ch_id,
                    volume=vol_id,
                    title=title,
                    url=self.absolute_url(a["href"]),
                )
            )

        self.volumes = [Volume(id=x, title="") for x in sorted(volumes)]
        logger.info("Found %d chapters in %d volumes", len(self.chapters), len(self.volumes))

    def download_chapter_body(self, chapter):
        soup = self.get_soup(chapter.url)
        contents = soup.select_one("#content")
        if not contents:
            return ""

        for elem in contents.select("script, div"):
            elem.decompose()

        text = self.cleaner.extract_contents(contents)

        bad_phrases = [
            "笔神阁已启用最新域名",
            "请记住最新域名",
            "最新章节地址",
            "全文阅读地址",
            "txt下载地址",
            "手机阅读",
            "请大家牢记",
        ]
        for phrase in bad_phrases:
            text = text.replace(phrase, "")

        return clean_biquge_noise(text)
