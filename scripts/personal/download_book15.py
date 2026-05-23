# -*- coding: utf-8 -*-
import os
import sys
import re
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

OUTPUT_DIR = r"C:\Users\mingzhe Liu\OneDrive\Desktop\novel-pachong\output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

BASE_URL = "https://www.book15.net/chapter/index5282-{cid}.html"
START_CID = 6075166
END_CID = 6078187
TOTAL = END_CID - START_CID + 1
WORKERS = 5
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

session = requests.Session()
session.headers.update(HEADERS)


def fetch_chapter(cid: int, retries: int = 3):
    url = BASE_URL.format(cid=cid)
    for attempt in range(retries):
        try:
            resp = session.get(url, timeout=20)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "html.parser")
            title_tag = soup.select_one("section h2")
            title = title_tag.get_text(strip=True) if title_tag else f"第{cid}章"
            body_tag = soup.select_one("li.chapter-content")
            if not body_tag:
                logger.warning("[%s] no content", url)
                return cid, title, ""
            # remove empty leading/trailing paragraphs
            for p in body_tag.find_all("p"):
                if not p.get_text(strip=True):
                    p.decompose()
            text = body_tag.get_text(separator="\n", strip=True)
            # clean up common noise
            text = re.sub(r"\(本章完\)", "", text)
            text = re.sub(r"阅读提示：.*", "", text)
            return cid, title, text
        except Exception as exc:
            if attempt + 1 == retries:
                logger.error("[%s] failed after %d retries: %s", url, retries, exc)
                return cid, f"第{cid}章", ""
            time.sleep(1)
    return cid, f"第{cid}章", ""


def download():
    results = {}
    completed = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = {executor.submit(fetch_chapter, cid): cid for cid in range(START_CID, END_CID + 1)}
        for future in as_completed(futures):
            cid, title, text = future.result()
            results[cid] = (title, text)
            completed += 1
            if completed % 50 == 0 or completed == TOTAL:
                logger.info("Progress: %d/%d (%.1f%%)", completed, TOTAL, completed * 100 / TOTAL)

    outfile = os.path.join(OUTPUT_DIR, "都市之修仙归来.txt")
    logger.info("Writing %s ...", outfile)
    with open(outfile, "w", encoding="utf-8") as f:
        f.write("都市之修仙归来\n作者：布知火舞\n\n")
        for cid in range(START_CID, END_CID + 1):
            title, text = results.get(cid, (f"第{cid}章", ""))
            if not text:
                continue
            f.write(f"{title}\n")
            f.write(text)
            f.write("\n\n")
    logger.info("Done: %s", outfile)


if __name__ == "__main__":
    download()
