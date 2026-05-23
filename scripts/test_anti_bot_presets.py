# -*- coding: utf-8 -*-
"""Multi-round test for anti-bot presets on different sources."""

import logging
import time

from lncrawl.utils.anti_bot import AntiBotConfig

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("test")


def test_preset(crawler_class, novel_url, preset, label, rounds=3, chapters_per_round=5):
    """Test a preset across multiple rounds."""
    results = []
    for r in range(1, rounds + 1):
        crawler = crawler_class()
        crawler.initialize()
        AntiBotConfig.apply(crawler, level=preset)
        crawler.novel_url = novel_url

        try:
            crawler.read_novel_info()
        except Exception as e:
            logger.warning("[%s] Round %d: Failed to read novel info: %s", label, r, e)
            results.append({"round": r, "ok": False, "reason": f"read_novel_info: {e}"})
            continue

        total_chapters = len(crawler.chapters)
        test_count = min(chapters_per_round, total_chapters)
        times = []
        errors = []

        for i, chap in enumerate(crawler.chapters[:test_count], 1):
            t0 = time.perf_counter()
            try:
                crawler.download_chapter_body(chap)
                elapsed = time.perf_counter() - t0
                times.append(elapsed)
            except Exception as e:
                elapsed = time.perf_counter() - t0
                errors.append((i, str(e)))
                logger.warning("[%s] Round %d Chapter %d error: %s", label, r, i, e)

        results.append(
            {
                "round": r,
                "ok": len(errors) == 0,
                "chapters": test_count,
                "errors": errors,
                "avg_time": sum(times) / len(times) if times else 0,
                "total_time": sum(times),
                "total_chapters": total_chapters,
            }
        )
        logger.info(
            "[%s] Round %d: %d/%d ok, avg=%.2fs, total=%.2fs",
            label,
            r,
            test_count - len(errors),
            test_count,
            results[-1]["avg_time"],
            results[-1]["total_time"],
        )

    # Summary
    ok_rounds = sum(1 for r in results if r["ok"])
    avg_times = [r["avg_time"] for r in results if r["avg_time"] > 0]
    overall_avg = sum(avg_times) / len(avg_times) if avg_times else 0
    logger.info(
        "[%s] SUMMARY: %d/%d rounds passed, overall avg=%.2fs/chapter",
        label,
        ok_rounds,
        rounds,
        overall_avg,
    )
    return results


def main():
    from sources.zh.piaotian import PiaoTian

    url_piaotian = "https://www.piaotia.com/html/6/6760/"

    presets = ["conservative", "balanced", "aggressive", "stealth_off"]

    print("\n" + "=" * 60)
    print("TESTING PIAOTIAN (lenient site)")
    print("=" * 60)
    for preset in presets:
        test_preset(
            PiaoTian, url_piaotian, preset, f"piaotian-{preset}", rounds=2, chapters_per_round=5
        )


if __name__ == "__main__":
    main()
