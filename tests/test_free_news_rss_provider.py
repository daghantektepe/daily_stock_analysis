# -*- coding: utf-8 -*-
"""Offline unit tests for FreeNewsRssSearchProvider, Tavily HTTP fallback, and free-first priority."""

import sys
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

if "newspaper" not in sys.modules:
    mock_np = MagicMock()
    mock_np.Article = MagicMock()
    mock_np.Config = MagicMock()
    sys.modules["newspaper"] = mock_np

from src.config import Config
from src.search_service import (
    BraveSearchProvider,
    FreeNewsRssSearchProvider,
    SearchResponse,
    SearchResult,
    SearchService,
    SearXNGSearchProvider,
    TavilySearchProvider,
)


def _rfc_now() -> str:
    return format_datetime(datetime.now(timezone.utc).replace(microsecond=0))


def _rss_response(xml_body: str, status_code: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = xml_body.encode("utf-8")
    resp.text = xml_body
    return resp


class TestFreeNewsRssSearchProvider(unittest.TestCase):
    """Tests for zero-key Bing News RSS + Google News RSS provider."""

    def test_merges_bing_and_google_rss_with_url_unwrap_and_dedup(self) -> None:
        pub = _rfc_now()
        bing_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>NVDA beats Q3 revenue estimates</title>
    <link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3A%2F%2Fwww.reuters.com%2Ftech%2Fnvda-q3</link>
    <description>&lt;b&gt;NVIDIA&lt;/b&gt; reported record data-center sales.</description>
    <pubDate>{pub}</pubDate>
    <Source>Reuters</Source>
  </item>
</channel></rss>"""
        gnews_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>NVDA beats Q3 revenue estimates - Reuters</title>
    <link>https://news.google.com/rss/articles/dup1</link>
    <description>Duplicate headline</description>
    <pubDate>{pub}</pubDate>
    <source url="https://www.reuters.com">Reuters</source>
  </item>
  <item>
    <title>NVIDIA (NVDA) raises full-year guidance - Yahoo Finance</title>
    <link>https://news.google.com/rss/articles/unique2</link>
    <description>&lt;a href="https://news.google.com/rss/articles/unique2"&gt;NVIDIA (NVDA) raises full-year guidance&lt;/a&gt;</description>
    <pubDate>{pub}</pubDate>
    <source url="https://finance.yahoo.com">Yahoo Finance</source>
  </item>
</channel></rss>"""

        def _fake_get(url, **kwargs):
            if "bing.com" in url:
                return _rss_response(bing_xml)
            if "news.google.com" in url:
                return _rss_response(gnews_xml)
            return _rss_response("", status_code=404)  # Yahoo / TR feeds are out of scope here

        provider = FreeNewsRssSearchProvider(enabled=True)
        with patch("src.search_service.requests.get", side_effect=_fake_get):
            resp = provider.search("NVIDIA NVDA stock latest news", max_results=5, days=3)

        self.assertTrue(resp.success)
        self.assertEqual(resp.provider, "FreeNewsRSS")
        self.assertEqual(len(resp.results), 2)
        self.assertEqual(resp.results[0].url, "https://www.reuters.com/tech/nvda-q3")
        self.assertEqual(resp.results[0].source, "Reuters")
        self.assertEqual(resp.results[0].snippet, "NVIDIA reported record data-center sales.")
        self.assertEqual(resp.results[1].title, "NVIDIA (NVDA) raises full-year guidance")
        self.assertEqual(resp.results[1].source, "Yahoo Finance")

    def test_locale_routing_for_turkish_and_chinese_queries(self) -> None:
        self.assertEqual(
            FreeNewsRssSearchProvider._resolve_locale("THYAO.IS Türk Hava Yolları hisse"),
            ("tr", "TR", "TR:tr", "tr-TR"),
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._resolve_locale("贵州茅台 600519 股票"),
            ("zh-CN", "CN", "CN:zh-Hans", "zh-CN"),
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._resolve_locale("NVDA earnings"),
            ("en-US", "US", "US:en", "en-US"),
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._prepare_rss_query(
                "Türk Hava Yolları THYAO.IS stock latest news",
                "tr",
            ),
            "Türk Hava Yolları THYAO hisse haber",
        )
        self.assertEqual(
            FreeNewsRssSearchProvider._prepare_rss_query(
                "NVIDIA NVDA latest news events",
                "en-US",
            ),
            "NVIDIA NVDA latest news",
        )

    def test_fail_open_when_one_rss_source_fails(self) -> None:
        pub = _rfc_now()
        gnews_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>THYAO hedef fiyat yukari revize edildi - Ekonomim</title>
    <link>https://news.google.com/rss/articles/thyao1</link>
    <pubDate>{pub}</pubDate>
    <source>Ekonomim</source>
  </item>
</channel></rss>"""

        def _fake_get(url, **kwargs):
            if "bing.com" in url:
                raise RuntimeError("bing timeout")
            if "news.google.com" in url:
                return _rss_response(gnews_xml)
            return _rss_response("", status_code=404)  # Yahoo / TR feeds are out of scope here

        provider = FreeNewsRssSearchProvider(enabled=True)
        with patch("src.search_service.requests.get", side_effect=_fake_get), patch.object(
            FreeNewsRssSearchProvider, "_get_tr_finance_feed_items", return_value=[]
        ):
            resp = provider.search("THYAO.IS haber", max_results=3, days=3)

        self.assertTrue(resp.success)
        self.assertEqual(len(resp.results), 1)
        self.assertEqual(resp.results[0].source, "Ekonomim")


class TestTavilyHttpFallbackAndFreePriority(unittest.TestCase):
    """Tests for Tavily HTTP fallback and free-first provider ordering."""

    def test_tavily_uses_direct_https_api_when_sdk_missing(self) -> None:
        provider = TavilySearchProvider(["tvly-test-key"])
        fake_http = MagicMock()
        fake_http.status_code = 200
        fake_http.json.return_value = {
            "results": [
                {
                    "title": "NVDA analyst note",
                    "url": "https://www.cnbc.com/nvda-note",
                    "content": "Analyst raises target price.",
                    "published_date": datetime.now(timezone.utc).date().isoformat(),
                }
            ]
        }

        with patch.dict(sys.modules, {"tavily": None}), patch(
            "src.search_service.requests.post", return_value=fake_http
        ) as mock_post:
            resp = provider.search("NVDA target price", max_results=3, days=5, topic="news")

        self.assertTrue(resp.success)
        self.assertEqual(len(resp.results), 1)
        self.assertEqual(resp.results[0].source, "cnbc.com")
        payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(payload["api_key"], "tvly-test-key")
        self.assertEqual(payload["topic"], "news")

    def test_free_first_orders_free_rss_first_and_brave_last(self) -> None:
        service = SearchService(
            bocha_keys=["bocha-1"],
            tavily_keys=["tavily-1"],
            brave_keys=["brave-1"],
            searxng_base_urls=["https://searx.local"],
            free_rss_enabled=True,
            free_search_first=True,
        )
        names = [p.name for p in service._providers]
        self.assertEqual(names, ["FreeNewsRSS", "SearXNG", "Tavily", "Bocha", "Brave"])
        self.assertIsInstance(service._providers[0], FreeNewsRssSearchProvider)
        self.assertIsInstance(service._providers[1], SearXNGSearchProvider)
        self.assertIsInstance(service._providers[-1], BraveSearchProvider)

    def test_comprehensive_intel_does_not_burn_paid_providers_when_free_succeeds(self) -> None:
        fresh = datetime.now(timezone.utc).date().isoformat()
        service = SearchService(
            tavily_keys=["tavily-1"],
            brave_keys=["brave-1"],
            searxng_public_instances_enabled=False,
            free_rss_enabled=True,
            free_search_first=True,
        )
        free_mock = MagicMock(
            return_value=SearchResponse(
                query="NVDA",
                results=[
                    SearchResult(
                        title="NVIDIA NVDA quarterly revenue climbs",
                        snippet="NVIDIA reported strong data center demand.",
                        url="https://example.com/nvda",
                        source="Reuters",
                        published_date=fresh,
                    )
                ],
                provider="FreeNewsRSS",
                success=True,
            )
        )
        tavily_mock = MagicMock()
        brave_mock = MagicMock()
        service._providers = [
            SimpleNamespace(is_available=True, name="FreeNewsRSS", search=free_mock),
            SimpleNamespace(is_available=True, name="Tavily", search=tavily_mock),
            SimpleNamespace(is_available=True, name="Brave", search=brave_mock),
        ]

        with patch("src.search_service.time.sleep"):
            intel = service.search_comprehensive_intel("NVDA", "NVIDIA", max_searches=3)

        self.assertEqual(free_mock.call_count, 3)
        tavily_mock.assert_not_called()
        brave_mock.assert_not_called()
        self.assertEqual(len(intel["latest_news"].results), 1)

    def test_config_exposes_free_search_defaults_without_api_keys(self) -> None:
        cfg = Config()
        self.assertTrue(cfg.free_rss_enabled)
        self.assertTrue(cfg.free_search_first)
        self.assertTrue(cfg.has_search_capability_enabled())

    def test_bist_suffix_emits_bare_ticker_and_scores_direct_news(self) -> None:
        terms = SearchService._stock_code_identity_terms("THYAO.IS")
        self.assertIn("THYAO.IS", terms)
        self.assertIn("THYAO", terms)
        self.assertNotIn("NASDAQ:THYAO", terms)
        self.assertNotIn("NYSE:THYAO", terms)

        item = SearchResult(
            title="THYAO hedef fiyat yukseldi",
            snippet="Araci kurum THYAO icin yeni rapor yayinladi.",
            url="https://ekonomim.com/thyao-rapor",
            source="Ekonomim",
            published_date=_rfc_now(),
        )
        scored = SearchService._score_news_relevance(
            item,
            stock_code="THYAO.IS",
            stock_name="Turk Hava Yollari",
        )
        self.assertEqual(scored.relevance_category, "direct_company_news")


if __name__ == "__main__":
    unittest.main()
