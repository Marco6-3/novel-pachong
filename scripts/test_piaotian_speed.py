# -*- coding: utf-8 -*-
"""Quick speed test for piaotian crawler optimizations."""

import logging
import time

from sources.zh.piaotian import PiaoTian

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")


def test_chapters(crawler, count=5):
    times = []
    for i, chap in enumerate(crawler.chapters[:count], 1):
        t0 = time.perf_counter()
        try:
            body = crawler.download_chapter_body(chap)
            elapsed = time.perf_counter() - t0
            times.append(elapsed)
            print(f"  Chapter {i}: {elapsed:.2f}s  ({len(body)} chars)")
        except Exception as e:
            elapsed = time.perf_counter() - t0
            print(f"  Chapter {i}: {elapsed:.2f}s  ERROR: {e}")
            return False, times
    return True, times


def run_test(label, min_interval, stealth_min, stealth_max):
    print(f"\n{'=' * 50}")
    print(f"TEST: {label}")
    print(f"  min_request_interval={min_interval}, stealth=({stealth_min}, {stealth_max})")

    crawler = PiaoTian()
    crawler.initialize()
    crawler.scraper.min_request_interval = min_interval
    crawler.scraper.stealth_mode.set_delay_range(stealth_min, stealth_max)
    crawler.novel_url = "https://www.piaotia.com/html/6/6760/"
    crawler.read_novel_info()

    ok, times = test_chapters(crawler, count=5)
    if times:
        avg = sum(times) / len(times)
        total = sum(times)
        print(f"  -> Avg: {avg:.2f}s | Total: {total:.2f}s | {'OK' if ok else 'FAILED'}")
    return ok


def main():
    # Baseline: default scraper settings (min_interval=2.0, stealth 1-3s)
    run_test("Baseline (default scraper)", 2.0, 1.0, 3.0)

    # Optimized A: moderate relaxation
    run_test("Optimized A (moderate)", 0.5, 0.1, 0.3)

    # Optimized B: aggressive relaxation
    run_test("Optimized B (aggressive)", 0.3, 0.0, 0.1)

    # Optimized C: no stealth
    run_test("Optimized C (no stealth)", 0.3, 0.0, 0.0)


if __name__ == "__main__":
    main()
