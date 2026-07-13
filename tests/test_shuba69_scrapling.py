from concurrent.futures import ThreadPoolExecutor
import sys
import threading
import time
from types import ModuleType, SimpleNamespace
from unittest import TestCase, mock

from lncrawl.core.soup import PageSoup
from lncrawl.services.scrapling import ScraplingService
from sources.zh.shuba69_scrapling import (
    _RECOVERY_THRESHOLD,
    Shuba69ScraplingCrawler,
    _AdaptiveRateLimiter,
)


class AdaptiveRateLimiterTest(TestCase):
    def test_request_slot_enforces_current_worker_limit(self):
        limiter = _AdaptiveRateLimiter(initial_workers=2, min_workers=1, max_workers=4)
        active = 0
        maximum_active = 0
        lock = threading.Lock()

        def work():
            nonlocal active, maximum_active
            with limiter.request_slot():
                with lock:
                    active += 1
                    maximum_active = max(maximum_active, active)
                time.sleep(0.03)
                with lock:
                    active -= 1

        with ThreadPoolExecutor(max_workers=6) as executor:
            list(executor.map(lambda _: work(), range(6)))

        self.assertEqual(maximum_active, 2)
        self.assertEqual(limiter.active_requests, 0)

    def test_rate_limit_reduces_workers_and_blocks_new_request(self):
        limiter = _AdaptiveRateLimiter(initial_workers=4, min_workers=1, max_workers=4)
        limiter.record_rate_limit(retry_after=0.05)

        started = time.monotonic()
        with limiter.request_slot():
            pass

        self.assertEqual(limiter.current_workers, 2)
        self.assertGreaterEqual(time.monotonic() - started, 0.04)

    def test_successful_window_additively_recovers_workers(self):
        limiter = _AdaptiveRateLimiter(initial_workers=2, min_workers=1, max_workers=3)
        for _ in range(_RECOVERY_THRESHOLD):
            limiter.record_success()
        self.assertEqual(limiter.current_workers, 3)


class ScraplingServiceTest(TestCase):
    def test_fast_path_reuses_browser_headers_and_cookies(self):
        fake_fetchers = ModuleType("scrapling.fetchers")

        class FakeSession:
            def __init__(self, **kwargs):
                pass

            def start(self):
                pass

            def fetch(self, url, **kwargs):
                return SimpleNamespace(
                    status=200,
                    html_content="<html>warmed</html>",
                    request_headers={"user-agent": "Browser UA", "referer": "https://google.com/"},
                    cookies=({"name": "clearance", "value": "token"},),
                )

            def close(self):
                pass

        fake_fetchers.StealthySession = FakeSession
        fast_response = SimpleNamespace(
            status_code=200,
            content='<div class="txtnav">第一章</div>'.encode("gbk"),
        )
        fast_session = mock.Mock()
        fast_session.get.return_value = fast_response

        with (
            mock.patch.dict(sys.modules, {"scrapling.fetchers": fake_fetchers}),
            mock.patch("curl_cffi.requests.Session", return_value=fast_session) as session_class,
        ):
            service = ScraplingService(max_sessions=1)
            service.get_html("https://example.com/warm")
            soup = service.get_fast_soup("https://example.com/chapter", encoding="gbk")
            service.close()

        self.assertEqual(soup.select_one(".txtnav").get_text(strip=True), "第一章")
        session_class.assert_called_once_with(impersonate="chrome")
        kwargs = fast_session.get.call_args.kwargs
        self.assertEqual(kwargs["headers"]["user-agent"], "Browser UA")
        self.assertEqual(kwargs["cookies"], {"clearance": "token"})

    def test_challenged_fast_path_discards_stale_identity(self):
        service = ScraplingService(max_sessions=1)
        service._browser_headers = {"user-agent": "Browser UA"}
        challenged = SimpleNamespace(
            status_code=403,
            content=b"<title>Just a moment...</title>",
        )
        fast_session = mock.Mock()
        fast_session.get.return_value = challenged
        with mock.patch("curl_cffi.requests.Session", return_value=fast_session):
            with self.assertRaises(ConnectionError):
                service.get_fast_content("https://example.com/chapter")
        self.assertFalse(service.fast_path_ready)
        service.close()

    def test_fast_path_reuses_one_curl_session_per_caller_thread(self):
        service = ScraplingService(max_sessions=1)
        service._browser_headers = {"user-agent": "Browser UA"}
        fast_session = mock.Mock()
        fast_session.get.return_value = SimpleNamespace(status_code=200, content=b"ok")

        with mock.patch("curl_cffi.requests.Session", return_value=fast_session) as session_class:
            service.get_fast_content("https://example.com/1")
            service.get_fast_content("https://example.com/2")
            service.close()

        session_class.assert_called_once_with(impersonate="chrome")
        self.assertEqual(fast_session.get.call_count, 2)

    def test_bulk_fast_path_reuses_connections_across_many_requests(self):
        service = ScraplingService(max_sessions=10)
        service._browser_headers = {"user-agent": "Browser UA"}
        created_sessions = []

        class FakeCurlSession:
            def __init__(self, **kwargs):
                self.calls = 0
                created_sessions.append(self)

            def get(self, *args, **kwargs):
                self.calls += 1
                time.sleep(0.005)
                return SimpleNamespace(status_code=200, content=b"ok")

            def close(self):
                pass

        with mock.patch("curl_cffi.requests.Session", side_effect=FakeCurlSession):
            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(
                    executor.map(
                        service.get_fast_content,
                        (f"https://example.com/{index}" for index in range(40)),
                    )
                )
            service.close()

        self.assertEqual(results, [b"ok"] * 40)
        self.assertLessEqual(len(created_sessions), 4)
        self.assertEqual(sum(item.calls for item in created_sessions), 40)

    def test_missing_managed_browser_falls_back_to_installed_chrome(self):
        fake_fetchers = ModuleType("scrapling.fetchers")
        attempts = []

        class FakeSession:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def start(self):
                attempts.append(self.kwargs)
                if not self.kwargs.get("real_chrome"):
                    raise RuntimeError("Executable doesn't exist at managed/chromium")

            def fetch(self, url, **kwargs):
                return SimpleNamespace(status=200, html_content=f"<html>{url}</html>")

            def close(self):
                pass

        fake_fetchers.StealthySession = FakeSession
        with mock.patch.dict(sys.modules, {"scrapling.fetchers": fake_fetchers}):
            service = ScraplingService(max_sessions=1)
            html = service.get_html("https://example.com")
            service.close()

        self.assertIn("https://example.com", html)
        self.assertEqual(len(attempts), 2)
        self.assertNotIn("real_chrome", attempts[0])
        self.assertTrue(attempts[1]["real_chrome"])

    def test_sessions_are_reused_and_stay_on_owner_threads(self):
        fake_fetchers = ModuleType("scrapling.fetchers")
        started = []
        fetched = []
        closed = []
        records_lock = threading.Lock()

        class FakeSession:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.owner = None

            def start(self):
                self.owner = threading.get_ident()
                with records_lock:
                    started.append((self.owner, self.kwargs))

            def fetch(self, url, **kwargs):
                if threading.get_ident() != self.owner:
                    raise AssertionError("session used outside its owner thread")
                time.sleep(0.01)
                with records_lock:
                    fetched.append((self.owner, url, kwargs))
                return SimpleNamespace(status=200, html_content=f"<html>{url}</html>")

            def close(self):
                if threading.get_ident() != self.owner:
                    raise AssertionError("session closed outside its owner thread")
                with records_lock:
                    closed.append(self.owner)

        fake_fetchers.StealthySession = FakeSession

        with mock.patch.dict(sys.modules, {"scrapling.fetchers": fake_fetchers}):
            service = ScraplingService(max_sessions=2)

            def fetch_pair(prefix):
                return [service.get_html(f"{prefix}/{index}") for index in range(2)]

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(fetch_pair, ("a", "b")))
            service.close()

        self.assertEqual(len(results), 2)
        self.assertEqual(len(started), 2)
        self.assertEqual(len(fetched), 4)
        self.assertCountEqual(closed, [owner for owner, _ in started])
        self.assertTrue(all(config["disable_resources"] for _, config in started))
        self.assertTrue(all(config["retries"] == 1 for _, config in started))


class Shuba69ParsingTest(TestCase):
    def test_low_latency_fetch_prefers_warmed_http_transport(self):
        crawler = Shuba69ScraplingCrawler()
        crawler.initialize()
        crawler.set_chapter_request_limit(2)
        expected = PageSoup.create('<div class="txtnav">fast</div>')
        service = mock.Mock(enabled=True, fast_path_ready=True)
        service.get_fast_soup.return_value = expected
        crawler._scrapling = service
        self.addCleanup(crawler.close)

        result = crawler._fetch_soup("https://example.com/chapter")

        self.assertIs(result, expected)
        service.get_fast_soup.assert_called_once()
        service.get_soup.assert_not_called()

    def test_bulk_fetch_also_uses_warmed_http_transport(self):
        crawler = Shuba69ScraplingCrawler()
        crawler.initialize()
        crawler.set_chapter_request_limit(100)
        expected = PageSoup.create('<div class="txtnav">fast</div>')
        service = mock.Mock(enabled=True, fast_path_ready=True)
        service.get_fast_soup.return_value = expected
        crawler._scrapling = service
        self.addCleanup(crawler.close)

        result = crawler._fetch_soup("https://example.com/chapter")

        self.assertIs(result, expected)
        service.get_fast_soup.assert_called_once()
        service.get_soup.assert_not_called()

    def test_soft_block_on_fast_path_refreshes_in_browser_immediately(self):
        crawler = Shuba69ScraplingCrawler()
        crawler.initialize()
        crawler.set_chapter_request_limit(50)
        blocked = PageSoup.create("<html><title>Please wait</title></html>")
        expected = PageSoup.create('<div class="txtnav">' + "正文" * 60 + "</div>")
        service = mock.Mock(enabled=True, fast_path_ready=True)
        service.get_fast_soup.return_value = blocked
        service.get_soup.return_value = expected
        crawler._scrapling = service
        self.addCleanup(crawler.close)

        result = crawler._fetch_soup(
            "https://example.com/chapter",
            required_selector=".txtnav",
            min_text_length=100,
        )

        self.assertIs(result, expected)
        service.invalidate_fast_path.assert_called_once()
        service.get_soup.assert_called_once_with("https://example.com/chapter")
        self.assertEqual(crawler._rate_limiter.current_workers, 2)

    def test_small_request_uses_single_browser_fallback_session(self):
        crawler = Shuba69ScraplingCrawler()
        crawler.initialize()
        crawler.set_chapter_request_limit(3)
        service = crawler.scrapling
        self.addCleanup(crawler.close)

        self.assertTrue(crawler._low_latency_mode)
        self.assertEqual(service._max_sessions, 1)

    def test_large_request_keeps_adaptive_browser_pool(self):
        crawler = Shuba69ScraplingCrawler()
        crawler.initialize()
        crawler.set_chapter_request_limit(10)
        service = crawler.scrapling
        self.addCleanup(crawler.close)

        self.assertFalse(crawler._low_latency_mode)
        self.assertEqual(service._max_sessions, 10)

    def test_book_id_accepts_detail_catalog_and_chapter_urls(self):
        cases = {
            "https://www.69shuba.com/book/48273.htm": "48273",
            "https://www.69shuba.com/book/48273/": "48273",
            "https://www.69shuba.com/txt/48273/": "48273",
            "https://www.69shuba.com/txt/48273/32028706": "48273",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(Shuba69ScraplingCrawler._extract_book_id(url), expected)

    def test_metadata_uses_detail_page_fields(self):
        html = """
            <html><head><meta property="og:description" content="第一行&lt;br /&gt;第二行"></head>
            <body>
              <div class="bookimg2"><img src="/cover.jpg"></div>
              <div class="booknav2">
                <h1><a>阵问长生</a></h1>
                <p>作者：<a href="/modules/article/author.php?author=x">观虚</a></p>
                <p>分类：<a href="/novels/class/2.htm">修真武侠</a></p>
              </div>
            </body></html>
            """

        crawler = Shuba69ScraplingCrawler()
        crawler._parse_metadata(PageSoup.create(html), "48273")

        self.assertEqual(crawler.novel_title, "阵问长生")
        self.assertEqual(crawler.novel_author, "观虚")
        self.assertEqual(crawler.novel_cover, "https://www.69shuba.com/cover.jpg")
        self.assertEqual(crawler.novel_synopsis, "第一行\n第二行")
        self.assertEqual(crawler.novel_tags, ["修真武侠"])

    def test_legitimate_short_chapter_is_not_rejected(self):
        crawler = Shuba69ScraplingCrawler()
        soup = PageSoup.create('<div class="txtnav">' + "临时请假，明日恢复更新。" * 3 + "</div>")

        body = crawler._extract_chapter_body(soup)

        self.assertIn("临时请假", body)
