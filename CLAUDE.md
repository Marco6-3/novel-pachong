# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build & Development Commands

The [Makefile](Makefile) wraps [uv](https://docs.astral.sh/uv/); `make install` / `make sync` use `uv sync --all-extras --all-groups`.

```bash
# Setup and install
make setup            # Sync submodules and ensure uv is installed
make install          # setup + uv sync (default target: `make` or `make all`)
make sync             # uv sync --all-extras --all-groups
make upgrade          # setup + uv sync --upgrade --all-extras --all-groups

# Development servers and tooling
make start            # Backend server only
make watch            # Backend with auto-reload
make add-source       # Guided CLI to add a new source crawler

# Lint / format (Ruff: line-length 100, target py39)
make lint             # ruff check + ruff format --check
make lint-fix         # ruff check --fix + ruff format

# Version (writes lncrawl/VERSION via scripts/bump.py)
make patch            # bump patch
make minor            # bump minor
make major            # bump major

# Build
make build            # print version + install + wheel + exe
make build-wheel      # Python wheel (python -m build -w)
make build-exe        # PyInstaller (setup_pyi.py)

# Source management
make index-gen        # Generate source index (scripts/index_gen.py)
make check-sources    # Validate source crawlers (scripts/check_sources.py)
make submodule        # git submodule sync + update --init --recursive --remote

# Dependencies (second word is the package name)
make add-dep <pkg>    # Add runtime dependency
make add-dev <pkg>    # Add to optional extra `dev`
make rm-dep <pkg>
make rm-dev <pkg>

# Docker
make docker-build     # Base image, then app image
make docker-base      # Base image only (Calibre + deps)
make docker-up        # docker compose up -d
make docker-down      # docker compose down
make docker-logs      # docker compose logs -f

# Other
make version          # Print version from lncrawl/VERSION
make clean            # Remove .venv, logs, build, dist, *.egg-info, __pycache__

# Update repo + submodules without make
git pull && make submodule

# Run CLI from source
uv run python -m lncrawl
```

## Architecture Overview

### Entry Point & Application Context

- **`lncrawl/__main__.py`**: Entry point, calls `main()` from `lncrawl.app`
- **`lncrawl/context.py`**: `AppContext` singleton manages all services via lazy-loaded properties
- **`lncrawl/app.py`**: CLI setup using Typer, registers subcommands (crawl, search, server, sources, config)
- **`lncrawl/commands/`**: Implementation of each subcommand

### Source Crawlers

**Location**: `sources/` - Organized by language (`en/`, `zh/`, `ja/`, etc.), English further split alphabetically

**Key Base Classes**:

- `lncrawl/core/crawler.py`: `Crawler` class - extend this to create new source crawlers
  - Required: `read_novel_info()`, `download_chapter_body()`
  - Optional: `initialize()`, `login()`, `search_novel()`
- `lncrawl/core/scraper.py`: `Scraper` base - HTTP requests, BeautifulSoup parsing, Cloudflare handling
- `lncrawl/core/taskman.py`: `TaskManager` - ThreadPoolExecutor for concurrent operations
- `lncrawl/core/cleaner.py`: `TextCleaner` - strips ads, scripts, and navigation from HTML chapter content
- `lncrawl/core/browser.py`: Headless browser automation (Selenium) for JS-heavy sites
- `lncrawl/core/soup.py` / `template.py` / `legacy.py`: Template infrastructure

**Crawler Registration**: `lncrawl/services/sources/service.py`

- Crawlers auto-discovered by importing Python files from source directories
- Each crawler has: `__id__`, `base_url`, `version` metadata
- Full-text search index for fast source lookup

### Server/API

**FastAPI Server**: `lncrawl/server/app.py`

- REST API at `/api`, frontend at `/`
- Endpoints in `lncrawl/server/api/`: novels, chapters, volumes, jobs, artifacts, auth, libraries, history, feedback, announcements, admin, settings, users
- `lncrawl/server/webview.py`: Desktop GUI via pywebview

### Output Generation

**Binder Service**: `lncrawl/services/binder/`

- `epub.py`: Native EPUB generation (primary format)
- `calibre.py`: Converts EPUB to other formats (MOBI, PDF, DOCX, etc.) via Calibre
- `json.py`, `text.py`: JSON and plain text formats

### Data Models

- **`lncrawl/models/`**: Chapter, Volume, Novel, SearchResult, Session
- **`lncrawl/dao/`**: Database access objects (SQLAlchemy/SQLModel)

### Services (via AppContext)

`lncrawl` is structured around a set of **services**, each responsible for a major piece of application functionality. All core services are accessed via the singleton `AppContext` (usually as `ctx` in code). This allows shared, on-demand initialization and simple dependency management throughout the app.

**Key services available from the app context:**

- **config**: Configuration manager (loads and saves user settings, environment variables, CLI flags)
- **db**: Database access (SQLModel, manages library, jobs, novels, chapters)
- **http**: HTTP client (handles web requests, session, caching, retries, Cloudflare support)
- **sources**: Source crawler registry/discovery (loads all available crawlers, search/index)
- **crawler**: The currently selected/active crawler instance (handles all scraping logic for a selected source)
- **firecrawl**: Optional Firecrawl fallback scraper for Cloudflare/anti-bot chapter pages. It is enabled when `FIRECRAWL_API_KEY` is set or `crawler.firecrawl_fallback_enabled` is true.
- **binder**: Output/binding manager (handles EPUB generation, invoking Calibre for conversions, text export)
- **jobs**: Background job/task queue (for crawling, downloads, conversions)
- **scheduler**: Job scheduler for recurring/background tasks
- **novels**: Novel library management (add/remove novels, metadata)
- **chapters**: Chapters manager (fetch/save chapter data)
- **volumes**: Volumes manager (volume/chapter grouping, manipulation)
- **images**: Chapter image download and processing
- **artifacts**: Build artifact management
- **users**: User account management
- **libraries**: User library collections
- **history**: Reading history tracking
- **feedback**: User feedback collection
- **announcements**: System announcements
- **admin**: Admin utilities
- **mail**: Mail service
- **files**: File system operations
- **tags**: Novel tagging system
- **secrets**: Secret/credential management

All services are **lazily loaded** as properties of the context to optimize performance and resource use.

For command-line tools, FastAPI server endpoints, and crawlers, you should always access shared services via `ctx` for consistency and compatibility.

Call `ctx.setup()` before use and `ctx.destroy()` on shutdown to close DB, mail, sources, and scheduler.

## Firecrawl Fallback Workflow

Some Chinese sources, such as Cloudflare-protected chapter pages, may load metadata and chapter lists with the local crawler but fail on chapter body download. The project has an optional Firecrawl fallback for those cases.

- Use `FIRECRAWL_API_KEY` from the environment; do not hard-code keys in source files or docs.
- Before a large crawl, probe one or two chapter URLs:

```bash
uv run python scripts/manual/manual_firecrawl_probe.py "https://www.69shuba.com/txt/48273/32028706"
```

- If the probe returns a non-empty `body_length`, run the normal crawl command. `LegacyCrawler.download_chapter_body()` and `SoupTemplate` automatically call `ctx.firecrawl.scrape_chapter()` when local extraction returns an empty body or raises and Firecrawl is enabled.
- Keep Firecrawl as a fallback, not the default crawler path. Prefer site-specific parsers for title, cover, author, catalog, and stable non-protected pages.
- For batch crawls, test first 3 chapters before downloading all chapters to avoid wasting Firecrawl quota on blocked or malformed pages.

## Creating a New Source Crawler

**Full guide:** [.github/docs/CREATING_CRAWLERS.md](.github/docs/CREATING_CRAWLERS.md)

**Recommended:** Copy **`sources/_examples/_01_general_soup.py`** and use **`GeneralSoupTemplate`** (`lncrawl.templates.soup.general`). Implement:

- **Required:** `parse_title(soup)`, `parse_cover(soup)`, `parse_chapter_list(soup)` (yield `Chapter`/`Volume`), `select_chapter_body(soup)` (return the chapter text Tag).
- **Optional:** `parse_authors(soup)`, `parse_summary(soup)`, `get_novel_soup()`, `initialize()`, `login()`.

For search use `_02_searchable_soup.py` (SearchableSoupTemplate)

For volumes use `_05_with_volume_soup.py` or `_07_optional_volume_soup.py`

For JS-heavy sites use browser examples (`_09`–`_17`).

Alternative: base **`Crawler`** with `read_novel_info()` and `download_chapter_body()` via `_00_basic.py`.

Test: `uv run python -m lncrawl -s "URL" --first 3 -f` and `uv run python -m lncrawl sources list | grep mysite`.

## Testing & Validation

There is **no pytest test suite**. CI (`.github/workflows/lint.yml`) validates across Python 3.9–3.14:

1. `uv run ruff check` and `uv run ruff format --check`
2. `uv run python -m build --wheel --no-isolation`
3. Install the wheel and run `lncrawl -ll sources list`
4. Optional live crawl integration test: `lncrawl -ll crawl 'URL' --first 2 --format epub --noin`

## Project Conventions

- **Python**: >=3.9. Ruff enforces line-length 100, target `py39`, ignores E203, E265, E501.
- **Version**: Stored in plain text at `lncrawl/VERSION`. Bumped via `scripts/bump.py`.
- **Dependencies**: Declared in `pyproject.toml`. Locked in `uv.lock`. Managed with `uv`.
- **Docker**: `Dockerfile.base` installs Calibre (required for MOBI/PDF/DOCX conversions). `compose.yml` brings up Postgres + the app server.
- **Git submodules**: Run `make submodule` (or `git submodule update --init --recursive --remote`) after cloning or pulling.

## Token Cost Control / 小说爬取成本控制

This project may involve large amounts of novel text, web HTML, logs, and download results. The current setup uses a token-billed Kimi API, so context consumption must be strictly controlled.

### Core Rules

1. Do **not** read full novel text when crawling, downloading chapters, or inspecting results.
2. Do **not** read complete download directories, full chapter text, full HTML pages, or full log files unless the user explicitly asks for it.
3. When debugging crawlers, use only a small sample—default to checking at most 1–3 chapters.
4. Do **not** dump full novel text, full HTML, or full logs into the conversation context.
5. Long-running crawl tasks should be turned into commands for the user to run in a normal terminal; do not have the agent continuously monitor them.
6. When inspecting crawl results, prefer writing scripts that generate summaries, such as chapter counts, empty chapters, overly short chapters, failed URLs, and word-count statistics.
7. On errors, look only at the last 50–100 lines of logs, or read a concise error summary.
8. Before reading large directories like `data`, `output`, `novels`, `logs`, `html`, `txt`, or `jsonl`, state the reason and ask the user first.
9. After completing each major phase, remind the user to run `/compact` to compress context.

### Recommended Workflow

- **Agent handles**: writing crawlers, modifying code, designing data structures, writing inspection scripts, and reviewing a small number of error samples.
- **Normal terminal handles**: long-duration downloads, large-scale crawling, and batch cleaning.
- **Inspection scripts handle**: statistical summaries instead of having the Agent read the full text.

不要全量读取小说原文、下载目录、日志和生成稿。
默认只读取摘要、人物状态、当前任务文件。
需要读取原文时，只读取用户指定的章节范围。
爬虫任务只检查少量日志和状态，不扫描全部下载内容。
