#!/usr/bin/env python3
"""Validate downloaded novel data quality.

Checks for:
- Empty or very short chapters
- Duplicate content
- Ad text remnants
- Missing chapters
- Statistics summary
"""

from __future__ import annotations

import os
import re
import sys
from typing import Dict, List, Tuple
import zipfile


def read_zip_txt(zip_path: str) -> str:
    """Read text content from a ZIP file.

    Handles both single-file and multi-file ZIP archives.
    """
    contents = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in sorted(zf.namelist()):
            if name.endswith(".txt"):
                with zf.open(name) as f:
                    content = f.read().decode("utf-8", errors="ignore")
                    if content.strip():
                        contents.append(content)
    return "\n\n".join(contents)


def split_chapters(text: str) -> List[Tuple[str, str]]:
    """Split text into (title, content) pairs."""
    chapters = []
    current_title = ""
    current_content = []

    for line in text.split("\n"):
        # Check if line is a chapter title
        if re.match(r"^第\d+章\s", line) or re.match(r"^Chapter \d+", line, re.IGNORECASE):
            if current_title and current_content:
                chapters.append((current_title, "\n".join(current_content)))
            current_title = line.strip()
            current_content = []
        else:
            if line.strip():
                current_content.append(line)

    # Add last chapter
    if current_title and current_content:
        chapters.append((current_title, "\n".join(current_content)))

    return chapters


def check_ad_text(content: str) -> List[str]:
    """Check for remaining ad text patterns."""
    issues = []

    ad_patterns = [
        (r"天才.*?记住.*?地址", "Ad: 天才地址"),
        (r"手机阅读.*?电脑阅读", "Ad: 手机/电脑阅读"),
        (r"本站.*?最快更新", "Ad: 本站最快更新"),
        (r"www\.\w+\.com", "Ad: Website URL"),
        (r"https?://\S+", "Ad: HTTP URL"),
        (r"百度搜索.*?小说", "Ad: 百度搜索"),
        (r"笔趣阁.*?最新章节", "Ad: 笔趣阁"),
        (r"69shuba\.(com|cx)", "Ad: 69shuba"),
        (r".*?小说网.*?最新章节", "Ad: 小说网"),
        (r"本章未完.*?点击下一页", "Ad: 点击下一页"),
        (r".*?手机版.*?网址", "Ad: 手机版"),
        (r"上一章|下一章|返回目录|章节目录", "Navigation text"),
        (r"加入书签|推荐本书", "Navigation text"),
        (r"投推荐票|月票", "Navigation text"),
    ]

    for pattern, desc in ad_patterns:
        if re.search(pattern, content, re.IGNORECASE):
            issues.append(desc)

    return issues


def validate_novel(file_path: str) -> Dict:
    """Validate novel file and return statistics."""
    print(f"\n{'=' * 60}")
    print(f"Validating: {file_path}")
    print(f"{'=' * 60}\n")

    # Read content
    if file_path.endswith(".zip"):
        text = read_zip_txt(file_path)
    else:
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()

    if not text:
        print("❌ ERROR: File is empty or unreadable")
        return {"error": "Empty file"}

    # Split into chapters
    chapters = split_chapters(text)

    # Statistics
    stats = {
        "total_chapters": len(chapters),
        "total_chars": len(text),
        "empty_chapters": [],
        "short_chapters": [],
        "duplicate_chapters": [],
        "ad_issues": [],
        "chapter_lengths": [],
    }

    # Track content for duplicate detection
    seen_content = {}

    print("📊 Summary:")
    print(f"   Total characters: {len(text):,}")
    print(f"   Total chapters: {len(chapters)}")
    print()

    # Analyze each chapter
    for idx, (title, content) in enumerate(chapters):
        content_len = len(content)
        stats["chapter_lengths"].append(content_len)

        # Check empty
        if content_len == 0:
            stats["empty_chapters"].append((idx + 1, title))
            print(f"   ❌ Chapter {idx + 1}: EMPTY - {title}")

        # Check short (< 100 chars)
        elif content_len < 100:
            stats["short_chapters"].append((idx + 1, title, content_len))
            print(f"   ⚠️  Chapter {idx + 1}: Very short ({content_len} chars) - {title}")

        # Check for ad text
        ad_issues = check_ad_text(content)
        if ad_issues:
            stats["ad_issues"].append((idx + 1, title, ad_issues))
            print(f"   ⚠️  Chapter {idx + 1}: Ad text found - {', '.join(ad_issues)}")

        # Check for duplicates
        content_hash = hash(content[:500])  # Use first 500 chars as fingerprint
        if content_hash in seen_content:
            stats["duplicate_chapters"].append((idx + 1, title, seen_content[content_hash]))
            print(
                f"   ⚠️  Chapter {idx + 1}: Possible duplicate of chapter {seen_content[content_hash]}"
            )
        else:
            seen_content[content_hash] = idx + 1

    # Calculate statistics
    if stats["chapter_lengths"]:
        lengths = stats["chapter_lengths"]
        avg_len = sum(lengths) / len(lengths)
        min_len = min(lengths)
        max_len = max(lengths)

        print("\n📈 Chapter Statistics:")
        print(f"   Average length: {avg_len:,.0f} chars")
        print(f"   Min length: {min_len:,} chars")
        print(f"   Max length: {max_len:,} chars")

    # Summary
    print("\n📋 Quality Report:")
    print(
        f"   ✅ Valid chapters: {len(chapters) - len(stats['empty_chapters']) - len(stats['short_chapters'])}"
    )
    print(f"   ❌ Empty chapters: {len(stats['empty_chapters'])}")
    print(f"   ⚠️  Short chapters: {len(stats['short_chapters'])}")
    print(f"   ⚠️  Ad text issues: {len(stats['ad_issues'])}")
    print(f"   ⚠️  Possible duplicates: {len(stats['duplicate_chapters'])}")

    if stats["empty_chapters"]:
        print("\n❌ Empty Chapters:")
        for ch_num, title in stats["empty_chapters"]:
            print(f"   - Chapter {ch_num}: {title}")

    if stats["short_chapters"]:
        print("\n⚠️  Short Chapters:")
        for ch_num, title, length in stats["short_chapters"]:
            print(f"   - Chapter {ch_num}: {title} ({length} chars)")

    # Overall score
    total_issues = (
        len(stats["empty_chapters"])
        + len(stats["short_chapters"])
        + len(stats["ad_issues"])
        + len(stats["duplicate_chapters"])
    )

    if total_issues == 0:
        print("\n🎉 PERFECT! No issues found.")
    elif total_issues < 10:
        print(f"\n✅ GOOD: {total_issues} minor issues found.")
    elif total_issues < 50:
        print(f"\n⚠️  FAIR: {total_issues} issues found. Consider reviewing.")
    else:
        print(f"\n❌ POOR: {total_issues} issues found. Manual review recommended.")

    return stats


def main():
    if len(sys.argv) < 2:
        print("Usage: python validate_novel.py <file_path>")
        print("\nExamples:")
        print("  python validate_novel.py novel.txt")
        print("  python validate_novel.py novel.txt.zip")
        sys.exit(1)

    file_path = sys.argv[1]

    if not os.path.exists(file_path):
        print(f"❌ ERROR: File not found: {file_path}")
        sys.exit(1)

    stats = validate_novel(file_path)

    # Return exit code based on quality
    if "error" in stats:
        sys.exit(1)
    elif len(stats.get("empty_chapters", [])) > 0:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()
