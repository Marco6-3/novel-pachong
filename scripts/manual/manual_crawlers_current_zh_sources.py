# -*- coding: utf-8 -*-
# ruff: noqa: E402
"""Test Chinese novel crawlers - v3 with updated URLs and new sources."""

import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
os.environ["PYTHONUTF8"] = "1"
os.environ["PYTHONIOENCODING"] = "utf-8"
DATA_PATH = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__), "..", "..", "logs", "manual-crawler-tests", "current-zh"
    )
)
os.environ["LNCRAWL_DATA_PATH"] = DATA_PATH

from lncrawl.context import ctx

ctx.setup(sync_remote_index=False)
ctx.sources.ensure_load()

CRAWL_CHAPTERS = 3

# Test plan: (base_url, novel_url, display_name)
# These are tested with valid URLs
TEST_SITES = [
    # 书海阁 - confirmed working
    ("https://m.shuhaige.net/", "https://m.shuhaige.net/shu_102689.html", "书海阁 (shuhaige)"),
    # 飘天文学
    ("https://www.piaotia.com/", "https://www.piaotia.com/html/8/8866/", "飘天文学 (piaotia)"),
    ("https://www.piaotian.com/", "https://www.piaotian.com/html/8/8866/", "飘天文学 (piaotian)"),
    # 笔趣阁 (biquge001) - confirmed working
    ("http://www.biquge001.com/", "http://www.biquge001.com/Book/0/788/", "笔趣阁 (biquge001)"),
    # 同人小说 (trxs) - confirmed working (tongren path)
    ("https://trxs.cc/", "https://trxs.cc/tongren/6201.html", "同人小说 (trxs)"),
    # 爱下电子书 - confirmed working after SSL fix
    ("https://ixdzs8.tw/", "https://ixdzs8.tw/read/100468/", "爱下电子书 (ixdzs8.tw)"),
    # 69书吧 - updated URL + HTTP mirror fallback for anti-bot chapter pages
    ("https://www.69shuba.com/", "https://www.69shuba.com/book/48273.htm", "69书吧 (69shuba)"),
    # 以下站点当前不可用，已注释掉：
    # 69书吧备用 - JS anti-bot challenge
    # ("https://www.69shuba.pro/", "https://www.69shuba.pro/txt/A43616.htm", "69书吧备用 (69shuba.pro)"),
    # 顶点小说 - FingerprintJS redirect challenge
    # ("https://www.ddxss.cc/", "https://www.ddxss.cc/book/31164.html", "顶点小说 (ddxss)"),
    # 下半夏 - URL失效/404
    # ("https://www.xbanxia.com/", "https://www.xbanxia.com/52034/", "下半夏 (xbanxia)"),
    # UU看书 - SSLEOFError (server-side TLS issue)
    # ("https://www.uukanshu.net/", "https://www.uukanshu.net/b/54189/", "UU看书 (uukanshu)"),
    # 27K - 521 Cloudflare protection
    # ("https://tw.27k.net/", "https://tw.27k.net/read/0/726/", "27K"),
    # 破万卷 - URL失效/404
    # ("https://www.powanjuan.cc/", "https://www.powanjuan.cc/book/104996/", "破万卷 (powanjuan)"),
    # 天若小说 - URL失效/404 (trxs book path changed)
    # ("https://trxs.cc/", "https://trxs.cc/book/26372.html", "天若小说 (trxs old url)"),
    # Novel543 - URL失效/404
    # ("https://www.novel543.com/", "https://www.novel543.com/0910221637", "Novel543"),
    # 书屋5 - URL失效/404
    # ("https://www.shw5.cc/", "https://www.shw5.cc/66201/", "书屋5 (shw5)"),
    # 搜小说 - 站点已拒绝
    # ("https://www.soxs.cc/", "https://www.soxs.cc/dujiaxinyang/", "搜小说 (soxs)"),
    # 稻草人书屋 - 站点已拒绝
    # ("https://www.daocaorenshuwu.com/", "https://www.daocaorenshuwu.com/7419/", "稻草人书屋"),
    # 27K中文 - 站点已拒绝
    # ("https://www.27k.net/", "https://www.27k.net/read/0/726/", "27K中文"),
]


def test_crawl(base_url, novel_url, name):
    """Test crawling a novel (first 3 chapters)."""
    start = time.time()
    try:
        constructor = ctx.sources.get_crawler(novel_url)
        crawler = ctx.sources.init_crawler(constructor, disable_logger=True)

        # Check search capability
        has_search = hasattr(crawler, "search_novel") and callable(getattr(crawler, "search_novel"))

        # Fetch novel info
        crawler.novel_url = novel_url
        crawler.read_novel_info()

        novel_title = getattr(crawler, "novel_title", "Unknown")
        novel_author = getattr(crawler, "novel_author", "Unknown")
        novel_cover = getattr(crawler, "novel_cover", "")
        chapter_count = len(crawler.chapters)
        volume_count = len(crawler.volumes)

        # Download first N chapters
        downloaded = 0
        chapter_details = []
        for ch in crawler.chapters[:CRAWL_CHAPTERS]:
            try:
                body = crawler.download_chapter_body(ch)
                if body and len(body) > 50:
                    downloaded += 1
                    ch_title = getattr(ch, "title", None) or f"Chapter {ch.id}"
                    chapter_details.append(
                        {
                            "title": ch_title,
                            "content_length": len(body),
                            "preview": body[:100] + "..." if len(body) > 100 else body,
                        }
                    )
            except Exception as e:
                chapter_details.append(
                    {
                        "title": getattr(ch, "title", f"Chapter {ch.id}"),
                        "error": f"{type(e).__name__}: {str(e)[:100]}",
                    }
                )

        elapsed = time.time() - start
        crawler.close()

        return {
            "source": name,
            "base_url": base_url,
            "novel_url": novel_url,
            "success": downloaded > 0,
            "time": round(elapsed, 2),
            "has_search": has_search,
            "novel_title": novel_title,
            "novel_author": novel_author,
            "has_cover": bool(novel_cover),
            "total_chapters": chapter_count,
            "total_volumes": volume_count,
            "downloaded": downloaded,
            "chapters": chapter_details,
            "error": None,
        }
    except Exception as e:
        elapsed = time.time() - start
        return {
            "source": name,
            "base_url": base_url,
            "novel_url": novel_url,
            "success": False,
            "time": round(elapsed, 2),
            "error": f"{type(e).__name__}: {str(e)[:200]}",
        }


# Check which sources are loaded
print("=" * 60)
print("中文小说爬虫能力测试 v3")
print(f"每个源爬取前 {CRAWL_CHAPTERS} 章")
print("=" * 60)

sources = ctx.sources.list()
print(f"\n已加载总源数: {len(sources)}")

# Find all Chinese sources by looking at indexed file paths and crawler classes
zh_sources = []
for s in sources:
    file_path = getattr(s.info, "file_path", "")
    crawler = getattr(s, "crawler", None)
    if "sources/zh/" in file_path or any(
        x in str(getattr(crawler, "base_url", ""))
        for x in [
            "shuhaige",
            "piaotia",
            "biquge",
            "trxs",
            "69shu",
            "ixdzs",
            "uukanshu",
            "ddxss",
            "27k",
            "xnunu",
            "novel543",
            "shw5",
            "xbanxia",
            "powanjuan",
            "daocaoren",
            "soxs",
        ]
    ):
        zh_sources.append(s)

print(f"已加载中文/相关源数: {len(zh_sources)}")
for s in zh_sources:
    print(f"  - {s.crawler.__name__}: {s.url}")

# Run crawl tests
print("\n" + "=" * 60)
print("爬取测试")
print("=" * 60)

results = []
for base_url, novel_url, name in TEST_SITES:
    print(f"\n[{name}]")
    print(f"  URL: {novel_url}")
    print("  状态: ", end="", flush=True)

    result = test_crawl(base_url, novel_url, name)
    results.append(result)

    if result["success"]:
        print(f"成功 ({result['time']}s)")
        print(f"  小说: {result['novel_title']} - {result['novel_author']}")
        print(f"  总章数: {result['total_chapters']}, 总卷数: {result['total_volumes']}")
        print(f"  搜索支持: {'是' if result.get('has_search') else '否'}")
        print(f"  成功下载: {result['downloaded']}/{CRAWL_CHAPTERS} 章")
        for ch in result.get("chapters", []):
            if "error" in ch:
                print(f"    FAIL {ch['title']}: {ch['error']}")
            else:
                print(f"    OK {ch['title']} ({ch['content_length']} 字符)")
    else:
        print(f"失败: {result.get('error', 'unknown')}")

# Summary
print("\n" + "=" * 60)
print("测试总结")
print("=" * 60)

ok = [r for r in results if r["success"]]
fail = [r for r in results if not r["success"]]

print(f"\n总计: {len(ok)} 成功 / {len(fail)} 失败 / {len(results)} 测试")

if ok:
    print(f"\n成功的站点 ({len(ok)}):")
    for r in ok:
        print(f"  [{r['source']}] {r['novel_title']} ({r['total_chapters']}章)")

if fail:
    print(f"\n失败的站点 ({len(fail)}):")
    for r in fail:
        error = r.get("error") or "No chapters downloaded"
        if "404" in error:
            reason = "URL已失效/404"
        elif "403" in error:
            reason = "403 Forbidden (可能被反爬)"
        elif "SSL" in error or "ssl" in error:
            reason = "SSL连接失败"
        elif "Connection" in error or "timeout" in error.lower():
            reason = "连接超时/网络问题"
        elif "Rejected" in error or "rejected" in error:
            reason = "站点已被标记为拒绝"
        elif "No novel title" in error:
            reason = "无法提取小说标题 (页面结构可能已变)"
        else:
            reason = error[:80]
        print(f"  [{r['source']}]: {reason}")

# Save results
output = {
    "test_chapters": CRAWL_CHAPTERS,
    "total_loaded_sources": len(sources),
    "zh_sources_loaded": len(zh_sources),
    "results": results,
    "summary": {
        "success": len(ok),
        "failed": len(fail),
        "total": len(results),
    },
}
output_path = os.path.join(DATA_PATH, "test_results_v3.json")
os.makedirs(os.path.dirname(output_path), exist_ok=True)
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)
print(f"\n详细结果已保存到: {output_path}")
