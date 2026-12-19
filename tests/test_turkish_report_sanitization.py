# -*- coding: utf-8 -*-
"""Tests for Turkish currency formatting and CJK scrubbing in reports."""

from __future__ import annotations

import re
import unittest

from src.notification import NotificationService
from src.report_language import sanitize_turkish_payload, sanitize_turkish_report_text

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


class TestTurkishReportSanitization(unittest.TestCase):
    def test_format_amount_cn_localized_for_turkish_and_english(self) -> None:
        self.assertEqual(NotificationService._format_amount_cn(388_232_000_000, "USD", "tr"), "388.23 mr USD")
        self.assertEqual(NotificationService._format_amount_cn(-295_300_000, "TRY", "tr"), "-295.30 mn TL")
        self.assertEqual(NotificationService._format_per_share(0.5876, "TRY", "tr"), "0.5876 TL")
        self.assertEqual(NotificationService._format_amount_cn(15_410_000_000, "USD", "en"), "15.41 B USD")
        # Default Chinese remains unchanged
        self.assertEqual(NotificationService._format_amount_cn(388_232_000_000, "USD"), "3882.32 亿美元")

    def test_sanitize_turkish_report_text_strips_all_cjk_leaks(self) -> None:
        dirty_sample = (
            "⏰ Zaman Hassasiyeti: 立即行动\n"
            "| 🆕 Pozisyon yok | 空仓者建议：Bekleyin。|\n"
            "| 💼 Pozisyon var | 持仓者建议：Azaltın；stop 55,92 TL |\n"
            "💰 Önerilen Pozisyon: 建议仓位：0–2 成（kademeli）\n"
            "- ❌ 检查项1：多头排列 — MA5<MA10<MA20\n"
            "- ✅ 检查项2：乖离率合理 — -1.23% 安全\n"
            "- ⚠️ 检查项3：量能配合 — 量比 N/A (平量)\n"
            "- ❌ 检查项4：无重大利空\n"
            "- ⚠️ 检查项5：筹码健康\n"
            "- ✅ 检查项6：PE估值合理\n"
            "| 盘前计划 | Seans içi | 2026-12-17 |\n"
            "| 2026-09-30 | 3882.32 亿美元 | -2.95 亿土耳其里拉 | 0.5876 土耳其里拉 |\n"
            "📢 Son Haberler: 【最新消息】Güncelleme\n"
        )
        cleaned = sanitize_turkish_report_text(dirty_sample)
        self.assertIsNone(_CJK_RE.search(cleaned), f"Residual CJK found in: {cleaned!r}")
        self.assertIn("Acil Aksiyon", cleaned)
        self.assertIn("Pozisyonsuzlar için:", cleaned)
        self.assertIn("Pozisyonu olanlar için:", cleaned)
        self.assertIn("0–2 kademe", cleaned)
        self.assertIn("Kontrol 1:", cleaned)
        self.assertIn("boğa dizilimi", cleaned)
        self.assertIn("388.23 mr USD", cleaned)
        self.assertIn("-295.00 mn TL", cleaned)
        self.assertIn("0.5876 TL", cleaned)
        self.assertIn("Açılış öncesi plan", cleaned)
        self.assertNotIn("；", cleaned)
        self.assertNotIn("【", cleaned)

    def test_sanitize_turkish_payload_recurses_nested_structures(self) -> None:
        payload = {
            "sentiment_score": 45,
            "dashboard": {
                "core_conclusion": {"time_sensitivity": "立即行动"},
                "battle_plan": {"action_checklist": ["检查项1：多头排列"]},
            },
        }
        cleaned = sanitize_turkish_payload(payload)
        self.assertEqual(cleaned["sentiment_score"], 45)
        self.assertEqual(cleaned["dashboard"]["core_conclusion"]["time_sensitivity"], "Acil Aksiyon")
        self.assertIn("boğa dizilimi", cleaned["dashboard"]["battle_plan"]["action_checklist"][0])


if __name__ == "__main__":
    unittest.main()
