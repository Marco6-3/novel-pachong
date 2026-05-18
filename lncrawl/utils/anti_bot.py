# -*- coding: utf-8 -*-
"""Reusable anti-bot configuration presets for source crawlers.

Usage in a crawler's initialize():
    from lncrawl.utils.anti_bot import AntiBotConfig
    AntiBotConfig.apply(self, level="balanced", proxies=["http://ip:port"])
"""
import logging
import os
from typing import List, Optional

logger = logging.getLogger(__name__)


class AntiBotConfig:
    """Preset anti-bot configurations tuned for different severity levels."""

    PRESETS = {
        "conservative": {
            # For heavily protected sites (Cloudflare, behavioral detection)
            "workers": 1,
            "ratelimit": 0.8,
            "min_request_interval": 2.0,
            "stealth_min": 1.0,
            "stealth_max": 3.0,
            "max_concurrent_requests": 1,
            "session_refresh_interval": 600,
            "auto_refresh_on_403": True,
            "max_403_retries": 3,
            "rotate_tls_ciphers": True,
            "enable_stealth": True,
            "randomize_headers": True,
            "browser_quirks": True,
        },
        "balanced": {
            # For moderately protected sites (rate limits, simple IP blocks)
            "workers": 3,
            "ratelimit": None,
            "min_request_interval": 1.0,
            "stealth_min": 0.3,
            "stealth_max": 1.0,
            "max_concurrent_requests": 1,
            "session_refresh_interval": 900,
            "auto_refresh_on_403": True,
            "max_403_retries": 2,
            "rotate_tls_ciphers": True,
            "enable_stealth": True,
            "randomize_headers": True,
            "browser_quirks": True,
        },
        "aggressive": {
            # For lenient sites (older sites, no aggressive WAF)
            "workers": 5,
            "ratelimit": None,
            "min_request_interval": 0.3,
            "stealth_min": 0.0,
            "stealth_max": 0.1,
            "max_concurrent_requests": 1,
            "session_refresh_interval": 1800,
            "auto_refresh_on_403": False,
            "max_403_retries": 1,
            "rotate_tls_ciphers": True,
            "enable_stealth": True,
            "randomize_headers": True,
            "browser_quirks": False,
        },
        "stealth_off": {
            # Fastest for completely open sites (use with caution)
            "workers": 5,
            "ratelimit": None,
            "min_request_interval": 0.2,
            "stealth_min": 0.0,
            "stealth_max": 0.0,
            "max_concurrent_requests": 1,
            "session_refresh_interval": 3600,
            "auto_refresh_on_403": False,
            "max_403_retries": 1,
            "rotate_tls_ciphers": False,
            "enable_stealth": False,
            "randomize_headers": False,
            "browser_quirks": False,
        },
    }

    @classmethod
    def apply(
        cls,
        crawler,
        level: str = "balanced",
        proxies: Optional[List[str]] = None,
    ) -> None:
        """Apply anti-bot preset to a crawler instance.

        :param crawler: The crawler instance (self in initialize())
        :param level: Preset name — 'conservative', 'balanced', 'aggressive', 'stealth_off'
        :param proxies: Optional list of proxy URLs to rotate
        """
        if level not in cls.PRESETS:
            raise ValueError(f"Unknown anti-bot level: {level}. Choose from {list(cls.PRESETS)}")

        cfg = cls.PRESETS[level].copy()
        logger.info("Applying anti-bot preset: %s", level)

        # 1. Configure TaskManager concurrency
        if cfg["ratelimit"]:
            crawler.init_executor(ratelimit=cfg["ratelimit"])
        else:
            crawler.init_executor(workers=cfg["workers"])

        # 2. Configure scraper throttling
        scraper = crawler.scraper
        scraper.min_request_interval = cfg["min_request_interval"]
        scraper.max_concurrent_requests = cfg["max_concurrent_requests"]
        scraper.session_refresh_interval = cfg["session_refresh_interval"]
        scraper.auto_refresh_on_403 = cfg["auto_refresh_on_403"]
        scraper.max_403_retries = cfg["max_403_retries"]
        scraper.rotate_tls_ciphers = cfg["rotate_tls_ciphers"]

        # 3. Configure stealth mode
        if cfg["enable_stealth"]:
            scraper.enable_stealth = True
            scraper.stealth_mode.set_delay_range(cfg["stealth_min"], cfg["stealth_max"])
            scraper.stealth_mode.enable_randomize_headers(cfg["randomize_headers"])
            scraper.stealth_mode.enable_browser_quirks(cfg["browser_quirks"])
        else:
            scraper.enable_stealth = False

        # 4. Configure proxy rotation
        if proxies:
            scraper.proxy_manager.proxies = proxies
            scraper.proxy_manager.rotation_strategy = "smart"
            logger.info("Loaded %d proxies with smart rotation", len(proxies))
        elif os.getenv("LNFREE_PROXIES"):
            # Attempt to load free proxies if env flag is set
            try:
                from .proxy import start_proxy_fetcher
                start_proxy_fetcher()
                logger.info("Started free proxy fetcher (quality may vary)")
            except Exception:
                logger.warning("Failed to start free proxy fetcher", exc_info=True)

        logger.info(
            "Anti-bot config applied: workers=%s, interval=%.1fs, stealth=(%.1f, %.1f), "
            "proxies=%s",
            cfg["ratelimit"] or cfg["workers"],
            cfg["min_request_interval"],
            cfg["stealth_min"],
            cfg["stealth_max"],
            len(proxies) if proxies else 0,
        )

    @classmethod
    def load_proxies_from_file(cls, path: str) -> List[str]:
        """Load proxy list from a text file (one per line)."""
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip() and not line.startswith("#")]
