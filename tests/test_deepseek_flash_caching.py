# -*- coding: utf-8 -*-
"""Tests for DeepSeek Flash defaults, Context Caching prefix stability, thinking toggle, and Vision order."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from src.agent.executor import AGENT_SYSTEM_PROMPT, LEGACY_DEFAULT_AGENT_SYSTEM_PROMPT
from src.agent.llm_adapter import get_thinking_extra_body
from src.analyzer import GeminiAnalyzer
from src.config import Config
from src.services.midas_portfolio_service import parse_midas_screenshot_bytes


class TestDeepSeekFlashAndCaching(unittest.TestCase):
    def test_system_prompt_is_byte_identical_across_stocks_and_markets(self) -> None:
        with patch.object(GeminiAnalyzer, "_init_litellm", return_value=None):
            analyzer = GeminiAnalyzer(skill_instructions="### Skill 1\n- Trend filter", default_skill_policy="")

        p_bist = analyzer._get_analysis_system_prompt("tr", stock_code="THYAO.IS")
        p_us = analyzer._get_analysis_system_prompt("tr", stock_code="NVDA")
        p_cn = analyzer._get_analysis_system_prompt("tr", stock_code="600519")

        self.assertEqual(p_bist, p_us)
        self.assertEqual(p_us, p_cn)
        # Ensure well above DeepSeek's 64-token cache minimum and free of stock symbols
        self.assertGreater(len(p_bist), 600)
        self.assertNotIn("THYAO", p_bist)
        self.assertNotIn("NVDA", p_bist)
        self.assertNotIn("600519", p_bist)

    def test_prompts_do_not_request_text_fields_no_report_shows(self) -> None:
        """Output tokens are most of the bill; every requested text field must be shown somewhere."""
        unused = (
            "trend_analysis", "short_term_outlook", "medium_term_outlook", "ma_analysis",
            "volume_analysis", "pattern_analysis", "sector_position", "company_highlights",
            "market_sentiment", "hot_topics", "data_sources",
        )
        shown = (
            "analysis_summary", "key_points", "risk_warning", "buy_reason",
            "technical_analysis", "fundamental_analysis", "news_summary",
        )
        for prompt in (
            GeminiAnalyzer.LEGACY_DEFAULT_SYSTEM_PROMPT,
            GeminiAnalyzer.SYSTEM_PROMPT,
            LEGACY_DEFAULT_AGENT_SYSTEM_PROMPT,
            AGENT_SYSTEM_PROMPT,
        ):
            self.assertEqual([name for name in unused if f'"{name}": "' in prompt], [])
            self.assertEqual([name for name in shown if f'"{name}": "' not in prompt], [])
            # The dashboard's own volume block is shown in reports and stays.
            self.assertIn('"volume_analysis": {', prompt)

    def test_user_prompt_places_shared_context_before_stock_specifics(self) -> None:
        with patch.object(GeminiAnalyzer, "_init_litellm", return_value=None):
            analyzer = GeminiAnalyzer(skill_instructions="### Skill 1\n- Trend filter", default_skill_policy="")

        ctx = {
            "code": "THYAO.IS",
            "stock_name": "Türk Hava Yolları",
            "date": "2026-12-16",
            "today": {"close": 310.0, "open": 305.0, "high": 312.0, "low": 304.0, "pct_chg": 1.6, "volume": 1000000, "amount": 310000000, "ma5": 306.0, "ma10": 302.0, "ma20": 298.0},
        }
        user_prompt = analyzer._format_prompt(ctx, "THYAO.IS", report_language="tr")
        idx_shared = user_prompt.find("## 🌐 当日共同市场上下文与交易规则")
        idx_stock = user_prompt.find("## 📊 股票基础信息")
        idx_code = user_prompt.find("**THYAO.IS**")
        self.assertGreaterEqual(idx_shared, 0)
        self.assertGreater(idx_stock, idx_shared)
        self.assertGreater(idx_code, idx_stock)

    def test_deepseek_thinking_extra_body_toggle(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEEPSEEK_THINKING_ENABLED", None)
            self.assertEqual(get_thinking_extra_body("deepseek-flash"), {"thinking": {"type": "disabled"}})
            self.assertEqual(get_thinking_extra_body("deepseek-chat"), {"thinking": {"type": "disabled"}})
        with patch.dict(os.environ, {"DEEPSEEK_THINKING_ENABLED": "true"}):
            self.assertEqual(get_thinking_extra_body("deepseek-flash"), {"thinking": {"type": "enabled"}})

    def test_config_prefers_deepseek_flash_when_deepseek_key_configured(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            empty_env = os.path.join(td, ".env")
            open(empty_env, "w", encoding="utf-8").close()
            env = {
                "ENV_FILE": empty_env,
                "DEEPSEEK_API_KEY": "sk-test-deepseek-key-123456",
                "LITELLM_MODEL": "",
                "GEMINI_API_KEY": "",
                "OPENAI_API_KEY": "",
                "ANTHROPIC_API_KEY": "",
            }
            with patch.dict(os.environ, env, clear=True):
                Config.reset_instance()
                cfg = Config._load_from_env()
                self.assertEqual(cfg.litellm_model, "deepseek/deepseek-flash")
                self.assertFalse(cfg.deepseek_thinking_enabled)
        Config.reset_instance()

    def test_midas_vision_prefers_deepseek_flash_with_thinking_disabled(self) -> None:
        fake_resp = MagicMock()
        fake_resp.choices = [
            MagicMock(message=MagicMock(content='[{"symbol":"THYAO","market":"BIST","currency":"TRY","quantity":10,"avg_cost":300}]'))
        ]
        fake_resp.usage = MagicMock(prompt_tokens=100, prompt_cache_hit_tokens=64, prompt_cache_miss_tokens=36, completion_tokens=20)
        fake_cfg = MagicMock(deepseek_api_keys=["sk-ds-test"], gemini_api_keys=[], gemini_api_key=None, vision_model="")
        with patch.dict(os.environ, {"DEEPSEEK_THINKING_ENABLED": "false"}, clear=False), \
             patch("src.services.midas_portfolio_service.get_config", return_value=fake_cfg), \
             patch("litellm.completion", return_value=fake_resp) as mock_comp:
            rows = parse_midas_screenshot_bytes(b"pngbytes", mime_type="image/png")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].symbol, "THYAO.IS")
        kwargs = mock_comp.call_args.kwargs
        self.assertEqual(kwargs["model"], "deepseek/deepseek-flash")
        self.assertEqual(kwargs["extra_body"], {"thinking": {"type": "disabled"}})
        self.assertEqual(kwargs["max_tokens"], 1500)


if __name__ == "__main__":
    unittest.main()
