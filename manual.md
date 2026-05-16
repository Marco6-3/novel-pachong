# Lightnovel Crawler 使用手册

**版本**: 4.2.1
**许可**: GPLv3
**Python**: 3.9+
**仓库**: https://github.com/lncrawl/lightnovel-crawler

---

## 目录

1. [项目简介](#1-项目简介)
2. [安装方式](#2-安装方式)
3. [快速开始](#3-快速开始)
4. [命令行参考](#4-命令行参考)
5. [Web 界面](#5-web-界面)
6. [配置管理](#6-配置管理)
7. [输出格式](#7-输出格式)
8. [支持的站点源](#8-支持的站点源)
9. [Docker 部署](#9-docker-部署)
10. [开发者指南](#10-开发者指南)
11. [添加新站点源](#11-添加新站点源)
12. [项目架构](#12-项目架构)
13. [常见问题](#13-常见问题)

---

## 1. 项目简介

Lightnovel Crawler 是一个从各种在线小说网站下载网络小说并生成电子书的工具。支持 358+ 个站点源和 393 个爬虫，可输出 EPUB、PDF、MOBI、DOCX 等多种格式。

**核心功能**:
- 从支持的小说网站抓取章节内容
- 将小说保存为电子书格式（EPUB、PDF、MOBI、DOCX 等）
- 跨站点搜索小说
- 提供 Web 界面和 REST API
- 支持后台任务队列和批量下载
- 内置阅读器

---

## 2. 安装方式

### 2.1 独立可执行文件

| 平台 | 下载链接 |
|------|----------|
| Windows | [lncrawl.exe](https://go.bitanon.dev/lncrawl-windows) |
| Linux | [lncrawl](https://go.bitanon.dev/lncrawl-linux) |
| macOS | [lncrawl](https://go.bitanon.dev/lncrawl-mac) |

下载后直接双击运行即可。

### 2.2 通过 pip 安装

```bash
pip install -U lightnovel-crawler
```

从 GitHub 安装（稳定版）:
```bash
pip install -U git+https://github.com/lncrawl/lightnovel-crawler.git#egg=lightnovel-crawler
```

从 GitHub 安装（开发版）:
```bash
pip install -U https://github.com/lncrawl/lightnovel-crawler/tarball/refs/heads/dev#egg=lightnovel-crawler
```

验证安装:
```bash
lncrawl -h
# 如果找不到命令，尝试:
python3 -m lncrawl -h
```

### 2.3 Docker 安装

```bash
docker pull ghcr.io/lncrawl/lightnovel-crawler
```

### 2.4 从源码安装（开发者）

需要先安装 [uv](https://docs.astral.sh/uv/) 包管理器:

```bash
git clone https://github.com/lncrawl/lightnovel-crawler.git
cd lightnovel-crawler
make install    # 自动同步子模块、安装依赖
```

或手动:
```bash
git submodule update --init --recursive
uv sync --extra dev
```

### 2.5 Calibre（可选）

如需输出 PDF、MOBI、DOCX 等格式，需要安装 [Calibre](https://calibre-ebook.com/download)。安装后将 `ebook-convert` 所在目录添加到系统 PATH。

EPUB、TXT、JSON 格式无需 Calibre。

---

## 3. 快速开始

### 3.1 图形界面模式

直接运行可执行文件或在终端输入 `lncrawl`（不带任何参数），会启动内置的 Web 界面：

```bash
lncrawl
```

默认访问地址: **http://localhost:8080**
默认管理员账号: `admin` / `admin`

### 3.2 命令行下载

下载指定 URL 小说的前 10 章，输出为 EPUB:

```bash
lncrawl -ll crawl "https://example.com/novel/1234" -f epub --first 10
```

### 3.3 搜索并下载

```bash
# 搜索小说
lncrawl search "solo leveling"

# 限定站点搜索
lncrawl search "overlord" --source "novelfull"
```

---

## 4. 命令行参考

### 4.1 全局选项

| 选项 | 缩写 | 说明 |
|------|------|------|
| `--verbose` | `-l` | 日志级别。`-l` = warn, `-ll` = info, `-lll` = debug |
| `--config` | `-c PATH` | 指定配置文件路径 |
| `--help` | `-h` | 显示帮助信息 |

### 4.2 子命令概览

| 命令 | 说明 |
|------|------|
| `version` | 显示当前版本 |
| `config` | 查看和修改配置 |
| `sources` | 管理站点源 |
| `crawl` | 从小说页面 URL 下载 |
| `search` | 搜索小说 |
| `server` | 启动 Web 服务器 |

### 4.3 `crawl` 命令

```bash
lncrawl crawl [OPTIONS] [URL]
```

| 选项 | 说明 |
|------|------|
| `--noin` | 禁用交互模式 |
| `--all` | 下载所有章节 |
| `--first N` | 下载前 N 章 |
| `--last N` | 下载最新 N 章 |
| `-f, --format FORMAT` | 输出格式（可多次指定） |
| `--user USERNAME` | 用户名/邮箱 |
| `--pass PASSWORD` | 密码/令牌 |

示例:
```bash
# 非交互模式下载全部章节
lncrawl --noin crawl "https://example.com/novel/1" --all -f epub -f json

# 下载最新 5 章
lncrawl crawl "https://example.com/novel/1" --last 5 -f epub

# 需要登录的站点
lncrawl crawl "https://example.com/novel/1" --user "my@email.com" --pass "secret"
```

### 4.4 `search` 命令

```bash
lncrawl search [OPTIONS] [QUERY]
```

| 选项 | 缩写 | 说明 |
|------|------|------|
| `--source` | `-s` | 过滤站点源 |
| `--concurrency` | `-c` | 并发搜索数（默认 15，最大 25） |
| `--limit` | `-l` | 最大结果数（默认 10，最大 25） |
| `--timeout` | `-t` | 搜索超时秒数（默认 30） |

示例:
```bash
lncrawl search "reincarnation" --limit 20 --concurrency 10
lncrawl search "overlord" --source "novelfull" --timeout 60
```

### 4.5 `server` 命令

```bash
lncrawl server [OPTIONS]
```

| 选项 | 缩写 | 说明 |
|------|------|------|
| `--host` | `-h` | 服务器地址（默认 `0.0.0.0`） |
| `--port` | `-p` | 服务器端口（默认 `8080`） |
| `--watch` | `-w` | 启用热重载模式 |
| `--worker` | `-n` | 工作进程数（默认 `1`） |

示例:
```bash
lncrawl -ll server                    # 启动服务器
lncrawl -ll server -p 9000            # 使用 9000 端口
lncrawl -ll server --watch            # 热重载开发模式
lncrawl -ll server -n 4               # 4 个工作进程
```

### 4.6 `sources` 命令

```bash
lncrawl sources COMMAND
```

子命令:
- `list` — 列出所有可用站点源
- `view` — 查看某个站点源详情
- `create` — 交互式创建新站点源

---

## 5. Web 界面

不带子命令启动 `lncrawl` 时，会自动打开 Web 界面（基于 pywebview）。

### 5.1 功能模块

- **Crawlers（爬虫）** — 浏览和选择支持的站点源
- **Requests（请求）** — 管理下载任务
- **Novels（小说）** — 查看已下载的小说库
- **Reader（阅读器）** — 在线阅读已下载的小说
- **Libraries（书库）** — 组织和管理小说集合
- **Settings（设置）** — 修改应用配置

### 5.2 REST API

服务器提供 REST API，基础路径为 `/api`:

| 端点 | 说明 |
|------|------|
| `/api/novels` | 小说管理 |
| `/api/chapters` | 章节管理 |
| `/api/volumes` | 卷管理 |
| `/api/jobs` | 后台任务管理 |
| `/api/artifacts` | 生成的电子书管理 |
| `/api/auth` | 认证 |
| `/api/libraries` | 书库管理 |
| `/docs` | Swagger API 文档 |
| `/redoc` | ReDoc API 文档 |
| `/openapi.json` | OpenAPI 规范 |

---

## 6. 配置管理

### 6.1 配置文件位置

配置文件默认存储在应用数据目录下的 `config.json`。可通过环境变量 `LNCRAWL_DATA_PATH` 覆盖。

### 6.2 查看配置

```bash
# 查看全部配置
lncrawl config view

# 以 YAML 格式查看
lncrawl config view --format yaml

# 以 JSON 格式查看
lncrawl config view --format json

# 查看特定配置项
lncrawl config get app openai_api_key
lncrawl config get crawler runner_concurrency
lncrawl config get server base_url
```

### 6.3 修改配置

```bash
lncrawl config set server base_url "https://example.com"
lncrawl config set crawler runner_concurrency "10"
lncrawl config set mail smtp_port "587"
```

### 6.4 配置分组

#### `app` — 应用设置

| 键 | 说明 | 默认值 |
|----|------|--------|
| `openai_api_key` | OpenAI API 密钥（用于 AI 功能） | 空 |
| `admin_email` | 管理员邮箱 | `"admin"` |
| `admin_password` | 管理员密码 | `"admin"` |

#### `database` — 数据库设置

| 键 | 说明 | 默认值 |
|----|------|--------|
| `url` | 数据库连接 URL | SQLite（应用目录下） |
| `pool_size` | 连接池大小 | `10` |
| `pool_timeout` | 连接池超时（秒） | `30` |
| `pool_recycle` | 连接回收间隔（秒） | `3600` |
| `connect_timeout` | 连接超时（秒） | `10` |

支持的数据库：
- SQLite: `sqlite:////path/to/sqlite.db`
- PostgreSQL: `postgresql+psycopg://user:pass@host:5432/dbname`
- MySQL: `mysql+pymysql://user:pass@host:3306/dbname`

也可通过环境变量 `DATABASE_URL` 设置。

#### `crawler` — 爬虫设置

| 键 | 说明 | 默认值 |
|----|------|--------|
| `can_use_browser` | 是否允许浏览器自动化 | `true` |
| `selenium_grid` | Selenium Grid URL | 空 |
| `ignore_images` | 忽略图片 | `false` |
| `runner_concurrency` | 并发任务数 | `5` |
| `runner_cooldown` | 调度器冷却（秒） | `1` |
| `disk_size_limit_mb` | 磁盘空间限制（MB，0=不限） | `0` |
| `cleaner_cooldown` | 清理间隔（秒） | `1800` |
| `runner_reset_interval` | 调度器重置间隔（秒） | `14400` |

#### `server` — 服务器设置

| 键 | 说明 | 默认值 |
|----|------|--------|
| `base_url` | 服务器基础 URL | `http://localhost:8080` |
| `token_secret` | JWT 签名密钥 | 随机生成 |
| `token_algorithm` | JWT 算法 | `HS256` |
| `token_expiry_minutes` | 令牌过期时间（分钟） | `10080`（7天） |

#### `mail` — 邮件设置

| 键 | 说明 | 默认值 |
|----|------|--------|
| `smtp_server` | SMTP 服务器 | `"localhost"` |
| `smtp_port` | SMTP 端口 | `1025` |
| `smtp_username` | SMTP 用户名 | 空 |
| `smtp_password` | SMTP 密码 | 空 |
| `smtp_sender` | 发件人地址 | 空 |

### 6.5 环境变量

| 变量 | 说明 |
|------|------|
| `LNCRAWL_DATA_PATH` | 应用数据目录 |
| `LNCRAWL_CONFIG` | 配置文件路径 |
| `LNCRAWL_LOG_LEVEL` | 日志级别 |
| `DATABASE_URL` | 数据库连接 URL |
| `SELENIUM_GRID` | Selenium Grid URL |

---

## 7. 输出格式

### 7.1 原生支持（无需额外安装）

| 格式 | 说明 | 适用场景 |
|------|------|----------|
| **EPUB** | 标准电子书格式 | 大部分电子书阅读器、APP |
| **TXT** | 纯文本文件 | 任何文本编辑器 |
| **JSON** | 结构化章节数据 | 开发者、脚本解析 |

### 7.2 需要 Calibre 的格式

| 格式 | 说明 | 适用场景 |
|------|------|----------|
| **PDF** | 可移植文档格式 | 通用、打印 |
| **MOBI** | Kindle 电子书（旧） | 旧版 Kindle |
| **AZW3** | Kindle 电子书（新） | 新版 Kindle |
| **DOCX** | Word 文档 | MS Word、LibreOffice |
| **RTF** | 富文本格式 | WordPad 等 |
| **FB2** | FictionBook 格式 | FB2 阅读器 |
| **LIT** | Microsoft Reader | 旧版 MS Reader |
| **LRF** | Sony 电子书格式 | Sony 阅读器 |
| **PDB** | PalmDoc/Plucker | PalmOS 等旧设备 |
| **RB** | RocketBook | 旧版阅读器 |
| **TCR** | Psion 电子书 | Psion 设备 |

---

## 8. 支持的站点源

项目当前支持 **358 个站点源**，涵盖 **393 个爬虫**，覆盖以下语言:

| 语言代码 | 语言 |
|----------|------|
| `en` | 英语（按字母 a-z 分目录） |
| `zh` | 中文 |
| `ja` | 日语 |
| `ko` | 韩语 |
| `es` | 西班牙语 |
| `fr` | 法语 |
| `pt` | 葡萄牙语 |
| `ru` | 俄语 |
| `ar` | 阿拉伯语 |
| `id` | 印尼语 |
| `tr` | 土耳其语 |
| `vi` | 越南语 |
| `multi` | 多语言站点 |

查看所有支持的站点:
```bash
lncrawl sources list
```

站点源索引文件: `sources/_index.json`

---

## 9. Docker 部署

### 9.1 快速启动

```bash
mkdir -p lncrawl-data
docker pull ghcr.io/lncrawl/lightnovel-crawler
docker run -v ./lncrawl-data:/data -it -p 8080:8080 --name lncrawl-server ghcr.io/lncrawl/lightnovel-crawler -ll server
```

访问 http://localhost:8080，默认账号: `admin` / `admin`

### 9.2 Docker Compose（含 PostgreSQL）

项目根目录的 `compose.yml` 定义了完整的服务栈:

```yaml
# 服务组成:
# - postgres: PostgreSQL 数据库（端口 5432）
# - server: Lightnovel Crawler 服务（端口 8080）
```

启动:
```bash
make docker-up      # 或: docker compose up -d
```

停止:
```bash
make docker-down    # 或: docker compose down
```

查看日志:
```bash
make docker-logs    # 或: docker compose logs -f
```

### 9.3 构建自定义镜像

```bash
make docker-build   # 先构建基础镜像（含 Calibre），再构建应用镜像
```

分步:
```bash
make docker-base    # 仅构建基础镜像
```

---

## 10. 开发者指南

### 10.1 开发环境设置

前置条件: 安装 [uv](https://docs.astral.sh/uv/)

```bash
git clone https://github.com/lncrawl/lightnovel-crawler.git
cd lightnovel-crawler
make install    # 同步子模块 + 安装依赖
make start      # 启动开发服务器
```

### 10.2 Makefile 命令参考

#### 安装与同步

| 命令 | 说明 |
|------|------|
| `make` / `make all` | 等同于 `make install` |
| `make setup` | 同步子模块 + 安装 uv |
| `make install` | setup + uv sync |
| `make sync` | 仅 uv sync |
| `make upgrade` | setup + uv sync --upgrade |

#### 开发工具

| 命令 | 说明 |
|------|------|
| `make start` | 启动后端服务器 |
| `make watch` | 启动后端服务器（热重载） |
| `make lint` | 运行 ruff 格式检查 |
| `make lint-fix` | 运行 ruff 格式修复 |
| `make add-source` | 交互式创建新站点源 |

#### 版本管理

| 命令 | 说明 |
|------|------|
| `make version` | 打印当前版本 |
| `make patch` | 递增补丁版本号 |
| `make minor` | 递增次版本号 |
| `make major` | 递增主版本号 |

#### 构建

| 命令 | 说明 |
|------|------|
| `make build` | 完整构建（版本 + 安装 + wheel + exe） |
| `make build-wheel` | 构建 Python wheel |
| `make build-exe` | 构建 PyInstaller 可执行文件 |

#### 依赖管理

| 命令 | 说明 |
|------|------|
| `make add-dep <pkg>` | 添加运行时依赖 |
| `make add-dev <pkg>` | 添加开发依赖 |
| `make rm-dep <pkg>` | 移除运行时依赖 |
| `make rm-dev <pkg>` | 移除开发依赖 |

#### 其他

| 命令 | 说明 |
|------|------|
| `make clean` | 清理构建产物、虚拟环境、缓存 |
| `make submodule` | 同步 git 子模块 |
| `make index-gen` | 生成站点源索引 |
| `make check-sources` | 检查站点源有效性 |

### 10.3 代码规范

- 使用 **ruff** 进行代码格式化和检查
- 行长度限制: 100 字符
- 目标 Python 版本: 3.9+
- 导入排序: `lncrawl` 作为 first-party 包

运行检查:
```bash
make lint
```

自动修复:
```bash
make lint-fix
```

### 10.4 数据模型

数据库使用 SQLModel（基于 SQLAlchemy），主要模型:

| 模型 | 说明 |
|------|------|
| `User` / `UserToken` | 用户与认证令牌 |
| `Novel` | 小说元数据 |
| `Volume` | 卷 |
| `Chapter` | 章节 |
| `ChapterImage` | 章节内图片 |
| `Library` / `LibraryNovel` | 书库与小说关联 |
| `Artifact` | 生成的电子书文件 |
| `Job` | 后台任务 |
| `Tag` | 标签 |
| `ReadHistory` | 阅读历史 |
| `Secret` | 密钥存储 |
| `Feedback` | 用户反馈 |
| `Announcement` | 公告 |

任务类型 (`JobType`):
- `NOVEL` (0) / `NOVEL_BATCH` (1) — 小说级任务
- `FULL_NOVEL` (5) / `FULL_NOVEL_BATCH` (6) — 完整小说任务
- `CHAPTER` (10) / `CHAPTER_BATCH` (11) — 章节级任务
- `VOLUME` (20) / `VOLUME_BATCH` (21) — 卷级任务
- `IMAGE` (30) / `IMAGE_BATCH` (31) — 图片任务
- `ARTIFACT` (40) / `ARTIFACT_BATCH` (41) — 电子书生成任务

---

## 11. 添加新站点源

### 11.1 使用交互式向导（推荐）

```bash
make add-source
# 或
uv run python -m lncrawl -ll sources create
```

向导会引导你完成创建过程，也可使用 AI 辅助生成代码。

### 11.2 手动创建

1. 选择一个示例模板（位于 `sources/_examples/`）:

| 模板 | 说明 |
|------|------|
| `_00_basic.py` | 基础 Crawler 类 |
| `_01_general_soup.py` | 通用 BeautifulSoup 模板（推荐） |
| `_02_searchable_soup.py` | 支持搜索的 BeautifulSoup 模板 |
| `_05_with_volume_soup.py` | 带卷结构的模板 |
| `_07_optional_volume_soup.py` | 可选卷结构的模板 |
| `_09`–`_17` | 浏览器/JS 渲染模板 |

2. 将文件复制到对应语言目录: `sources/{lang}/`
3. 实现必要方法:

**使用 GeneralSoupTemplate（推荐）**:
```python
from lncrawl.templates.soup.general import GeneralSoupTemplate

class MyCrawler(GeneralSoupTemplate):
    __id__ = "my_crawler_id"
    base_url = ["https://example.com/"]
    version = 1

    def parse_title(self, soup): ...
    def parse_cover(self, soup): ...
    def parse_chapter_list(self, soup): ...
        # yield Chapter(...) 或 Volume(...)
    def select_chapter_body(self, soup): ...
```

**可选方法**:
- `parse_authors(soup)` — 解析作者
- `parse_summary(soup)` — 解析简介
- `get_novel_soup()` — 自定义小说页面获取
- `initialize()` — 初始化
- `login(username, password)` — 登录

4. 验证:
```bash
uv run python -m lncrawl -s "https://example.com/novel/123" --first 3 -f
uv run python -m lncrawl sources list | grep mysite
```

### 11.3 可用模板类

| 模板 | 位置 | 用途 |
|------|------|------|
| `GeneralSoupTemplate` | `lncrawl.templates.soup.general` | 通用 BeautifulSoup 爬虫 |
| `SearchableSoupTemplate` | `lncrawl.templates.soup.searchable` | 支持搜索的爬虫 |
| `WordPressTemplate` | `lncrawl.templates.soup.wordpress` | WordPress 站点 |
| `MadaraTemplate` | `lncrawl.templates.soup.madara` | Madara 主题站点 |
| `NovelFullTemplate` | `lncrawl.templates.soup.novelfull` | NovelFull 类站点 |
| `FreeWebNovelTemplate` | `lncrawl.templates.soup.freewebnovel` | FreeWebNovel 类站点 |

---

## 12. 项目架构

### 12.1 目录结构

```
novel-pachong/
├── lncrawl/                    # 主包
│   ├── __main__.py             # 入口点
│   ├── app.py                  # CLI 设置（Typer）
│   ├── context.py              # AppContext 单例
│   ├── config.py               # 配置管理
│   ├── commands/               # CLI 子命令
│   │   ├── crawl.py            # crawl 命令
│   │   ├── search.py           # search 命令
│   │   ├── server.py           # server 命令
│   │   ├── config.py           # config 命令
│   │   ├── sources/            # sources 命令
│   │   └── version.py          # version 命令
│   ├── core/                   # 核心模块
│   │   ├── crawler.py          # Crawler 基类
│   │   ├── scraper.py          # Scraper 基类（HTTP/BS4/Cloudflare）
│   │   ├── taskman.py          # 任务管理器（线程池）
│   │   ├── browser.py          # 浏览器自动化
│   │   ├── cleaner.py          # 内容清理
│   │   └── soup.py             # BeautifulSoup 辅助
│   ├── templates/              # 爬虫模板
│   │   └── soup/               # BeautifulSoup 模板
│   ├── services/               # 服务层
│   │   ├── binder/             # 电子书生成（EPUB/Calibre/JSON/TXT）
│   │   ├── sources/            # 站点源注册与发现
│   │   ├── crawler.py          # 爬虫服务
│   │   ├── db.py               # 数据库服务
│   │   ├── novels.py           # 小说管理
│   │   ├── chapters.py         # 章节管理
│   │   ├── volumes.py          # 卷管理
│   │   ├── jobs/               # 任务队列
│   │   └── scheduler/          # 任务调度器
│   ├── server/                 # FastAPI 服务器
│   │   ├── app.py              # FastAPI 应用
│   │   ├── api/                # REST API 端点
│   │   ├── security.py         # JWT 认证
│   │   └── web/                # 前端静态文件
│   ├── dao/                    # 数据模型（SQLModel）
│   ├── models/                 # 业务模型
│   ├── utils/                  # 工具函数
│   ├── migrations/             # 数据库迁移（Alembic）
│   ├── assets/                 # 静态资源
│   └── webdriver/              # WebDriver 配置
├── sources/                    # 站点爬虫源码
│   ├── _index.json             # 站点索引
│   ├── _examples/              # 示例模板
│   ├── en/                     # 英语站点（按字母分）
│   ├── zh/                     # 中文站点
│   ├── ja/                     # 日语站点
│   └── ...                     # 其他语言
├── scripts/                    # 辅助脚本
├── res/                        # 资源文件（截图等）
├── etc/                        # 配置文件
├── pyproject.toml              # 项目配置
├── Makefile                    # 构建命令
├── Dockerfile                  # Docker 构建
├── Dockerfile.base             # Docker 基础镜像
├── compose.yml                 # Docker Compose
└── AGENTS.md                   # AI 助手指南
```

### 12.2 核心服务（通过 AppContext 访问）

所有核心服务通过 `AppContext` 单例（通常为 `ctx`）懒加载访问:

| 服务 | 说明 |
|------|------|
| `ctx.config` | 配置管理器 |
| `ctx.db` | 数据库访问 |
| `ctx.http` | HTTP 客户端（含重试、Cloudflare 处理） |
| `ctx.sources` | 站点源注册/发现 |
| `ctx.crawler` | 当前活跃爬虫实例 |
| `ctx.binder` | 电子书生成 |
| `ctx.jobs` | 后台任务队列 |
| `ctx.novels` | 小说库管理 |
| `ctx.chapters` | 章节管理 |
| `ctx.volumes` | 卷管理 |
| `ctx.images` | 图片管理 |
| `ctx.users` | 用户管理 |
| `ctx.scheduler` | 任务调度器 |
| `ctx.logger` | 日志管理 |
| `ctx.files` | 文件管理 |

### 12.3 请求流程

```
用户输入 URL → ctx.sources.get_crawler(url) → 匹配站点源
    → crawler.fetch_novel() → 获取小说元数据、章节列表
    → crawler.fetch_chapter() → 并发下载章节内容
    → ctx.binder.make_artifact() → 生成电子书
```

---

## 13. 常见问题

### Q: 命令找不到 `lncrawl`

尝试:
```bash
python3 -m lncrawl
# 或
python -m lncrawl
# 或
pip install -U lightnovel-crawler
```

### Q: 无法生成 PDF/MOBI/DOCX

需要安装 [Calibre](https://calibre-ebook.com/download) 并将 `ebook-convert` 添加到 PATH。

### Q: 下载速度很慢

- 减少并发数（某些站点有速率限制）
- 检查网络连接
- 尝试使用代理

### Q: 站点不被支持

```bash
# 查看所有支持的站点
lncrawl sources list

# 或提交 issue 请求添加
```

### Q: 数据库问题

默认使用 SQLite。如需更换:
```bash
lncrawl config set database url "postgresql+psycopg://user:pass@host:5432/dbname"
```

或设置环境变量:
```bash
export DATABASE_URL="postgresql+psycopg://user:pass@host:5432/dbname"
```

### Q: 忘记管理员密码

默认密码为 `admin`。修改:
```bash
lncrawl config set app admin_password "your_new_password"
```

### Q: Windows 编码问题

项目在 Windows 上推荐使用 PowerShell 7+。如遇中文乱码，确保:
- 使用 PowerShell 7（pwsh）
- 文件使用 UTF-8 编码
- Python 环境设置 `PYTHONUTF8=1`

---

> 本文档基于 Lightnovel Crawler v4.2.1。如需最新信息，请参考项目 [README.md](README.md) 和 [AGENTS.md](AGENTS.md)。
