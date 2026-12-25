# -*- coding: utf-8 -*-
"""Private GitHub Gist bridge for Midas Atlas portfolio sync & hourly live updates.

Flow:
1. External read-only browser agent (e.g. Grok Bot with Human-in-the-Loop 2FA) reads
   the user's Midas Atlas portfolio table and PATCHes a private GitHub Gist JSON.
2. This module polls that private Gist on Azure (outbound HTTPS with ETag caching,
   zero open inbound ports), reconciles SQLite Midas accounts safely, fetches live
   BIST/US/Crypto prices, and formats a compact Turkish hourly Telegram update.
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from src.services.crypto_signal_service import UNPROVEN_SIGNAL_NOTE
from src.services.midas_portfolio_service import (
    HeldPosition,
    MidasPortfolioService,
    ParsedPositionSnapshot,
    PositionDecision,
    _parse_tr_or_us_number,
    crypto_position_decision,
    normalize_midas_symbol,
    resolve_position_decision,
)
from src.services.telegram_report_service import AnalysisRow

logger = logging.getLogger(__name__)

DEFAULT_GIST_FILENAME = "midas_portfolio.json"
DEFAULT_WATCH_STATE_PATH = Path("data") / "midas_watch_state.json"
GITHUB_GIST_API_URL = "https://api.github.com/gists/{gist_id}"
STALE_SYNC_HOURS = 24.0


@dataclass
class ParsedGistPortfolio:
    """Validated snapshot decoded from the Midas private Gist JSON."""

    positions: List[ParsedPositionSnapshot] = field(default_factory=list)
    updated_at: Optional[str] = None
    source: str = "midas_atlas_grok"
    replace_missing: bool = True
    allow_empty_wipe: bool = False
    scope: str = "present_markets"  # "present_markets" | "all"
    cash: Dict[str, float] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


def _load_watch_state(path: Path = DEFAULT_WATCH_STATE_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_watch_state(state: Dict[str, Any], path: Path = DEFAULT_WATCH_STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".midas_watch_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _parse_json_number(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
        return num if math.isfinite(num) else None
    return _parse_tr_or_us_number(str(val))


def parse_midas_gist_payload(raw_text: str) -> ParsedGistPortfolio:
    """Parse and defensively validate Midas portfolio JSON read from GitHub Gist."""
    data = json.loads(raw_text)
    if not isinstance(data, dict):
        raise ValueError("Gist JSON en üst düzeyde bir nesne (object) olmalıdır.")

    raw_positions = data.get("positions")
    if not isinstance(raw_positions, list):
        raise ValueError("Gist JSON içinde 'positions' listesi bulunamadı.")

    raw_scope = str(data.get("scope") or "present_markets").strip().lower()
    scope = raw_scope if raw_scope in ("present_markets", "all") else "present_markets"
    parsed = ParsedGistPortfolio(
        updated_at=str(data.get("updated_at")).strip() if data.get("updated_at") else None,
        source=str(data.get("source") or "midas_atlas_grok").strip() or "midas_atlas_grok",
        replace_missing=bool(data.get("replace_missing", True)),
        allow_empty_wipe=bool(data.get("allow_empty_wipe", False)),
        scope=scope,
    )

    raw_cash = data.get("cash")
    if isinstance(raw_cash, dict):
        for curr, val in raw_cash.items():
            c_key = str(curr or "").strip().upper()
            num = _parse_json_number(val)
            if c_key and num is not None and num >= 0:
                parsed.cash[c_key] = float(num)

    for idx, row in enumerate(raw_positions):
        if not isinstance(row, dict):
            parsed.warnings.append(f"Satır {idx + 1}: nesne değil, atlandı.")
            continue
        raw_sym = str(row.get("symbol") or row.get("ticker") or row.get("code") or "").strip()
        if not raw_sym:
            parsed.warnings.append(f"Satır {idx + 1}: sembol boş, atlandı.")
            continue

        qty = _parse_json_number(row.get("quantity") if row.get("quantity") is not None else row.get("adet"))
        if qty is None or qty < 0:
            parsed.warnings.append(f"{raw_sym}: geçersiz adet, atlandı.")
            continue

        raw_avg = (
            row.get("avg_cost")
            if row.get("avg_cost") is not None
            else (row.get("cost") if row.get("cost") is not None else row.get("maliyet"))
        )
        avg = _parse_json_number(raw_avg)
        if qty > 0 and (avg is None or avg <= 0):
            parsed.warnings.append(f"{raw_sym}: geçersiz ortalama maliyet, atlandı.")
            continue

        hint = str(row.get("market") or "").strip() or None
        sym, market, currency = normalize_midas_symbol(raw_sym, market_hint=hint)
        parsed.positions.append(
            ParsedPositionSnapshot(
                symbol=sym,
                market=market,
                currency=currency,
                quantity=float(qty),
                avg_cost=float(avg or 0.0),
            )
        )

    return parsed


def _gist_headers(token: str, etag: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "daily-stock-analysis-midas-bridge/1.0",
    }
    if etag:
        headers["If-None-Match"] = etag
    return headers


def fetch_midas_gist_snapshot(
    *,
    gist_id: str,
    token: str,
    filename: str = DEFAULT_GIST_FILENAME,
    etag: Optional[str] = None,
    session: Optional[requests.Session] = None,
    timeout: int = 15,
) -> Tuple[str, Optional[str], Optional[str], Optional[str]]:
    """Fetch private GitHub Gist JSON content via ETag-aware REST API.

    Returns ``(status, content, new_etag, gist_updated_at)`` where ``status`` is
    ``"ok"`` or ``"not_modified"``. Never logs credentials.
    """
    sess = session or requests.Session()
    url = GITHUB_GIST_API_URL.format(gist_id=gist_id.strip())
    resp = sess.get(url, headers=_gist_headers(token, etag=etag), timeout=timeout)
    if resp.status_code == 304:
        return "not_modified", None, etag, None
    if resp.status_code != 200:
        raise RuntimeError(f"GitHub Gist HTTP {resp.status_code}")

    payload = resp.json()
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, dict) or not files:
        raise RuntimeError("Gist içinde dosya bulunamadı.")

    file_obj = files.get(filename)
    if file_obj is None:
        json_candidates = [v for k, v in files.items() if str(k).lower().endswith(".json") and isinstance(v, dict)]
        if len(json_candidates) == 1:
            file_obj = json_candidates[0]
        elif len(files) == 1:
            file_obj = next(iter(files.values()))
        else:
            raise RuntimeError(f"Gist içinde '{filename}' dosyası bulunamadı.")

    content = file_obj.get("content")
    if file_obj.get("truncated") and file_obj.get("raw_url"):
        raw_resp = sess.get(str(file_obj["raw_url"]), headers=_gist_headers(token), timeout=timeout)
        raw_resp.raise_for_status()
        content = raw_resp.text

    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Gist dosya içeriği boş.")

    new_etag = resp.headers.get("ETag") or etag
    gist_updated_at = str(payload.get("updated_at") or "").strip() or None
    return "ok", content, new_etag, gist_updated_at


GistFetcher = Callable[..., Tuple[str, Optional[str], Optional[str], Optional[str]]]


def sync_midas_from_gist(
    *,
    db_path: str = "./data/stock_analysis.db",
    gist_id: Optional[str] = None,
    token: Optional[str] = None,
    filename: Optional[str] = None,
    state_path: Path = DEFAULT_WATCH_STATE_PATH,
    force: bool = False,
    fetcher: Optional[GistFetcher] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Pull private Gist JSON and reconcile SQLite Midas accounts safely."""
    resolved_id = (gist_id if gist_id is not None else os.getenv("MIDAS_GIST_ID", "")).strip()
    resolved_token = (token if token is not None else os.getenv("MIDAS_GIST_TOKEN", "")).strip()
    resolved_file = (
        filename if filename is not None else os.getenv("MIDAS_GIST_FILENAME", DEFAULT_GIST_FILENAME)
    ).strip() or DEFAULT_GIST_FILENAME

    state = _load_watch_state(state_path)
    if not resolved_id or not resolved_token:
        return {"status": "unconfigured", "updated": 0, "removed": 0, "state": state}

    now_iso = (now or datetime.now()).isoformat(timespec="seconds")
    fetch_fn = fetcher or fetch_midas_gist_snapshot
    fetch_status, raw_content, new_etag, gist_updated_at = fetch_fn(
        gist_id=resolved_id,
        token=resolved_token,
        filename=resolved_file,
        etag=None if force else state.get("last_etag"),
    )

    if fetch_status == "not_modified":
        state["last_checked_at"] = now_iso
        _save_watch_state(state, state_path)
        return {"status": "not_modified", "updated": 0, "removed": 0, "state": state}

    if not raw_content:
        return {"status": "empty_response", "updated": 0, "removed": 0, "state": state}

    parsed = parse_midas_gist_payload(raw_content)
    if not parsed.positions and not parsed.allow_empty_wipe:
        state["last_checked_at"] = now_iso
        _save_watch_state(state, state_path)
        return {
            "status": "skipped_empty_payload",
            "updated": 0,
            "removed": 0,
            "warnings": parsed.warnings + ["Boş pozisyon listesi güvenliğinden dolayı mevcut portföy korunmuştur."],
            "state": state,
        }

    svc = MidasPortfolioService(db_path=db_path)
    existing_before = svc.get_held_positions()

    updated = 0
    synced_symbols: set[str] = set()
    synced_markets: set[str] = set()
    for snap in parsed.positions:
        svc.sync_position(
            raw_symbol=snap.symbol,
            quantity=snap.quantity,
            avg_cost=snap.avg_cost,
            market_hint=snap.market,
        )
        updated += 1
        synced_markets.add(snap.market)
        if snap.quantity > 0:
            synced_symbols.add(snap.symbol.upper())

    removed = 0
    if parsed.replace_missing and parsed.positions:
        target_markets = synced_markets if parsed.scope == "present_markets" else {"BIST", "ABD", "EU", "CRYPTO"}
        for existing in existing_before:
            if existing.market in target_markets and existing.symbol.upper() not in synced_symbols:
                svc.sync_position(
                    raw_symbol=existing.symbol,
                    quantity=0.0,
                    avg_cost=0.0,
                    market_hint=existing.market,
                )
                removed += 1

    state.update({
        "last_checked_at": now_iso,
        "last_sync_at": now_iso,
        "last_gist_updated_at": parsed.updated_at or gist_updated_at,
        "last_etag": new_etag,
        "last_source": parsed.source,
        "last_cash": parsed.cash,
        "last_position_count": len(synced_symbols),
    })
    _save_watch_state(state, state_path)

    return {
        "status": "synced",
        "updated": updated,
        "removed": removed,
        "cash": parsed.cash,
        "source": parsed.source,
        "gist_updated_at": parsed.updated_at or gist_updated_at,
        "warnings": parsed.warnings,
        "state": state,
    }


def fetch_live_position_prices(
    positions: Sequence[HeldPosition],
    *,
    timeout: int = 8,
) -> Dict[str, Dict[str, Optional[float]]]:
    """Fetch latest prices & intraday % change for held equity and crypto positions (fail-open)."""
    out: Dict[str, Dict[str, Optional[float]]] = {}
    eq_syms = list(dict.fromkeys(p.symbol for p in positions if p.market != "CRYPTO" and p.symbol))
    crypto_syms = list(dict.fromkeys(p.symbol for p in positions if p.market == "CRYPTO" and p.symbol))

    if eq_syms:
        try:
            import yfinance as yf

            frame = yf.download(
                tickers=eq_syms,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
            if frame is not None and not getattr(frame, "empty", True):
                is_multi = hasattr(frame, "columns") and getattr(frame.columns, "nlevels", 1) > 1
                for sym in eq_syms:
                    try:
                        sub = frame[sym] if is_multi else frame
                        closes = sub["Close"].dropna().tolist()
                        if not closes:
                            continue
                        last_px = float(closes[-1])
                        prev_px = float(closes[-2]) if len(closes) >= 2 else None
                        chg = ((last_px / prev_px - 1.0) * 100.0) if prev_px and prev_px > 0 else None
                        out[sym.upper()] = {"price": last_px, "day_change_pct": chg}
                    except Exception:
                        continue
        except Exception as exc:
            logger.debug("[MidasWatch] yfinance canlı fiyat alınamadı: %s", exc)

    if crypto_syms:
        sess = requests.Session()
        for sym in crypto_syms:
            base = sym.upper().replace("-USD", "").replace("-EUR", "")
            try:
                resp = sess.get(
                    "https://api.binance.com/api/v3/ticker/24hr",
                    params={"symbol": f"{base}USDT"},
                    timeout=min(timeout, 6),
                )
                if resp.status_code == 200:
                    j = resp.json()
                    px = float(j["lastPrice"])
                    chg = float(j.get("priceChangePercent", 0.0))
                    out[sym.upper()] = {"price": px, "day_change_pct": chg}
            except Exception:
                continue

    return out


def apply_live_prices_to_positions(
    positions: Sequence[HeldPosition],
    live_prices: Dict[str, Dict[str, Optional[float]]],
) -> Dict[str, Optional[float]]:
    """Overlay live prices onto HeldPositions and recompute market values, PnL, and account weights."""
    day_changes: Dict[str, Optional[float]] = {}
    acc_totals: Dict[int, float] = {}

    for p in positions:
        quote = live_prices.get(p.symbol.upper()) or {}
        live_px = quote.get("price")
        if live_px is not None and live_px > 0:
            p.current_price = float(live_px)
        px = p.current_price if (p.current_price is not None and p.current_price > 0) else p.avg_cost
        p.market_value = round(p.quantity * px, 2)
        p.unrealized_pnl = round(p.quantity * (px - p.avg_cost), 2)
        p.unrealized_pnl_pct = round(((px - p.avg_cost) / p.avg_cost * 100.0) if p.avg_cost > 0 else 0.0, 2)
        day_changes[p.symbol.upper()] = quote.get("day_change_pct")
        acc_totals[p.account_id] = acc_totals.get(p.account_id, 0.0) + (p.market_value or 0.0)

    for p in positions:
        tot = acc_totals.get(p.account_id, 0.0)
        p.weight_pct = round(((p.market_value or 0.0) / tot * 100.0) if tot > 0 else 0.0, 1)

    return day_changes


def record_manual_portfolio_update(
    *,
    cash: Optional[Dict[str, float]] = None,
    source: str = "telegram",
    state_path: Path = DEFAULT_WATCH_STATE_PATH,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Record timestamp and optional cash balances from a direct Telegram portfolio update."""
    state = _load_watch_state(state_path)
    now_iso = (now or datetime.now()).isoformat(timespec="seconds")
    state["last_manual_update_at"] = now_iso
    state["last_source"] = source
    if cash:
        existing_cash = state.get("last_cash")
        merged_cash: Dict[str, float] = (
            {str(k).upper(): float(v) for k, v in existing_cash.items() if v is not None}
            if isinstance(existing_cash, dict)
            else {}
        )
        for curr_key, val in cash.items():
            if val is not None and float(val) >= 0:
                merged_cash[str(curr_key).upper()] = float(val)
        state["last_cash"] = merged_cash
    _save_watch_state(state, state_path)
    return state


def _parse_iso_dt(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def _sync_age_hours(sync_at_str: Optional[str], now: datetime) -> Optional[float]:
    if not sync_at_str:
        return None
    try:
        parsed = datetime.fromisoformat(str(sync_at_str).replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            ref = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
        else:
            ref = now.replace(tzinfo=None)
        return max(0.0, (ref - parsed).total_seconds() / 3600.0)
    except ValueError:
        return None


def format_hourly_portfolio_update(
    service: MidasPortfolioService,
    *,
    live_prices: Optional[Dict[str, Dict[str, Optional[float]]]] = None,
    sync_state: Optional[Dict[str, Any]] = None,
    state_path: Path = DEFAULT_WATCH_STATE_PATH,
    now: Optional[datetime] = None,
    next_slot_text: Optional[str] = None,
) -> Optional[str]:
    """Build a compact Turkish hourly portfolio digest with live PnL, stops, and warnings.

    Returns ``None`` when no positions exist so empty portfolios never spam Telegram.
    """
    positions = service.get_held_positions()
    if not positions:
        return None

    ref_now = now or datetime.now()
    prices = live_prices if live_prices is not None else fetch_live_position_prices(positions)
    day_changes = apply_live_prices_to_positions(positions, prices)

    price_risk = service._latest_db_prices_and_risk([p.symbol for p in positions if p.market != "CRYPTO"])
    crypto_snaps = service._latest_crypto_snapshots([p.symbol for p in positions if p.market == "CRYPTO"])
    counts_by_acc: Dict[int, int] = {}
    for p in positions:
        counts_by_acc[p.account_id] = counts_by_acc.get(p.account_id, 0) + 1

    evaluated: List[Tuple[HeldPosition, PositionDecision]] = []
    alerts: List[str] = []
    for p in positions:
        if p.market == "CRYPTO":
            dec = crypto_position_decision(crypto_snaps.get(p.symbol))
        else:
            hist = service.report_service.get_stock_history(p.symbol, limit=1)
            latest_row: Optional[AnalysisRow] = hist[0] if hist else None
            rk = price_risk.get(p.symbol) or {}
            dec = resolve_position_decision(
                held=p,
                analysis=latest_row,
                atr_14=rk.get("atr_14"),
                ma20=rk.get("ma20"),
                recent_high_20d=rk.get("high_20d"),
                account_position_count=counts_by_acc.get(p.account_id, 1),
            )
        evaluated.append((p, dec))

        px = p.current_price or p.avg_cost
        stop = dec.trailing_stop
        if stop and stop > 0 and px > 0:
            if px <= stop:
                alerts.append(f"• 🔴 {p.symbol}: iz süren stop kırıldı! ({px:g} ≤ {stop:g} {p.currency})")
            elif (px - stop) / stop <= 0.025:
                dist = (px - stop) / stop * 100.0
                alerts.append(f"• ⚠️ {p.symbol}: stop çizgisine çok yakın (+%{dist:.1f}, stop {stop:g})")
        if p.weight_pct >= 35.0:
            alerts.append(f"• ⚠️ {p.symbol}: yüksek tek hisse yoğunlaşması (%{p.weight_pct:.0f})")

    state = sync_state if sync_state is not None else _load_watch_state(state_path)
    cash_map = state.get("last_cash") if isinstance(state.get("last_cash"), dict) else {}

    by_acc: Dict[str, List[Tuple[HeldPosition, PositionDecision]]] = {}
    for item in evaluated:
        key = f"{item[0].account_name} ({item[0].currency})"
        by_acc.setdefault(key, []).append(item)

    lines = [f"💼 Midas Portföy Anlık Özeti ({ref_now.strftime('%H:%M')} TSİ)", ""]
    for acc_title, acc_items in by_acc.items():
        tot_mv = sum(p.market_value or 0.0 for p, _ in acc_items)
        tot_cost = sum(p.avg_cost * p.quantity for p, _ in acc_items)
        tot_pnl = tot_mv - tot_cost
        tot_pct = (tot_pnl / tot_cost * 100.0) if tot_cost > 0 else 0.0
        weighted_day_num = sum(
            (p.market_value or 0.0) * float(day_changes[p.symbol.upper()])
            for p, _ in acc_items
            if day_changes.get(p.symbol.upper()) is not None
        )
        weighted_day_den = sum(
            (p.market_value or 0.0)
            for p, _ in acc_items
            if day_changes.get(p.symbol.upper()) is not None
        )
        day_str = (
            f" · Gün: {weighted_day_num / weighted_day_den:+.2f}%"
            if weighted_day_den > 0
            else ""
        )
        curr = acc_items[0][0].currency
        cash_val = cash_map.get(curr)
        cash_str = f" · Nakit: {float(cash_val):,.2f} {curr}" if cash_val is not None else ""

        lines.append(
            f"📌 {acc_title} — {tot_mv:,.2f} {curr} | K/Z: {tot_pnl:+,.2f} ({tot_pct:+.1f}%){day_str}{cash_str}"
        )
        for p, dec in sorted(acc_items, key=lambda x: (-x[0].weight_pct, x[0].symbol)):
            px = p.current_price if p.current_price is not None else p.avg_cost
            d_chg = day_changes.get(p.symbol.upper())
            d_txt = f" ({d_chg:+.1f}% gün)" if d_chg is not None else ""
            stop_txt = f" | Stop:{dec.trailing_stop:g}" if dec.trailing_stop else ""
            lines.append(
                f"• {p.symbol}: {px:g}{d_txt} | K/Z: {p.unrealized_pnl_pct:+.1f}% | {dec.action_label}{stop_txt}"
            )
        lines.append("")

    if alerts:
        lines.append("🚨 Anlık Uyarılar:")
        lines.extend(alerts[:6])
        lines.append("")

    manual_ts = state.get("last_manual_update_at")
    gist_ts = state.get("last_gist_updated_at") or state.get("last_sync_at")
    manual_dt = _parse_iso_dt(manual_ts)
    gist_dt = _parse_iso_dt(gist_ts)

    if manual_ts and (not gist_ts or (manual_dt is not None and gist_dt is not None and manual_dt >= gist_dt)):
        lines.append(f"🔄 Portföy kaynağı: Telegram kaydı (son güncelleme: {str(manual_ts)[:16]})")
    elif gist_ts:
        age_h = _sync_age_hours(gist_ts, ref_now)
        stale_warn = (
            f" ⚠️ ({age_h:.0f} saattir güncellenmedi — Grok Bot oturumunu kontrol et)"
            if (age_h is not None and age_h > STALE_SYNC_HOURS)
            else ""
        )
        lines.append(f"🔄 Son Midas senkronu: {str(gist_ts)[:19]}{stale_warn}")
    else:
        lines.append("🔄 Portföy kaynağı: Telegram / manuel kayıt")

    if next_slot_text:
        lines.append(f"⏱️ Sıradaki: {next_slot_text}")
    lines.append(UNPROVEN_SIGNAL_NOTE)
    return "\n".join(lines).strip()


__all__ = [
    "DEFAULT_GIST_FILENAME",
    "DEFAULT_WATCH_STATE_PATH",
    "ParsedGistPortfolio",
    "apply_live_prices_to_positions",
    "fetch_live_position_prices",
    "fetch_midas_gist_snapshot",
    "format_hourly_portfolio_update",
    "parse_midas_gist_payload",
    "record_manual_portfolio_update",
    "sync_midas_from_gist",
]
