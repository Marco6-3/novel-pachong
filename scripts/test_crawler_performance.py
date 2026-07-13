# -*- coding: utf-8 -*-
"""Crawler performance validation test.

Downloads a small sample of chapters using multiple anti-bot presets,
measures per-chapter timing, and generates a performance report comparing
against the baseline (1.80 s/chapter) and target (1.0-1.5 s/chapter).

Usage:
    uv run python scripts/test_crawler_performance.py
    uv run python scripts/test_crawler_performance.py --source piaotian --chapters 15
    uv run python scripts/test_crawler_performance.py --source all --chapters 10

Requires a working network connection to the source sites.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import statistics
import sys
import time
from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("perf_test")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
BASELINE_SPC = 1.80  # seconds per chapter - pre-optimization baseline
TARGET_MIN = 1.0  # target lower bound
TARGET_MAX = 1.5  # target upper bound

# Well-known test novels (short, stable URLs)
TEST_SOURCES = {
    "piaotian": {
        "module": "sources.zh.piaotian",
        "class": "PiaoTian",
        "url": "https://www.piaotia.com/html/6/6760/",
        "presets": ["conservative", "balanced", "aggressive"],
    },
    "shuhaige": {
        "module": "sources.zh.shuhaige",
        "class": "ShuhaigeCrawler",
        "url": "https://m.shuhaige.net/44745/",
        "presets": ["balanced", "aggressive"],
    },
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------
@dataclass
class ChapterResult:
    index: int
    title: str = ""
    elapsed: float = 0.0
    body_length: int = 0
    success: bool = True
    error_type: str = ""
    error_msg: str = ""


@dataclass
class RoundResult:
    source: str
    preset: str
    round_num: int
    chapters_attempted: int = 0
    chapters_succeeded: int = 0
    chapters_failed: int = 0
    total_elapsed: float = 0.0
    chapter_results: List[ChapterResult] = field(default_factory=list)
    errors_by_type: Dict[str, int] = field(default_factory=dict)

    @property
    def success_rate(self) -> float:
        if self.chapters_attempted == 0:
            return 0.0
        return self.chapters_succeeded / self.chapters_attempted

    @property
    def avg_time(self) -> float:
        ok = [c.elapsed for c in self.chapter_results if c.success]
        return statistics.mean(ok) if ok else 0.0

    @property
    def median_time(self) -> float:
        ok = [c.elapsed for c in self.chapter_results if c.success]
        return statistics.median(ok) if ok else 0.0

    @property
    def p95_time(self) -> float:
        ok = sorted(c.elapsed for c in self.chapter_results if c.success)
        if not ok:
            return 0.0
        idx = int(len(ok) * 0.95)
        return ok[min(idx, len(ok) - 1)]

    @property
    def chapters_per_second(self) -> float:
        if self.total_elapsed <= 0:
            return 0.0
        return self.chapters_succeeded / self.total_elapsed


@dataclass
class SourceReport:
    source: str
    url: str
    rounds: List[RoundResult] = field(default_factory=list)
    total_novel_chapters: int = 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def classify_error(exc: Exception) -> str:
    """Return a short error category string."""
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    if "timeout" in name or "timeout" in msg:
        return "Timeout"
    if "connection" in name or "connect" in msg:
        return "ConnectionError"
    if "403" in msg or "forbidden" in msg:
        return "HTTP403"
    if "404" in msg or "not found" in msg:
        return "HTTP404"
    if "500" in msg or "502" in msg or "503" in msg or "504" in msg:
        return "HTTP5xx"
    if "ssl" in name or "ssl" in msg:
        return "SSLError"
    return f"Other({type(exc).__name__})"


def load_crawler(source_key: str):
    """Import and instantiate a crawler by source key."""
    spec = TEST_SOURCES[source_key]
    import importlib

    mod = importlib.import_module(spec["module"])
    cls = getattr(mod, spec["class"])
    return cls()


def apply_preset(crawler, preset: str):
    """Apply an anti-bot preset to a crawler instance."""
    from lncrawl.utils.anti_bot import AntiBotConfig

    AntiBotConfig.apply(crawler, level=preset)


def download_chapters_sequential(
    crawler, chapters: list, count: int
) -> Tuple[List[ChapterResult], float]:
    """Download *count* chapters sequentially, returning results and wall-clock total."""
    results: List[ChapterResult] = []
    t_start = time.perf_counter()

    for i, chap in enumerate(chapters[:count], 1):
        cr = ChapterResult(index=i, title=getattr(chap, "title", f"Chapter {i}"))
        t0 = time.perf_counter()
        try:
            body = crawler.download_chapter_body(chap)
            cr.elapsed = time.perf_counter() - t0
            cr.body_length = len(body) if body else 0
            cr.success = cr.body_length > 0
            if not cr.success:
                cr.error_type = "EmptyBody"
                cr.error_msg = "Downloaded body is empty"
        except Exception as exc:
            cr.elapsed = time.perf_counter() - t0
            cr.success = False
            cr.error_type = classify_error(exc)
            cr.error_msg = str(exc)[:200]
        results.append(cr)

    total_elapsed = time.perf_counter() - t_start
    return results, total_elapsed


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def build_report(reports: List[SourceReport]) -> str:
    """Build a human-readable performance report."""
    lines = []
    sep = "=" * 72
    thin = "-" * 72

    lines.append(sep)
    lines.append("  CRAWLER PERFORMANCE VALIDATION REPORT")
    lines.append(f"  Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    lines.append(sep)
    lines.append("")
    lines.append(f"  Baseline:  {BASELINE_SPC:.2f} s/chapter (pre-optimization)")
    lines.append(f"  Target:    {TARGET_MIN:.1f} - {TARGET_MAX:.1f} s/chapter")
    lines.append("")

    overall_improvements: List[float] = []
    overall_success_rates: List[float] = []

    for report in reports:
        lines.append(sep)
        lines.append(f"  Source: {report.source}  ({report.url})")
        if report.total_novel_chapters > 0:
            lines.append(f"  Total chapters in novel: {report.total_novel_chapters}")
        lines.append(sep)

        for rr in report.rounds:
            lines.append("")
            lines.append(f"  Preset: {rr.preset}  |  Round {rr.round_num}")
            lines.append(thin)

            # Per-chapter breakdown
            lines.append(f"  {'#':<4} {'Time':>8} {'Chars':>8} {'Status':<10} {'Title'}")
            lines.append(f"  {'---':<4} {'------':>8} {'------':>8} {'------':<10} {'-----'}")
            for cr in rr.chapter_results:
                status = "OK" if cr.success else f"FAIL:{cr.error_type}"
                title = (cr.title[:35] + "...") if len(cr.title) > 38 else cr.title
                lines.append(
                    f"  {cr.index:<4} {cr.elapsed:>7.2f}s {cr.body_length:>7} {status:<10} {title}"
                )

            # Summary stats
            lines.append("")
            lines.append(f"  Attempted:  {rr.chapters_attempted}")
            lines.append(f"  Succeeded:  {rr.chapters_succeeded}")
            lines.append(f"  Failed:     {rr.chapters_failed}")
            lines.append(f"  Success rate: {rr.success_rate:.1%}")
            lines.append(f"  Total time:   {rr.total_elapsed:.2f}s")
            lines.append(f"  Avg time/ch:  {rr.avg_time:.2f}s")
            lines.append(f"  Median:       {rr.median_time:.2f}s")
            lines.append(f"  P95:          {rr.p95_time:.2f}s")
            lines.append(f"  Throughput:   {rr.chapters_per_second:.2f} ch/s")

            # Improvement over baseline
            if rr.avg_time > 0:
                improvement = (BASELINE_SPC - rr.avg_time) / BASELINE_SPC * 100
                overall_improvements.append(improvement)
                lines.append(
                    f"  vs Baseline:  {improvement:+.1f}% ({BASELINE_SPC:.2f}s -> {rr.avg_time:.2f}s)"
                )

                if TARGET_MIN <= rr.avg_time <= TARGET_MAX:
                    lines.append("  TARGET:       MET")
                elif rr.avg_time < TARGET_MIN:
                    lines.append("  TARGET:       EXCEEDED (faster than target)")
                else:
                    lines.append("  TARGET:       NOT MET")

            overall_success_rates.append(rr.success_rate)

            # Error breakdown
            if rr.errors_by_type:
                lines.append("")
                lines.append("  Errors by type:")
                for etype, count in sorted(rr.errors_by_type.items(), key=lambda x: -x[1]):
                    lines.append(f"    {etype}: {count}")

    # Overall summary
    lines.append("")
    lines.append(sep)
    lines.append("  OVERALL SUMMARY")
    lines.append(sep)

    if overall_success_rates:
        avg_success = statistics.mean(overall_success_rates)
        lines.append(f"  Average success rate: {avg_success:.1%}")

    if overall_improvements:
        avg_improvement = statistics.mean(overall_improvements)
        best_improvement = max(overall_improvements)
        lines.append(f"  Average improvement:  {avg_improvement:+.1f}% vs baseline")
        lines.append(f"  Best improvement:     {best_improvement:+.1f}% vs baseline")

        if avg_improvement >= 16.7:  # (1.8 - 1.5) / 1.8 * 100
            lines.append("  VERDICT:  PASS - Optimizations meet or exceed target")
        elif avg_improvement > 0:
            lines.append("  VERDICT:  PARTIAL - Some improvement, but target not consistently met")
        else:
            lines.append("  VERDICT:  FAIL - No measurable improvement over baseline")

    lines.append(sep)
    lines.append("")

    return "\n".join(lines)


def save_json_report(reports: List[SourceReport], output_path: Path) -> None:
    """Save structured results as JSON for CI consumption."""
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "baseline_spc": BASELINE_SPC,
        "target_min": TARGET_MIN,
        "target_max": TARGET_MAX,
        "sources": [],
    }
    for report in reports:
        src_data = {
            "source": report.source,
            "url": report.url,
            "total_novel_chapters": report.total_novel_chapters,
            "rounds": [],
        }
        for rr in report.rounds:
            round_data = {
                "preset": rr.preset,
                "round_num": rr.round_num,
                "chapters_attempted": rr.chapters_attempted,
                "chapters_succeeded": rr.chapters_succeeded,
                "success_rate": rr.success_rate,
                "avg_time": rr.avg_time,
                "median_time": rr.median_time,
                "p95_time": rr.p95_time,
                "chapters_per_second": rr.chapters_per_second,
                "errors_by_type": rr.errors_by_type,
                "improvement_pct": (
                    (BASELINE_SPC - rr.avg_time) / BASELINE_SPC * 100 if rr.avg_time > 0 else 0
                ),
            }
            src_data["rounds"].append(round_data)
        data["sources"].append(src_data)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    logger.info("JSON report saved to %s", output_path)


# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------
def run_source_test(
    source_key: str,
    chapter_count: int,
    rounds: int = 2,
) -> SourceReport:
    """Run performance tests for a single source across all its presets."""
    spec = TEST_SOURCES[source_key]
    report = SourceReport(source=source_key, url=spec["url"])

    for preset in spec["presets"]:
        for round_num in range(1, rounds + 1):
            logger.info(
                "[%s] Preset=%s Round=%d - initializing crawler...",
                source_key,
                preset,
                round_num,
            )
            crawler = load_crawler(source_key)
            crawler.initialize()

            # Override preset if not already set by initialize()
            apply_preset(crawler, preset)

            # Read novel metadata
            crawler.novel_url = spec["url"]
            try:
                t0 = time.perf_counter()
                crawler.read_novel_info()
                meta_elapsed = time.perf_counter() - t0
                logger.info(
                    "[%s] read_novel_info: %.1fs, found %d chapters",
                    source_key,
                    meta_elapsed,
                    len(crawler.chapters),
                )
                report.total_novel_chapters = len(crawler.chapters)
            except Exception as exc:
                logger.error(
                    "[%s] read_novel_info failed: %s",
                    source_key,
                    exc,
                )
                rr = RoundResult(source=source_key, preset=preset, round_num=round_num)
                rr.chapter_results.append(
                    ChapterResult(
                        index=0,
                        title="N/A",
                        success=False,
                        error_type="MetaError",
                        error_msg=str(exc)[:200],
                    )
                )
                rr.errors_by_type["MetaError"] = 1
                report.rounds.append(rr)
                crawler.close()
                continue

            if not crawler.chapters:
                logger.warning("[%s] No chapters found, skipping", source_key)
                crawler.close()
                continue

            # Download chapters
            logger.info(
                "[%s] Downloading %d chapters with preset=%s ...",
                source_key,
                chapter_count,
                preset,
            )
            chapter_results, total_elapsed = download_chapters_sequential(
                crawler,
                crawler.chapters,
                chapter_count,
            )

            # Build round result
            rr = RoundResult(
                source=source_key,
                preset=preset,
                round_num=round_num,
                chapters_attempted=len(chapter_results),
                chapters_succeeded=sum(1 for c in chapter_results if c.success),
                chapters_failed=sum(1 for c in chapter_results if not c.success),
                total_elapsed=total_elapsed,
                chapter_results=chapter_results,
            )

            # Tally errors
            for cr in chapter_results:
                if not cr.success and cr.error_type:
                    rr.errors_by_type[cr.error_type] = rr.errors_by_type.get(cr.error_type, 0) + 1

            report.rounds.append(rr)

            logger.info(
                "[%s] Preset=%s Round=%d: %d/%d ok, avg=%.2fs, total=%.1fs, %.2f ch/s",
                source_key,
                preset,
                round_num,
                rr.chapters_succeeded,
                rr.chapters_attempted,
                rr.avg_time,
                rr.total_elapsed,
                rr.chapters_per_second,
            )

            crawler.close()
            # Brief pause between rounds to let sessions cool down
            if round_num < rounds:
                time.sleep(2)

    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate crawler performance optimizations.",
    )
    parser.add_argument(
        "--source",
        choices=list(TEST_SOURCES.keys()) + ["all"],
        default="piaotian",
        help="Which source to test (default: piaotian)",
    )
    parser.add_argument(
        "--chapters",
        type=int,
        default=15,
        help="Number of chapters to download per round (default: 15)",
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=2,
        help="Number of test rounds per preset (default: 2)",
    )
    parser.add_argument(
        "--json-output",
        type=str,
        default=None,
        help="Path for JSON report (default: scripts/perf_report.json)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    sources = list(TEST_SOURCES.keys()) if args.source == "all" else [args.source]

    logger.info("Starting performance validation")
    logger.info("Sources: %s | Chapters: %d | Rounds: %d", sources, args.chapters, args.rounds)

    reports: List[SourceReport] = []
    for src in sources:
        try:
            report = run_source_test(src, args.chapters, args.rounds)
            reports.append(report)
        except Exception as exc:
            logger.error("Source %s failed entirely: %s", src, exc, exc_info=True)

    if not reports:
        logger.error("No successful test runs.")
        return 1

    # Text report to stdout
    text_report = build_report(reports)
    print(text_report)

    # JSON report
    json_path = (
        Path(args.json_output) if args.json_output else Path(__file__).parent / "perf_report.json"
    )
    save_json_report(reports, json_path)

    # Exit code: 0 if overall improvement >= 16.7% (meeting target), else 1
    all_improvements = []
    for report in reports:
        for rr in report.rounds:
            if rr.avg_time > 0:
                all_improvements.append((BASELINE_SPC - rr.avg_time) / BASELINE_SPC * 100)

    if all_improvements and statistics.mean(all_improvements) >= 16.7:
        logger.info("PASS: Optimizations meet target.")
        return 0
    else:
        logger.warning("FAIL: Target not consistently met.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
