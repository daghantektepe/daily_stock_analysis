# -*- coding: utf-8 -*-
"""Turkish installs must not show Chinese text in pushes, saved reviews or task progress."""

import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import main
from src.core.pipeline import StockAnalysisPipeline
from src.report_language import localize_task_message
from src.services.task_queue import AnalysisTaskQueue, TaskInfo, TaskStatus

CJK = re.compile(r"[\u3400-\u9fff\uff00-\uffef]")


@pytest.mark.parametrize(
    "language, push_title, dashboard_title",
    [
        ("tr", "# 📈 Piyasa Değerlendirmesi", "# 🚀 Karar Paneli"),
        ("en", "# 📈 Market Review", "# 🚀 Decision Dashboard"),
        ("zh", "# 📈 大盘复盘", "# 🚀 个股决策仪表盘"),
    ],
)
def test_push_titles_follow_report_language(language, push_title, dashboard_title):
    config = SimpleNamespace(report_language=language)
    assert main._market_review_push_title(config) == push_title
    assert main._stock_dashboard_push_title(config) == dashboard_title


def test_reused_review_file_gets_one_turkish_title():
    config = SimpleNamespace(report_language="tr")
    for body in ("## Genel görünüm\nYatay.", "# 🎯 Piyasa Değerlendirmesi\n\nYatay."):
        notifier = MagicMock()
        main._save_reused_market_review_report(
            notifier, body, config=config, trigger_source="test", region="us"
        )
        saved = notifier.save_report_to_file.call_args.args[0]
        assert saved.startswith("# 🎯 Piyasa Değerlendirmesi\n\n")
        assert saved.count("# 🎯") == 1
        assert not CJK.search(saved)


def test_unrecognized_market_does_not_trigger_china_review():
    """EU tickers have no market region; they used to load the A-share review."""
    pipeline = StockAnalysisPipeline.__new__(StockAnalysisPipeline)
    pipeline.daily_market_context_enabled = True
    pipeline.config = SimpleNamespace(daily_market_context_enabled=True, market_review_enabled=True)
    pipeline._daily_market_context_service = MagicMock()
    assert pipeline._load_daily_market_context(None) is None
    pipeline._daily_market_context_service.get_context.assert_not_called()


@pytest.mark.parametrize(
    "message",
    [
        "THYAO.IS：正在准备分析任务",
        "THYAO.IS：行情数据准备完成",
        "THYAO.IS：正在获取行情与筹码数据",
        "THY：正在聚合基本面与趋势数据",
        "THY：正在切换 Agent 分析链路",
        "THY：正在检索新闻与舆情",
        "THY：正在整理分析上下文",
        "THY：正在请求 LLM 生成报告",
        "THY：LLM 正在生成分析结果（已接收 1234 字符）",
        "THY：正在校验并整理分析结果",
        "THY：正在保存分析报告",
        "THYAO.IS：LLM 请求前等待 2.0 秒",
        "THY：LLM 已接收请求，等待响应",
        "THY：LLM 返回完成，正在解析 JSON",
        "THY：报告字段不完整，正在补全重试（1/2）",
        "正在读取全市场快照",
        "快照筛选完成，保留 12 条候选",
        "正在补充候选行情与基本面",
        "正在执行 LLM 候选重排",
        "正在执行最终评分与风险校验",
        "选股核心流程完成",
        "任务已加入队列",
        "正在分析中...",
        "分析完成",
        "分析失败: timeout",
        "任务执行中",
        "任务执行完成",
        "任务失败: timeout",
    ],
)
def test_task_messages_are_translated_not_just_stripped(message):
    out = localize_task_message(message, "tr")
    assert not CJK.search(out)
    # A real sentence must remain after the stock name, not an empty husk.
    assert len(re.findall(r"[a-zçğıöşü]{4,}", out.split(": ")[-1] if "timeout" not in out else out)) >= 1
    assert localize_task_message(message, "zh") == message


def test_queue_exposes_turkish_message_to_clients():
    task = TaskInfo(
        task_id="t1", stock_code="THYAO.IS", status=TaskStatus.PROCESSING, report_language="tr"
    )
    queue = AnalysisTaskQueue.__new__(AnalysisTaskQueue)
    import threading

    queue._data_lock = threading.RLock()
    queue._tasks = {"t1": task}
    queue._broadcast_event = MagicMock()
    updated = queue.update_task_progress("t1", 46, "THY：正在检索新闻与舆情")
    assert not CJK.search(updated.message)
    assert queue._broadcast_event.call_args.args[1]["message"] == updated.message
