# -*- coding: utf-8 -*-
# ruff: noqa: E402
"""Test Chinese novel crawlers across multiple sources."""

import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
DATA_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "logs", "manual-crawler-tests", "search")
)
os.environ["LNCRAWL_DATA_PATH"] = DATA_PATH

from lncrawl.context import ctx

ctx.setup(sync_remote_index=False)
ctx.sources.ensure_load()

SEARCH_QUERY = "修仙"
CRAWL_CHAPTERS = 3  # Only crawl first 3 chapters per source

results = []

# Search-able Chinese sources: (URL, display name)
SEARCH_SOURCES = [
    ("https://www.69shuba.com/", "69书吧"),
    ("https://www.69shuba.pro/", "69书吧(备用)"),
    ("https://www.ddxss.cc/", "顶点小说"),
    ("https://ixdzs8.tw/", "爱下电子书"),
    ("https://www.xbanxia.com/", "下半夏"),
    ("https://www.piaotia.com/", "飘天文学"),
    ("https://www.piaotian.com/", "飘天文学(备用)"),
    ("https://tw.27k.net/", "27K"),
]

# Non-search sources with known novel URLs
DIRECT_NOVELS = [
    ("https://www.uukanshu.net/b/54189/", "UU看书"),
    ("https://m.shuhaige.net/shu_102689.html", "书海阁"),
    ("https://www.powanjuan.cc/book/104996/", "破万卷"),
    ("https://www.novel543.com/0910221637", "Novel543"),
    ("https://trxs.cc/book/26372.html", "天若小说"),
    ("https://www.shw5.cc/66201/", "书屋5"),
]


def test_search(url, name):
    """Test search on a source."""
    try:
        constructor = ctx.sources.get_crawler(url)
        can_search = getattr(constructor, "can_search", False)
        if not can_search:
            return {
                "source": name,
                "url": url,
                "search_ok": False,
                "error": "Source does not support search",
            }
        crawler = ctx.sources.init_crawler(constructor, disable_logger=True)
        start = time.time()
        search_results = crawler.search(SEARCH_QUERY)
        elapsed = time.time() - start
        crawler.close()
        return {
            "source": name,
            "url": url,
            "search_ok": True,
            "search_time": round(elapsed, 2),
            "results_count": len(search_results) if search_results else 0,
            "first_result": search_results[0] if search_results else None,
            "error": None,
        }
    except Exception as e:
        return {
            "source": name,
            "url": url,
            "search_ok": False,
            "error": f"{type(e).__name__}: {e}",
        }


def test_crawl(url, name):
    """Test crawling a novel (first 3 chapters)."""
    start = time.time()
    try:
        constructor = ctx.sources.get_crawler(url)
        crawler = ctx.sources.init_crawler(constructor, disable_logger=True)

        # Fetch novel info
        crawler.novel_url = url
        crawler.read_novel_info()

        novel_title = getattr(crawler, "novel_title", "Unknown")
        novel_author = getattr(crawler, "novel_author", "Unknown")
        chapter_count = len(crawler.chapters)
        volume_count = len(crawler.volumes)

        # Download first N chapters
        downloaded = 0
        chapter_titles = []
        for ch in crawler.chapters[:CRAWL_CHAPTERS]:
            try:
                body = crawler.download_chapter_body(ch)
                if body and len(body) > 50:
                    downloaded += 1
                    ch_title = getattr(ch, "title", None) or f"Chapter {ch.id}"
                    chapter_titles.append(ch_title)
            except Exception as e:
                chapter_titles.append(f"FAIL: {e}")

        elapsed = time.time() - start
        crawler.close()

        return {
            "source": name,
            "url": url,
            "crawl_ok": downloaded > 0,
            "crawl_time": round(elapsed, 2),
            "novel_title": novel_title,
            "novel_author": novel_author,
            "total_chapters": chapter_count,
            "total_volumes": volume_count,
            "downloaded": downloaded,
            "chapter_titles": chapter_titles,
            "error": None,
        }
    except Exception as e:
        return {
            "source": name,
            "url": url,
            "crawl_ok": False,
            "crawl_time": round(time.time() - start, 2),
            "error": f"{type(e).__name__}: {e}",
        }


print("=" * 60)
print("测试中文小说爬虫能力")
print(f"搜索关键词: {SEARCH_QUERY}")
print(f"每个源爬取前 {CRAWL_CHAPTERS} 章")
print("=" * 60)

# Phase 1: Search test
print("\n[阶段1] 搜索测试 (支持搜索的站点)")
print("-" * 60)

search_results = []
for url, name in SEARCH_SOURCES:
    print(f"  搜索 [{name}] ({url}) ... ", end="", flush=True)
    result = test_search(url, name)
    search_results.append(result)
    if result["search_ok"]:
        print(f"OK ({result['search_time']}s, {result['results_count']} 结果)")
        if result["first_result"]:
            fr = result["first_result"]
            print(f"    -> {fr.get('title', '?')}: {fr.get('url', '?')}")
    else:
        print(f"FAIL: {result['error']}")

# Phase 2: Crawl test using search results
print("\n[阶段2] 爬取测试 - 从搜索结果 (前3章)")
print("-" * 60)

crawl_results = []
tested_urls = set()

for sr in search_results:
    if sr["search_ok"] and sr.get("first_result"):
        novel_url = sr["first_result"].get("url", "")
        if novel_url and novel_url not in tested_urls:
            tested_urls.add(novel_url)
            print(
                f"  爬取 [{sr['source']}] {sr['first_result'].get('title', '?')} ... ",
                end="",
                flush=True,
            )
            result = test_crawl(novel_url, sr["source"])
            crawl_results.append(result)
            if result["crawl_ok"]:
                print(f"OK ({result['crawl_time']}s, {result['downloaded']}/{CRAWL_CHAPTERS} 章)")
                print(f"    小说: {result['novel_title']} - {result['novel_author']}")
                print(f"    总章数: {result['total_chapters']}, 总卷数: {result['total_volumes']}")
                for t in result.get("chapter_titles", []):
                    print(f"    章节: {t}")
            else:
                print(f"FAIL: {result.get('error', 'unknown')}")

# Phase 2b: Direct URL crawl test
print("\n[阶段2b] 爬取测试 - 直接URL (无搜索功能的站点)")
print("-" * 60)

for novel_url, name in DIRECT_NOVELS:
    if novel_url in tested_urls:
        continue
    tested_urls.add(novel_url)
    print(f"  爬取 [{name}] {novel_url} ... ", end="", flush=True)
    result = test_crawl(novel_url, name)
    crawl_results.append(result)
    if result["crawl_ok"]:
        print(f"OK ({result['crawl_time']}s, {result['downloaded']}/{CRAWL_CHAPTERS} 章)")
        print(f"    小说: {result['novel_title']} - {result['novel_author']}")
        print(f"    总章数: {result['total_chapters']}, 总卷数: {result['total_volumes']}")
        for t in result.get("chapter_titles", []):
            print(f"    章节: {t}")
    else:
        print(f"FAIL: {result.get('error', 'unknown')}")

# Summary
print("\n" + "=" * 60)
print("测试总结")
print("=" * 60)

search_ok = sum(1 for r in search_results if r["search_ok"])
search_fail = len(search_results) - search_ok
crawl_ok = sum(1 for r in crawl_results if r["crawl_ok"])
crawl_fail = len(crawl_results) - crawl_ok

print(f"\n搜索测试: {search_ok} 成功 / {search_fail} 失败 / {len(search_results)} 总计")
print(f"爬取测试: {crawl_ok} 成功 / {crawl_fail} 失败 / {len(crawl_results)} 总计")

if search_fail > 0:
    print("\n搜索失败的站点:")
    for r in search_results:
        if not r["search_ok"]:
            print(f"  - [{r['source']}] {r['url']}: {r['error']}")

if crawl_fail > 0:
    print("\n爬取失败的站点:")
    for r in crawl_results:
        if not r["crawl_ok"]:
            print(f"  - [{r['source']}] {r['url']}: {r.get('error', 'unknown')}")

# Save results to JSON
output = {
    "query": SEARCH_QUERY,
    "chapters_per_source": CRAWL_CHAPTERS,
    "search_results": search_results,
    "crawl_results": crawl_results,
    "summary": {
        "search_ok": search_ok,
        "search_fail": search_fail,
        "crawl_ok": crawl_ok,
        "crawl_fail": crawl_fail,
    },
}
output_path = os.path.join(DATA_PATH, "test_results.json")
os.makedirs(os.path.dirname(output_path), exist_ok=True)
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)
print(f"\n详细结果已保存到: {output_path}")
