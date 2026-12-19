# -*- coding: utf-8 -*-
"""Tests for Tavily credit budget caps and expanded zero-cost FreeNewsRssSearchProvider."""

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

if "newspaper" not in sys.modules:
    mock_np = MagicMock()
    mock_np.Article = MagicMock()
    mock_np.Config = MagicMock()
    sys.modules["newspaper"] = mock_np

from src.search_service import (
    FreeNewsRssSearchProvider,
    SearchService,
    TavilySearchProvider,
)


class _FakeTavilyClient:
    calls = []

    def __init__(self, api_key=None, **_kwargs):
        self.api_key = api_key

    def search(self, **kwargs):
        type(self).calls.append(kwargs)
        return {
            "results": [
                {
                    "title": "NVDA earnings momentum",
                    "url": "https://example.com/nvda-earnings",
                    "content": "Strong data center revenue.",
                    "published_date": datetime.now(timezone.utc).isoformat(),
                }
            ]
        }


def _fake_tavily_module() -> ModuleType:
    mod = ModuleType("tavily")
    mod.TavilyClient = _FakeTavilyClient
    return mod


def _sample_rss_xml(title: str, link: str, pub_date: str, description: str = "Summary") -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<rss version="2.0"><channel>'
        f'<item><title>{title}</title><link>{link}</link>'
        f'<pubDate>{pub_date}</pubDate><description>{description}</description></item>'
        f'</channel></rss>'
    ).encode("utf-8")


class TestTavilyCreditBudget(unittest.TestCase):
    def setUp(self) -> None:
        _FakeTavilyClient.calls = []

    def test_basic_depth_spends_1_credit_and_persists_daily_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            budget_path = str(Path(tmpdir) / "tavily_budget.json")
            provider = TavilySearchProvider(
                ["dummy_key"],
                search_depth="basic",
                daily_credit_limit=2,
                monthly_credit_limit=900,
                budget_file=budget_path,
            )
            with patch.dict(sys.modules, {"tavily": _fake_tavily_module()}):
                r1 = provider.search("NVDA news", max_results=3, days=3)
                r2 = provider.search("MSFT news", max_results=3, days=3)
                self.assertTrue(r1.success)
                self.assertTrue(r2.success)
                self.assertEqual(_FakeTavilyClient.calls[0]["search_depth"], "basic")
                self.assertFalse(provider.is_available)

                # Reloading a new provider instance must respect persisted budget
                reloaded = TavilySearchProvider(
                    ["dummy_key"],
                    search_depth="basic",
                    daily_credit_limit=2,
                    monthly_credit_limit=900,
                    budget_file=budget_path,
                )
                self.assertFalse(reloaded.is_available)
                st = reloaded.get_budget_status()
                self.assertEqual(st["day_credits"], 2)
                self.assertEqual(st["daily_remaining"], 0)
                self.assertEqual(st["month_credits"], 2)
                self.assertEqual(st["monthly_remaining"], 898)

    def test_advanced_depth_spends_2_credits_and_respects_monthly_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            budget_path = str(Path(tmpdir) / "tavily_budget.json")
            provider = TavilySearchProvider(
                ["dummy_key"],
                search_depth="advanced",
                daily_credit_limit=10,
                monthly_credit_limit=3,
                budget_file=budget_path,
            )
            with patch.dict(sys.modules, {"tavily": _fake_tavily_module()}):
                r1 = provider.search("NVDA news", max_results=3, days=3)
                self.assertTrue(r1.success)
                # 2 credits spent, only 1 left -> cannot afford another 2-credit advanced call
                self.assertFalse(provider.is_available)
                st = provider.get_budget_status()
                self.assertEqual(st["credit_cost"], 2)
                self.assertEqual(st["month_credits"], 2)
                self.assertEqual(st["monthly_remaining"], 1)


class TestFreeNewsRssExpandedSources(unittest.TestCase):
    def setUp(self) -> None:
        _FakeTavilyClient.calls = []
        FreeNewsRssSearchProvider._tr_feed_cache_items = []
        FreeNewsRssSearchProvider._tr_feed_cache_ts = 0.0

    def test_ticker_extraction_us_and_bist(self) -> None:
        self.assertEqual(
            FreeNewsRssSearchProvider._extract_ticker_candidates("NVIDIA NVDA latest news events", "en-US"),
            ["NVDA"],
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._extract_ticker_candidates("Türk Hava Yolları THYAO.IS haber", "tr"),
            ["THYAO.IS"],
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._extract_ticker_candidates("THYAO hisse bilanço", "tr"),
            ["THYAO.IS"],
        )

    def test_compact_fallback_query_simplifies_verbose_analytical_prompt(self) -> None:
        compact = FreeNewsRssSearchProvider._build_compact_fallback_query(
            "NVIDIA Corporation analyst rating target price report",
            "en-US",
        )
        self.assertEqual(compact, "NVIDIA Corporation stock")
        self.assertIsNone(
            FreeNewsRssSearchProvider._build_compact_fallback_query("NVDA stock news", "en-US")
        )

    def test_search_uses_yahoo_rss_and_tr_rss_without_tavily_spend(self) -> None:
        today_rfc = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        yahoo_xml = _sample_rss_xml(
            "THYAO passenger traffic rises sharply",
            "https://finance.yahoo.com/news/thyao-traffic.html",
            today_rfc,
            "Turkish Airlines THYAO.IS monthly traffic update",
        )
        tr_xml = _sample_rss_xml(
            "THYAO yeni uçak siparişi ve büyüme hedefi açıkladı",
            "https://www.bloomberght.com/thyao-siparis-12345",
            today_rfc,
            "THYAO hisse haberleri",
        )
        empty_xml = b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>'

        def fake_get(url, params=None, headers=None, timeout=8):
            resp = MagicMock()
            resp.status_code = 200
            if "feeds.finance.yahoo.com" in url:
                resp.content = yahoo_xml
            elif "bloomberght.com" in url:
                resp.content = tr_xml
            else:
                resp.content = empty_xml
            return resp

        with tempfile.TemporaryDirectory() as tmpdir:
            budget_path = str(Path(tmpdir) / "tavily_budget.json")
            service = SearchService(
                tavily_keys=["dummy_key"],
                searxng_public_instances_enabled=False,
                free_rss_enabled=True,
                free_search_first=True,
                tavily_search_depth="basic",
                tavily_daily_credit_limit=30,
                tavily_monthly_credit_limit=900,
                tavily_budget_file=budget_path,
            )
            with patch("src.search_service.requests.get", side_effect=fake_get), patch.dict(
                sys.modules, {"tavily": _fake_tavily_module()}
            ):
                resp = service.search_stock_news("THYAO.IS", "Türk Hava Yolları", max_results=5)

            self.assertTrue(resp.success)
            self.assertEqual(resp.provider, "FreeNewsRSS")
            self.assertGreaterEqual(len(resp.results), 1)
            self.assertEqual(_FakeTavilyClient.calls, [])
            tavily_providers = [p for p in service._providers if isinstance(p, TavilySearchProvider)]
            self.assertEqual(len(tavily_providers), 1)
            self.assertEqual(tavily_providers[0].get_budget_status()["day_credits"], 0)


if __name__ == "__main__":
    unittest.main()
