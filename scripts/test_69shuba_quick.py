# -*- coding: utf-8 -*-
"""Quick 69shuba test with balanced preset."""

import logging
import time

from sources.zh.shuhaige import ShuHaiGe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def main():
    # shuhaige base_url: https://www.shuhaige.net/
    # Try a known-ish URL pattern
    crawler = ShuHaiGe()
    crawler.initialize()
    crawler.novel_url = "https://www.shuhaige.net/12345/"

    try:
        t0 = time.time()
        crawler.read_novel_info()
        print(f"Read novel info OK in {time.time() - t0:.1f}s")
        print(f"Chapters: {len(crawler.chapters)}")
    except Exception as e:
        print(f"Failed: {e}")


if __name__ == "__main__":
    main()
