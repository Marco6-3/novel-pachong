#!/usr/bin/env python3
"""Clean downloaded novel data.

Removes ad text, navigation elements, and other unwanted content.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import zipfile


def clean_text(text: str) -> str:
    """Clean text content.

    Removes:
    - Advertisements and promotional text
    - Navigation elements (上一章, 下一章, etc.)
    - Copyright notices
    - Site watermarks and signatures
    - Excessive whitespace
    """
    if not text:
        return ""

    # Common ad patterns to remove
    ad_patterns = [
        r"天才.*?记住.*?地址",
        r"手机阅读.*?电脑阅读",
        r"本站.*?最快更新",
        r"www\.\w+\.com",
        r"https?://\S+",
        r"百度搜索.*?小说",
        r"笔趣阁.*?最新章节",
        r"69shuba\.(com|cx)",
        r".*?小说网.*?最新章节",
        r"本章未完.*?点击下一页",
        r".*?手机版.*?网址",
    ]

    # Navigation patterns
    nav_patterns = [
        r"上一章|下一章|返回目录|章节目录",
        r"←\s*→",
        r" Previous | Next ",
        r"第\d+页",
        r"章节列表|返回书页",
        r"加入书签|推荐本书",
        r"投推荐票|月票",
    ]

    # Copyright patterns
    copyright_patterns = [
        r"版权所有.*?侵权必究",
        r"Copyright.*?All rights reserved",
        r"本站所收录.*?著作权",
        r"本小说.*?版权归原作者",
    ]

    # Apply cleaning
    cleaned = text

    # Remove ad patterns
    for pattern in ad_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Remove navigation patterns
    for pattern in nav_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Remove copyright patterns
    for pattern in copyright_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Line-by-line cleaning for navigation text
    lines = cleaned.split("\n")
    cleaned_lines = []
    for line in lines:
        line = line.strip()
        # Skip empty lines
        if not line:
            continue
        # Skip lines that are purely navigation
        if re.match(
            r"^(上一章|下一章|返回目录|章节目录|首页|书页|目录|设置|上一页|下一页|加入书签|推荐本书|投推荐票|月票|打赏)$",
            line,
        ):
            continue
        # Skip lines that are purely ads
        if re.match(
            r"^(本章未完.*|点击下一页.*|手机阅读.*|电脑阅读.*|天才.*记住.*地址.*|本站.*最快更新.*|www\.\w+\.\w+|https?://\S+|69shuba\.(com|cx)|百度搜索.*小说.*|笔趣阁.*最新章节.*|小说网.*最新章节.*|手机版.*网址.*|本章未完.*点击下一页.*|请记住本书首发域名.*|天才一秒记住.*地址.*|最新章节！.*|手机阅读：.*|电脑阅读：.*)$",
            line,
            re.IGNORECASE,
        ):
            continue
        cleaned_lines.append(line)

    cleaned = "\n".join(cleaned_lines)

    # Remove excessive whitespace
    cleaned = re.sub(r"\n\s*\n\s*\n+", "\n\n", cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)

    return cleaned.strip()


def clean_zip_file(input_path: str, output_path: str = None) -> str:
    """Clean a ZIP file containing novel text.

    Args:
        input_path: Path to input ZIP file
        output_path: Path to output ZIP file (default: overwrite input)

    Returns:
        Path to cleaned ZIP file
    """
    if output_path is None:
        output_path = input_path

    print(f"Cleaning: {input_path}")

    # Read all text files from ZIP
    texts = {}
    with zipfile.ZipFile(input_path, "r") as zf:
        for name in zf.namelist():
            if name.endswith(".txt"):
                with zf.open(name) as f:
                    content = f.read().decode("utf-8", errors="ignore")
                    if content.strip():
                        texts[name] = content

    # Clean each text file
    cleaned_texts = {}
    total_removed = 0
    for name, content in texts.items():
        cleaned = clean_text(content)
        removed = len(content) - len(cleaned)
        if removed > 0:
            print(f"  {name}: removed {removed} chars")
            total_removed += removed
        cleaned_texts[name] = cleaned

    # Write cleaned texts back to ZIP
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in cleaned_texts.items():
            zf.writestr(name, content)

    print(f"Total removed: {total_removed:,} chars")
    print(f"Output: {output_path}")

    return output_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python clean_novel.py <file_path> [output_path]")
        print("\nExamples:")
        print("  python clean_novel.py novel.txt.zip")
        print("  python clean_novel.py novel.txt.zip cleaned_novel.txt.zip")
        sys.exit(1)

    input_path = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else None

    if not os.path.exists(input_path):
        print(f"❌ ERROR: File not found: {input_path}")
        sys.exit(1)

    # Create backup if overwriting
    if output_path is None:
        backup_path = input_path + ".backup"
        if not os.path.exists(backup_path):
            print(f"Creating backup: {backup_path}")
            shutil.copy2(input_path, backup_path)

    clean_zip_file(input_path, output_path)

    print("\n✅ Cleaning complete!")


if __name__ == "__main__":
    main()
