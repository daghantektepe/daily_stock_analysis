# -*- coding: utf-8 -*-
"""Public disclosure candidates stay candidates. They never become orders."""

from __future__ import annotations

from src.services.disclosure_candidates import (
    ORDER_ALLOWED,
    CandidateBook,
    classify_form4,
    classify_kap_disclosure,
    ingest_public_disclosure,
    measure_candidate,
    parse_surprise_pct,
    study_allows_source,
    usd_excess_return_pct,
)


def test_usd_excess_removes_the_same_fx_move_from_stock_and_index() -> None:
    # +15% stock, +5% index, +5% TRY per USD -> dollar excess is about +9.52, not +10.
    excess = usd_excess_return_pct(15.0, 5.0, 5.0)
    assert abs(excess - 9.5238095238) < 1e-6


def test_kap_insider_buy_is_candidate_and_sell_announcement_and_plan_are_rejected() -> None:
    buy = classify_kap_disclosure(
        symbol="THYAO.IS",
        title="İçeriden öğrenenlerin pay alımı",
        details="Yönetim kurulu üyesi 100.000 pay almıştır.",
        source_id="kap:thy:1",
    )
    assert buy["status"] == "candidate" and buy["kind"] == "insider_buy"
    assert buy["order_allowed"] is False

    sell = classify_kap_disclosure(
        symbol="THYAO.IS",
        title="İçeriden öğrenenlerin pay satışı",
        details="Paylarını satmıştır.",
        source_id="kap:thy:2",
    )
    assert sell["status"] == "rejected" and sell["kind"] == "insider_sell"

    announced = classify_kap_disclosure(
        symbol="ASELS.IS",
        title="Pay geri alım programı kararı",
        tags=["buyback"],
        source_id="kap:asels:3",
    )
    assert announced["kind"] == "buyback_announcement"

    executed = classify_kap_disclosure(
        symbol="ASELS.IS",
        title="Pay geri alım işlemleri",
        details="Bu işlemle alınan paylar 12.000 adettir. İşlem tarihi 2026-12-11.",
        tags=["buyback"],
        source_id="kap:asels:4",
    )
    assert executed["status"] == "candidate" and executed["kind"] == "buyback_execution"

    planned = classify_kap_disclosure(
        symbol="THYAO.IS",
        title="İçeriden öğrenen alımı",
        details="Önceden planlanmış otomatik plan kapsamında almıştır.",
        source_id="kap:thy:5",
    )
    assert planned["kind"] == "preplanned"


def test_numeric_earnings_surprise_is_kept_and_prose_is_not() -> None:
    assert parse_surprise_pct("Şirket beklentiyi %12 aştı") == 12.0
    row = classify_kap_disclosure(
        symbol="GARAN.IS",
        title="Bilanço: beklentiyi %8,5 aştı",
        tags=["earnings"],
        source_id="kap:garan:6",
    )
    assert row["status"] == "candidate" and row["surprise_pct"] == 8.5
    vague = classify_kap_disclosure(
        symbol="GARAN.IS",
        title="Bilanço açıklandı",
        tags=["earnings"],
        source_id="kap:garan:7",
    )
    assert vague["kind"] == "earnings_unquantified"


def test_european_single_name_is_rejected() -> None:
    row = classify_kap_disclosure(symbol="SAP.DE", title="İçeriden öğrenen pay alımı", source_id="kap:sap")
    assert row["status"] == "rejected" and row["kind"] == "eu_single_name"
    form4 = classify_form4(symbol="ASML.AS", is_cluster=True, has_c_level=True, total_value=1_000_000)
    assert form4["kind"] == "eu_single_name"


def test_form4_keeps_cluster_buys_and_drops_plans_and_routine() -> None:
    kept = classify_form4(symbol="AAPL", filing_date="2026-12-01", is_cluster=True, total_value=250_000)
    assert kept["status"] == "candidate" and kept["order_allowed"] is False
    planned = classify_form4(symbol="AAPL", has_10b51=True, has_c_level=True, total_value=250_000)
    assert planned["kind"] == "preplanned"
    routine = classify_form4(symbol="AAPL", cmp_class="routine", is_cluster=True, total_value=250_000)
    assert routine["kind"] == "routine"


def test_one_winning_window_is_still_not_an_order(tmp_path) -> None:
    passed = {"significant": True, "months": 12, "harder_benchmark_passed": True}
    measured = measure_candidate(
        stock_return_pct=15.0, index_return_pct=5.0, fx_return_pct=5.0, study=passed,
    )
    assert measured["status"] == "measured_beat"
    assert measured["source_tradable"] is True
    assert measured["order_allowed"] is False
    assert measured["basis"] == "usd"
    assert study_allows_source(None) is False
    assert study_allows_source({"significant": True, "months": 6, "harder_benchmark_passed": True}) is False
    assert study_allows_source({"significant": True, "months": 12, "harder_benchmark_passed": True}) is True

    book = CandidateBook(tmp_path / "candidates.jsonl")
    row = classify_kap_disclosure(
        symbol="THYAO.IS", title="İçeriden öğrenenlerin pay alımı", source_id="kap:thy:9",
    )
    assert book.add(row) is True
    assert book.add(row) is False
    stored = book.list_rows()
    assert stored[0]["order_allowed"] is False
    assert ORDER_ALLOWED is False

    ingest_public_disclosure(
        {"kind": "rumor", "stock_code": "THYAO.IS", "title": "İçeriden öğrenenlerin pay alımı"},
        book=book,
    )
    assert len(book.list_rows()) == 1


def test_api_lists_candidates_without_enabling_orders(tmp_path, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from api.app import create_app
    import src.services.disclosure_candidates as mod

    monkeypatch.setattr(mod, "DEFAULT_BOOK_PATH", tmp_path / "candidates.jsonl")
    mod.CandidateBook().add(classify_kap_disclosure(
        symbol="THYAO.IS", title="İçeriden öğrenenlerin pay alımı", source_id="kap:thy:api",
    ))
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    body = TestClient(create_app(static_dir=static_dir)).get("/api/v1/paper-trading/disclosure-candidates").json()
    assert body["order_allowed"] is False
    assert body["items"][0]["symbol"] == "THYAO.IS"
    assert body["items"][0]["order_allowed"] is False
    assert "order_allowed" in body["note"]
