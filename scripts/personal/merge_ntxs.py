# -*- coding: utf-8 -*-
import os
import re

import zstandard
from bs4 import BeautifulSoup

CHAPTERS_DIR = r"C:\Users\mingzhe Liu\AppData\Roaming\LNCrawl\novels\49eedc3a-b6c5-4edb-9b6a-a6c651236950\chapters"
OUTPUT_FILE = r"C:\Users\mingzhe Liu\OneDrive\Desktop\novel-pachong\output\逆天邪神.txt"

_re_line_breaks = re.compile(r"[\r\n]+")


def extract_text(html: str) -> str:
    html = html.replace("</p><p", "</p>\n<p")
    soup = BeautifulSoup(html, "lxml")
    text = "\n\n".join(soup.stripped_strings)
    return _re_line_breaks.sub("\n", text)


def main():
    files = sorted(
        (f for f in os.listdir(CHAPTERS_DIR) if f.endswith(".zst")),
        key=lambda x: int(x.split(".")[0])
    )
    print(f"Found {len(files)} chapters")
    with open(OUTPUT_FILE, "w", encoding="utf-8") as out:
        out.write("逆天邪神\n作者：火星引力\n\n")
        for i, name in enumerate(files, 1):
            path = os.path.join(CHAPTERS_DIR, name)
            with open(path, "rb") as f:
                data = f.read()
            text = zstandard.ZstdDecompressor().decompress(data).decode("utf-8")
            text = extract_text(text)
            out.write(text)
            out.write("\n\n")
            if i % 200 == 0 or i == len(files):
                print(f"Merged {i}/{len(files)} chapters")
    print(f"Done: {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
