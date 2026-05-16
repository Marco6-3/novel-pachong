# ruff: noqa: E402
"""Probe Firecrawl fallback on one or more chapter URLs."""

import os
import sys

os.environ.setdefault(
    "LNCRAWL_DATA_PATH",
    os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "logs", "manual-firecrawl-probe")
    ),
)

from lncrawl.context import ctx


def main() -> int:
    urls = sys.argv[1:]
    if not urls:
        print("Usage: uv run python scripts/manual/manual_firecrawl_probe.py <chapter-url> [...]")
        return 2

    ctx.config.load()
    if not ctx.firecrawl.enabled:
        print("Firecrawl fallback is disabled. Set FIRECRAWL_API_KEY first.")
        return 1

    ok = 0
    for url in urls:
        print(f"\nURL: {url}")
        try:
            body = ctx.firecrawl.scrape_chapter(url)
        except Exception as e:
            print(f"FAIL: {type(e).__name__}: {e}")
            continue

        print(f"body_length={len(body)}")
        print(body[:300].replace("\n", " "))
        ok += bool(body)
    return 0 if ok == len(urls) else 1


if __name__ == "__main__":
    raise SystemExit(main())
