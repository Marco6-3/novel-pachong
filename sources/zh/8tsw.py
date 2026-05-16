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
        r"<p>[^<]*(?:笔趣阁已启用最新域名|请记住最新域名|最新章节地址|全文阅读地址|txt下载地址|手机阅读|请大家牢记)[^<]*</p>",
        "",
        text,
    )
    text = re.sub(r"\s*www\.[^<\s]+", "", text)
    text = re.sub(r"\n\s*www\.\S+\.\w+\s*\n", "\n", text)
    return text


class Biquge8tswCrawler(LegacyCrawler):
    base_url = [
        "https://www.8tsw.com/",
        "https://www.biquge.tv/",
    ]

    def initialize(self):
        self.scraper.verify = False  # SSL connection issues

    def read_novel_info(self):
        logger.debug("Visiting %s", self.novel_url)
        soup = self.get_soup(self.novel_url, encoding="gbk")

        possible_title = soup.select_one("#info h1")
        assert possible_title, "No novel title"
        self.novel_title = possible_title.text.strip()
        logger.info("Novel title: %s", self.novel_title)

        possible_cover = soup.select_one("#fmimg img")
        if possible_cover:
            self.novel_cover = self.absolute_url(possible_cover["src"])
        logger.info("Novel cover: %s", self.novel_cover)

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

        volumes = set([])
        for a in soup.select("#list dd a"):
            ch_id = len(self.chapters) + 1
            vol_id = 1 + len(self.chapters) // 100
            volumes.add(vol_id)
            self.chapters.append(
                Chapter(
                    id=ch_id,
                    volume=vol_id,
                    title=a.text.strip(),
                    url=self.absolute_url(a["href"]),
                )
            )

        self.chapters.reverse()
        for i, ch in enumerate(self.chapters):
            ch.id = i + 1
            ch.volume = 1 + i // 100

        self.volumes = [
            Volume(id=x, title="")
            for x in sorted(set(1 + i // 100 for i in range(len(self.chapters))))
        ]
        logger.info("Found %d chapters in %d volumes", len(self.chapters), len(self.volumes))

    def download_chapter_body(self, chapter):
        soup = self.get_soup(chapter.url, encoding="gbk")
        contents = soup.select_one("#content")
        if not contents:
            return ""

        for elem in contents.select("script, div"):
            elem.decompose()

        text = self.cleaner.extract_contents(contents)

        bad_phrases = [
            "笔趣阁已启用最新域名",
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
