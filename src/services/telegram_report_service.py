# -*- coding: utf-8 -*-
"""
Smart Turkish Telegram bot query & formatting service.

Reads persisted analysis_history from SQLite, quant forward status, live scanner
state, and Tavily budget state to serve interactive Telegram queries:
- /rapor [tarih]
- /borsa <BIST|ABD|EU|HEPSI> [tarih]
- /sinyaller [AL|SAT|IZLE|HEPSI] [tarih] [borsa] (plus /al, /sat, /izle)
- /hisse <SEMBOL> [tarih]
- /tarihler
- /durum
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


EU_SUFFIXES = (
    ".DE", ".PA", ".AS", ".L", ".MI", ".MC", ".SW", ".BR",
    ".VI", ".CO", ".ST", ".HE", ".OL", ".LS", ".IR",
)

MARKET_LABELS = {
    "BIST": "🇹🇷 BIST",
    "ABD": "🇺🇸 ABD",
    "EU": "🇪🇺 Avrupa",
    "CN_HK": "🇨🇳 Çin/HK",
    "CRYPTO": "🪙 Kripto",
    "OTHER": "🌐 Diğer",
}

MARKET_ALIASES = {
    "bist": "BIST",
    "tr": "BIST",
    "turkiye": "BIST",
    "türkiye": "BIST",
    "istanbul": "BIST",
    "abd": "ABD",
    "us": "ABD",
    "usa": "ABD",
    "amerika": "ABD",
    "nasdaq": "ABD",
    "nyse": "ABD",
    "eu": "EU",
    "avrupa": "EU",
    "europe": "EU",
    "cn": "CN_HK",
    "hk": "CN_HK",
    "cin": "CN_HK",
    "çin": "CN_HK",
    "kripto": "CRYPTO",
    "crypto": "CRYPTO",
    "hepsi": "ALL",
    "all": "ALL",
    "tumu": "ALL",
    "tümü": "ALL",
}

SIGNAL_ALIASES = {
    "al": "AL",
    "buy": "AL",
    "guclual": "AL",
    "güçlüal": "AL",
    "sat": "SAT",
    "azalt": "SAT",
    "sell": "SAT",
    "reduce": "SAT",
    "izle": "IZLE",
    "tut": "IZLE",
    "watch": "IZLE",
    "hold": "IZLE",
    "hepsi": "ALL",
    "all": "ALL",
    "tumu": "ALL",
    "tümü": "ALL",
}

SIGNAL_ICONS = {
    "AL": "🟢 AL",
    "IZLE": "🟡 İZLE",
    "SAT": "🔴 SAT/AZALT",
}


@dataclass
class AnalysisRow:
    code: str
    name: str
    market: str
    signal: str
    raw_advice: str
    score: Optional[int]
    trend: str
    summary: str
    ideal_buy: str
    secondary_buy: str
    stop_loss: str
    take_profit: str
    created_at: str
    report_date: str


_TR_FOLD_TABLE = str.maketrans({
    "İ": "i",
    "I": "i",
    "Ş": "s",
    "ş": "s",
    "Ğ": "g",
    "ğ": "g",
    "Ü": "u",
    "ü": "u",
    "Ö": "o",
    "ö": "o",
    "Ç": "c",
    "ç": "c",
    "ı": "i",
})


def _fold_tr_query(text: str) -> str:
    """Fold Turkish characters to ASCII lowercase for resilient ticker/company search."""
    return (text or "").translate(_TR_FOLD_TABLE).lower().strip()


def classify_market(code: str) -> str:
    """Classify a ticker into BIST, ABD, EU, CN_HK, CRYPTO, or OTHER."""
    sym = (code or "").strip().upper()
    if not sym:
        return "OTHER"
    if sym.endswith(".IS"):
        return "BIST"
    if sym.endswith(("-USD", "USDT", "-EUR")):
        return "CRYPTO"
    if any(sym.endswith(suf) for suf in EU_SUFFIXES):
        return "EU"
    if sym.endswith((".HK", ".SS", ".SZ", ".BJ")) or re.fullmatch(r"\d{6}", sym):
        return "CN_HK"
    if re.fullmatch(r"[A-Z]{1,5}(?:[.-][A-Z])?", sym):
        return "ABD"
    return "OTHER"


def normalize_signal(raw_advice: Optional[str]) -> str:
    """Bucket TR/EN/ZH operation_advice strings into AL, SAT, or IZLE."""
    text = (raw_advice or "").strip().lower()
    if not text:
        return "IZLE"
    # Sell / reduce takes precedence on mixed labels like "İzle / Azalt" or "Azalt/Sat"
    if any(k in text for k in ("azalt", "sell", "reduce", "卖出", "减仓", "清仓")) or re.search(r"\bsat\b", text):
        return "SAT"
    if any(k in text for k in ("strong buy", "买入", "加仓", "逢低买入")) or re.search(r"\b(al|buy)\b", text):
        return "AL"
    return "IZLE"


def parse_date_arg(token: str, *, today: Optional[date] = None) -> Optional[str]:
    """Parse TR/ISO date tokens into YYYY-MM-DD, or return None if not a date."""
    raw = (token or "").strip().lower()
    if not raw:
        return None
    # Same report day as the queries below: runs before 06:00 belong to the previous evening.
    ref = today or (datetime.now() - timedelta(hours=6)).date()
    if raw in ("bugun", "bugün", "today"):
        return ref.isoformat()
    if raw in ("dun", "dün", "yesterday"):
        return (ref - timedelta(days=1)).isoformat()
    if raw in ("evvelsi", "onceki", "önceki"):
        return (ref - timedelta(days=2)).isoformat()
    # YYYY-MM-DD or YYYY/MM/DD or YYYY.MM.DD
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    # DD.MM.YYYY or DD/MM/YYYY or DD-MM-YYYY
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", raw)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    # DD.MM or DD/MM (current year)
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})", raw)
    if m:
        try:
            return date(ref.year, int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def chunk_telegram_text(text: str, max_chars: int = 3900) -> List[str]:
    """Split long Telegram replies on line boundaries to stay under the 4096-char cap."""
    content = (text or "").strip()
    if not content:
        return []
    if len(content) <= max_chars:
        return [content]

    chunks: List[str] = []
    current_lines: List[str] = []
    current_len = 0
    for line in content.splitlines():
        line_len = len(line) + 1
        if current_lines and (current_len + line_len) > max_chars:
            chunks.append("\n".join(current_lines).strip())
            current_lines = [line]
            current_len = line_len
        elif line_len > max_chars:
            if current_lines:
                chunks.append("\n".join(current_lines).strip())
                current_lines = []
                current_len = 0
            for start in range(0, len(line), max_chars):
                chunks.append(line[start : start + max_chars])
        else:
            current_lines.append(line)
            current_len += line_len
    if current_lines:
        chunks.append("\n".join(current_lines).strip())
    return [c for c in chunks if c]


def _fmt_level(val: Any) -> str:
    """Format numeric or string price level safely for display."""
    if val is None:
        return ""
    if isinstance(val, (int, float)):
        if val == 0:
            return ""
        return f"{val:.2f}".rstrip("0").rstrip(".")
    return str(val).strip()


def _safe_str(val: Any, default: str = "") -> str:
    if val is None:
        return default
    return str(val).strip() or default


class TelegramReportService:
    """Query & format analysis reports, market batches, and signals for Telegram."""

    def __init__(
        self,
        db_path: str = "./data/stock_analysis.db",
        *,
        tavily_budget_file: str = "./data/tavily_budget.json",
        equity_radar_file: str = "./data/equity_radar_latest.json",
        api_base_url: str = "http://127.0.0.1:8000",
    ):
        self.db_path = Path(db_path)
        self.tavily_budget_file = Path(tavily_budget_file)
        self.equity_radar_file = Path(equity_radar_file)
        self.api_base_url = api_base_url.rstrip("/")

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def get_available_dates(self, limit: int = 15) -> List[Dict[str, Any]]:
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT date(created_at, '-6 hours') AS d, code, operation_advice, created_at
                FROM analysis_history
                WHERE created_at IS NOT NULL
                ORDER BY d DESC, created_at DESC
                """
            ).fetchall()

        # Deduplicate per (date, code) keeping latest analysis of that stock on that day
        by_date: Dict[str, Dict[str, str]] = {}
        for r in rows:
            d = r["d"]
            if not d:
                continue
            if d not in by_date and len(by_date) >= limit:
                continue
            code = (r["code"] or "").upper()
            bucket = by_date.setdefault(d, {})
            if code not in bucket:
                bucket[code] = normalize_signal(r["operation_advice"])

        summary: List[Dict[str, Any]] = []
        for d in sorted(by_date.keys(), reverse=True)[:limit]:
            sigs = list(by_date[d].values())
            summary.append(
                {
                    "date": d,
                    "total": len(sigs),
                    "AL": sigs.count("AL"),
                    "IZLE": sigs.count("IZLE"),
                    "SAT": sigs.count("SAT"),
                }
            )
        return summary

    def get_latest_date(self) -> Optional[str]:
        dates = self.get_available_dates(limit=1)
        return dates[0]["date"] if dates else None

    def get_rows_for_date(self, target_date: str) -> List[AnalysisRow]:
        """Return deduplicated (latest per stock) analysis rows for YYYY-MM-DD."""
        if not self.db_path.exists():
            return []
        with self._connect() as conn:
            raw_rows = conn.execute(
                """
                SELECT code, name, sentiment_score, operation_advice, trend_prediction,
                       analysis_summary, ideal_buy, secondary_buy, stop_loss, take_profit,
                       created_at, date(created_at, '-6 hours') AS report_date
                FROM analysis_history
                WHERE date(created_at, '-6 hours') = ?
                ORDER BY created_at DESC, id DESC
                """,
                (target_date,),
            ).fetchall()

        seen_codes = set()
        results: List[AnalysisRow] = []
        for r in raw_rows:
            code = (r["code"] or "").strip().upper()
            if not code or code in seen_codes:
                continue
            seen_codes.add(code)
            score_val = r["sentiment_score"]
            try:
                score = int(score_val) if score_val is not None else None
            except (TypeError, ValueError):
                score = None
            results.append(
                AnalysisRow(
                    code=code,
                    name=_safe_str(r["name"], code),
                    market=classify_market(code),
                    signal=normalize_signal(r["operation_advice"]),
                    raw_advice=_safe_str(r["operation_advice"], "İzle"),
                    score=score,
                    trend=_safe_str(r["trend_prediction"]),
                    summary=_safe_str(r["analysis_summary"]),
                    ideal_buy=_fmt_level(r["ideal_buy"]),
                    secondary_buy=_fmt_level(r["secondary_buy"]),
                    stop_loss=_fmt_level(r["stop_loss"]),
                    take_profit=_fmt_level(r["take_profit"]),
                    created_at=_safe_str(r["created_at"]),
                    report_date=_safe_str(r["report_date"], target_date),
                )
            )
        results.sort(key=lambda x: (x.score if x.score is not None else -1, x.code), reverse=True)
        return results

    def get_stock_history(self, symbol: str, *, target_date: Optional[str] = None, limit: int = 5) -> List[AnalysisRow]:
        if not self.db_path.exists():
            return []
        sym = (symbol or "").strip().upper()
        candidates = [sym]
        if "." not in sym and re.fullmatch(r"[A-Z]{3,6}", sym):
            candidates.append(f"{sym}.IS")

        with self._connect() as conn:
            placeholders = ",".join("?" for _ in candidates)
            params: List[Any] = list(candidates)
            where = f"UPPER(code) IN ({placeholders})"
            if target_date:
                where += " AND date(created_at, '-6 hours') = ?"
                params.append(target_date)
            params.append(max(1, limit))
            raw_rows = conn.execute(
                f"""
                SELECT code, name, sentiment_score, operation_advice, trend_prediction,
                       analysis_summary, ideal_buy, secondary_buy, stop_loss, take_profit,
                       created_at, date(created_at, '-6 hours') AS report_date
                FROM analysis_history
                WHERE {where}
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()

        out: List[AnalysisRow] = []
        for r in raw_rows:
            score_val = r["sentiment_score"]
            try:
                score = int(score_val) if score_val is not None else None
            except (TypeError, ValueError):
                score = None
            code = (r["code"] or "").strip().upper()
            out.append(
                AnalysisRow(
                    code=code,
                    name=_safe_str(r["name"], code),
                    market=classify_market(code),
                    signal=normalize_signal(r["operation_advice"]),
                    raw_advice=_safe_str(r["operation_advice"], "İzle"),
                    score=score,
                    trend=_safe_str(r["trend_prediction"]),
                    summary=_safe_str(r["analysis_summary"]),
                    ideal_buy=_fmt_level(r["ideal_buy"]),
                    secondary_buy=_fmt_level(r["secondary_buy"]),
                    stop_loss=_fmt_level(r["stop_loss"]),
                    take_profit=_fmt_level(r["take_profit"]),
                    created_at=_safe_str(r["created_at"]),
                    report_date=_safe_str(r["report_date"]),
                )
            )
        return out

    def _resolve_date_or_latest(self, explicit_date: Optional[str]) -> Tuple[Optional[str], bool]:
        if explicit_date:
            return explicit_date, False
        return self.get_latest_date(), True

    @staticmethod
    def _short(text: str, max_len: int = 110) -> str:
        clean = re.sub(r"\s+", " ", (text or "")).strip()
        if len(clean) <= max_len:
            return clean
        return clean[: max_len - 1].rstrip() + "…"

    def format_help(self) -> str:
        return "\n".join(
            [
                "🤖 Daily Stock Analysis — Akıllı Telegram Komutları",
                "",
                "📅 Tarihli Günlük Rapor:",
                "• /rapor — En son günün özeti",
                "• /rapor dün  |  /rapor 2026-12-11  |  /rapor 11.12.2026",
                "",
                "🏛️ Borsa Borsa Toplu Analiz:",
                "• /borsa bist [tarih] — BIST hisseleri",
                "• /borsa abd [tarih] — ABD hisseleri",
                "• /borsa eu [tarih] — Avrupa hisseleri",
                "• /borsa hepsi [tarih] — Tüm borsalar gruplu",
                "",
                "🚦 AL / SAT / İZLE Sinyalleri:",
                "• /al [tarih] [borsa] — Tüm AL sinyalleri",
                "• /sat [tarih] [borsa] — Tüm SAT / AZALT sinyalleri",
                "• /izle [tarih] [borsa] — Portföy dışı İZLE listesi",
                "• /sinyaller [al|sat|izle|hepsi] [tarih] [borsa]",
                "",
                "💼 Midas Portföy & Doğal Değişiklik Bildirimi:",
                "• /aldim, /sattim — Butonlarla adım adım alış / satış bildirimi",
                "• /portfoy — BIST, ABD & Kripto varlıkları, K/Z ve net aksiyonlar",
                "• /portfoy canli — Anlık K/Z, günlük değişim & iz süren stoplar",
                "• /portfoy toplu — Tek mesajda çok satırlı veya JSON toplu portföy yükleme",
                "• /portfoy nakit 15000 TL — TRY/USD nakit bakiyesini güncelle",
                "• /portfoy al|sat|ayarla|sil THYAO 50 310 — Hızlı pozisyon komutu",
                "• /portfoy saatler — Bugünkü rastgele saatlik bildirim dakikasını gör",
                "• /tut — Portföyde TUT (HOLD) + iz süren stop çizgileri",
                "• 💬 Slashsız doğal mesaj (onay butonlu): 'THYAO 50 adet 312,50 aldım', 'NVDA 3 sattım', 'ASELS tamamen sattım'",
                "• 📸 Midas/Borsa ekran görüntüsü veya 📄 PDF/CSV atın → otomatik okur!",
                "",
                "🪙 Kripto: BTC/ETH Kararı (5-SMA) & 100+ Coin Radarı:",
                "• /kripto — BTC/ETH 5-SMA kararı, makro rejim, radar Top-8 & sıra dışı hareketler",
                "• /kripto sinyaller — BTC/ETH kararı + radar skor listesi, squeeze/kırılım (radar karar değildir)",
                "• /kripto BTC (veya SOL, PEPE...) — Derin 5-sütun + 3-borsa türev & balina raporu",
                "• /kripto tara — Canlı 100+ coin taraması başlat",
                "• /kripto al|ayarla|sat|sil BTC 0.05 62000 — Kripto portföy kaydı",
                "",
                "🏆 Faktör Sıralaması, Radar, Detay & Sunucu:",
                "• /radar [bist|abd|eu|ipo] — 1. Aşama BIST + ABD + Avrupa fırsat taraması",
                "• /qvm [bist|abd|eu|hepsi] — Kalite + Değer + Momentum sıralaması",
                "• /hisse THYAO [tarih] — Detaylı rapor + son 5 gün puanı",
                "• /karne — Sinyaller işe yarıyor mu? Hepsi endekse göre (her cuma raporda da gelir)",
                "• /tarihler — Rapor bulunan son 15 gün",
                "• /durum — 120G ileri sınav, kripto tarayıcı ve Tavily kotası",
            ]
        )

    def format_dates_list(self, limit: int = 15) -> Tuple[str, List[str]]:
        dates = self.get_available_dates(limit=limit)
        if not dates:
            return "📭 Veritabanında henüz kayıtlı analiz raporu yok.", []
        lines = [f"📅 Rapor Bulunan Son {len(dates)} Tarih", ""]
        for d in dates:
            lines.append(
                f"• {d['date']} — {d['total']} hisse "
                f"(🟢 {d['AL']} AL · 🟡 {d['IZLE']} İZLE · 🔴 {d['SAT']} SAT)"
            )
        lines.append("")
        lines.append("Bir günü görmek için: /rapor YYYY-MM-DD veya aşağıdaki butonlara dokunun.")
        return "\n".join(lines), [d["date"] for d in dates[:6]]

    def format_daily_report(self, args: Sequence[str], *, today: Optional[date] = None) -> str:
        explicit_date = parse_date_arg(args[0], today=today) if args else None
        if args and explicit_date is None and args[0].strip().lower() not in ("son", "latest"):
            return f"⚠️ Geçersiz tarih: '{args[0]}'\nÖrnekler: /rapor dün, /rapor 2026-12-11, /rapor 11.12.2026"

        target_date, is_latest = self._resolve_date_or_latest(explicit_date)
        if not target_date:
            return "📭 Veritabanında henüz kayıtlı analiz raporu yok."

        rows = self.get_rows_for_date(target_date)
        if not rows:
            recent = ", ".join(d["date"] for d in self.get_available_dates(limit=5))
            return f"📭 {target_date} tarihinde kayıtlı rapor yok.\nMevcut son tarihler: {recent or 'yok'}"

        al_count = sum(1 for r in rows if r.signal == "AL")
        izle_count = sum(1 for r in rows if r.signal == "IZLE")
        sat_count = sum(1 for r in rows if r.signal == "SAT")

        by_market: Dict[str, int] = {}
        for r in rows:
            by_market[r.market] = by_market.get(r.market, 0) + 1

        market_line = " · ".join(
            f"{MARKET_LABELS.get(m, m)}: {cnt}"
            for m, cnt in sorted(by_market.items(), key=lambda kv: -kv[1])
        )
        tag = " (En Son)" if is_latest else ""
        lines = [
            f"📊 Günlük Analiz Özeti — {target_date}{tag}",
            f"Toplam {len(rows)} hisse | 🟢 {al_count} AL · 🟡 {izle_count} İZLE · 🔴 {sat_count} SAT/AZALT",
            market_line,
            "",
            "🏆 En Yüksek Puanlı 5 Hisse:",
        ]
        for r in rows[:5]:
            sc = f"{r.score}" if r.score is not None else "-"
            lines.append(f"• {r.code} ({sc}p · {SIGNAL_ICONS[r.signal]}) — {self._short(r.summary, 95)}")

        if len(rows) > 5:
            lines.append("")
            lines.append("⚠️ En Düşük Puanlı 5 Hisse:")
            for r in reversed(rows[-5:]):
                sc = f"{r.score}" if r.score is not None else "-"
                lines.append(f"• {r.code} ({sc}p · {SIGNAL_ICONS[r.signal]}) — {self._short(r.summary, 95)}")

        lines.append("")
        lines.append(f"Detay: /borsa bist {target_date} · /borsa abd {target_date} · /sinyaller al {target_date}")
        return "\n".join(lines)

    def format_market_batch(self, args: Sequence[str], *, today: Optional[date] = None) -> str:
        market_filter: Optional[str] = None
        explicit_date: Optional[str] = None
        for tok in args:
            low = tok.strip().lower()
            if low in MARKET_ALIASES:
                market_filter = MARKET_ALIASES[low]
            else:
                parsed = parse_date_arg(tok, today=today)
                if parsed:
                    explicit_date = parsed
        if market_filter is None:
            market_filter = "ALL"

        target_date, _ = self._resolve_date_or_latest(explicit_date)
        if not target_date:
            return "📭 Veritabanında henüz kayıtlı analiz raporu yok."

        rows = self.get_rows_for_date(target_date)
        if not rows:
            recent = ", ".join(d["date"] for d in self.get_available_dates(limit=5))
            return f"📭 {target_date} tarihinde kayıtlı rapor yok.\nMevcut son tarihler: {recent or 'yok'}"

        if market_filter != "ALL":
            rows = [r for r in rows if r.market == market_filter]
            if not rows:
                return f"📭 {target_date} tarihinde {MARKET_LABELS.get(market_filter, market_filter)} için analiz bulunamadı."

        grouped: Dict[str, List[AnalysisRow]] = {}
        for r in rows:
            grouped.setdefault(r.market, []).append(r)

        order = ["BIST", "ABD", "EU", "CN_HK", "CRYPTO", "OTHER"]
        header_mkt = "Tüm Borsalar" if market_filter == "ALL" else MARKET_LABELS.get(market_filter, market_filter)
        lines = [f"🏛️ Borsa Bazlı Toplu Analiz — {header_mkt} ({target_date})", ""]

        for m in order:
            m_rows = grouped.get(m)
            if not m_rows:
                continue
            al_c = sum(1 for r in m_rows if r.signal == "AL")
            iz_c = sum(1 for r in m_rows if r.signal == "IZLE")
            sa_c = sum(1 for r in m_rows if r.signal == "SAT")
            lines.append(f"{MARKET_LABELS.get(m, m)} ({len(m_rows)} hisse | 🟢{al_c} 🟡{iz_c} 🔴{sa_c})")
            for r in m_rows:
                sc = f"{r.score}p" if r.score is not None else "-p"
                levels = []
                if r.ideal_buy:
                    levels.append(f"Alım:{r.ideal_buy}")
                if r.stop_loss:
                    levels.append(f"Stop:{r.stop_loss}")
                if r.take_profit:
                    levels.append(f"Hedef:{r.take_profit}")
                lvl_str = f" [{', '.join(levels)}]" if levels else ""
                lines.append(f"• {r.code} | {sc} | {SIGNAL_ICONS[r.signal]} ({r.raw_advice}){lvl_str}")
                if r.summary:
                    lines.append(f"  ↳ {self._short(r.summary, 115)}")
            lines.append("")
        return "\n".join(lines).strip()

    def format_signals_batch(
        self,
        args: Sequence[str],
        *,
        default_signal: str = "ALL",
        today: Optional[date] = None,
    ) -> str:
        signal_filter = default_signal
        market_filter = "ALL"
        explicit_date: Optional[str] = None

        for tok in args:
            low = tok.strip().lower()
            if low in SIGNAL_ALIASES:
                signal_filter = SIGNAL_ALIASES[low]
            elif low in MARKET_ALIASES:
                market_filter = MARKET_ALIASES[low]
            else:
                parsed = parse_date_arg(tok, today=today)
                if parsed:
                    explicit_date = parsed

        target_date, _ = self._resolve_date_or_latest(explicit_date)
        if not target_date:
            return "📭 Veritabanında henüz kayıtlı analiz raporu yok."

        rows = self.get_rows_for_date(target_date)
        if not rows:
            recent = ", ".join(d["date"] for d in self.get_available_dates(limit=5))
            return f"📭 {target_date} tarihinde kayıtlı rapor yok.\nMevcut son tarihler: {recent or 'yok'}"

        if market_filter != "ALL":
            rows = [r for r in rows if r.market == market_filter]

        mkt_tag = f" · {MARKET_LABELS.get(market_filter, market_filter)}" if market_filter != "ALL" else ""
        if signal_filter != "ALL":
            filtered = [r for r in rows if r.signal == signal_filter]
            title = f"🚦 {SIGNAL_ICONS[signal_filter]} Sinyalleri — {target_date}{mkt_tag} ({len(filtered)} hisse)"
            if not filtered:
                return f"{title}\n\nBu kriterde sinyal yok."
            lines = [title, ""]
            for r in filtered:
                sc = f"{r.score}p" if r.score is not None else "-p"
                lines.append(f"• {r.code} ({MARKET_LABELS.get(r.market, r.market)}) | {sc} | {r.raw_advice}")
                if r.summary:
                    lines.append(f"  ↳ {self._short(r.summary, 115)}")
            return "\n".join(lines)

        lines = [f"🚦 Toplu Sinyal Özeti — {target_date}{mkt_tag} ({len(rows)} hisse)", ""]
        for bucket in ("AL", "SAT", "IZLE"):
            b_rows = [r for r in rows if r.signal == bucket]
            lines.append(f"{SIGNAL_ICONS[bucket]} ({len(b_rows)})")
            if not b_rows:
                lines.append("• Yok")
            else:
                for r in b_rows:
                    sc = f"{r.score}p" if r.score is not None else "-p"
                    lines.append(f"• {r.code} ({sc}) — {self._short(r.summary, 85)}")
            lines.append("")
        return "\n".join(lines).strip()

    def format_stock_detail(self, args: Sequence[str], *, today: Optional[date] = None) -> str:
        if not args:
            return "Kullanım: /hisse THYAO [tarih]\nÖrnek: /hisse NVDA  veya  /hisse THYAO.IS 2026-12-11"
        symbol = args[0].strip().upper()
        explicit_date = parse_date_arg(args[1], today=today) if len(args) > 1 else None

        rows = self.get_stock_history(symbol, target_date=explicit_date, limit=5)
        if not rows:
            date_note = f" ({explicit_date})" if explicit_date else ""
            return f"📭 '{symbol}' için kayıtlı analiz bulunamadı{date_note}."

        latest = rows[0]
        sc = f"{latest.score}/100" if latest.score is not None else "-"
        lines = [
            f"🔎 {latest.code} — {latest.name} ({MARKET_LABELS.get(latest.market, latest.market)})",
            f"Tarih: {latest.report_date} | Puan: {sc} | Sinyal: {SIGNAL_ICONS[latest.signal]} ({latest.raw_advice})",
        ]
        if latest.trend:
            lines.append(f"Trend: {latest.trend}")
        levels = []
        if latest.ideal_buy:
            levels.append(f"İdeal Alım: {latest.ideal_buy}")
        if latest.secondary_buy:
            levels.append(f"İkincil Alım: {latest.secondary_buy}")
        if latest.stop_loss:
            levels.append(f"Stop-Loss: {latest.stop_loss}")
        if latest.take_profit:
            levels.append(f"Hedef: {latest.take_profit}")
        if levels:
            lines.append("Seviyeler: " + " | ".join(levels))
        if latest.summary:
            lines.append("")
            lines.append(f"Özet: {latest.summary}")

        if len(rows) > 1 and not explicit_date:
            lines.append("")
            lines.append("📈 Son Kayıtlar:")
            for r in rows:
                rsc = f"{r.score}p" if r.score is not None else "-p"
                lines.append(f"• {r.report_date}: {rsc} · {SIGNAL_ICONS[r.signal]} ({r.raw_advice})")
        return "\n".join(lines)

    def _latest_distinct_rows(self) -> List[AnalysisRow]:
        """Return the latest persisted row per symbol from analysis_history."""
        with self._connect() as conn:
            raw_rows = conn.execute(
                """
                SELECT code, name, sentiment_score, operation_advice, trend_prediction,
                       analysis_summary, ideal_buy, secondary_buy, stop_loss, take_profit,
                       created_at, date(created_at, '-6 hours') AS report_date
                FROM analysis_history
                ORDER BY created_at DESC, id DESC
                """
            ).fetchall()

        seen: set[str] = set()
        out: List[AnalysisRow] = []
        for r in raw_rows:
            code = (r["code"] or "").strip().upper()
            if not code or code in seen:
                continue
            seen.add(code)
            score_val = r["sentiment_score"]
            try:
                score = int(score_val) if score_val is not None else None
            except (TypeError, ValueError):
                score = None
            out.append(
                AnalysisRow(
                    code=code,
                    name=_safe_str(r["name"], code),
                    market=classify_market(code),
                    signal=normalize_signal(r["operation_advice"]),
                    raw_advice=_safe_str(r["operation_advice"], "İzle"),
                    score=score,
                    trend=_safe_str(r["trend_prediction"]),
                    summary=_safe_str(r["analysis_summary"]),
                    ideal_buy=_fmt_level(r["ideal_buy"]),
                    secondary_buy=_fmt_level(r["secondary_buy"]),
                    stop_loss=_fmt_level(r["stop_loss"]),
                    take_profit=_fmt_level(r["take_profit"]),
                    created_at=_safe_str(r["created_at"]),
                    report_date=_safe_str(r["report_date"]),
                )
            )
        return out

    def search_symbols(self, query: str, *, limit: int = 8) -> List[AnalysisRow]:
        """Search latest tracked stocks by ticker prefix, alias, or company name."""
        latest_rows = self._latest_distinct_rows()
        q_fold = _fold_tr_query(query)
        if not q_fold:
            return sorted(
                latest_rows,
                key=lambda r: (-(r.score if r.score is not None else -1), r.code),
            )[: max(1, limit)]

        ranked: List[Tuple[int, int, str, AnalysisRow]] = []
        for row in latest_rows:
            full_code = _fold_tr_query(row.code)
            base_code = full_code.split(".", 1)[0]
            name_fold = _fold_tr_query(row.name)
            name_words = [w for w in re.split(r"[\s\-./]+", name_fold) if w]

            if q_fold == base_code or q_fold == full_code:
                rank = 0
            elif base_code.startswith(q_fold) or full_code.startswith(q_fold):
                rank = 1
            elif any(w.startswith(q_fold) for w in name_words):
                rank = 2
            elif q_fold in base_code or q_fold in full_code or q_fold in name_fold:
                rank = 3
            else:
                continue

            ranked.append((rank, -(row.score if row.score is not None else -1), row.code, row))

        ranked.sort(key=lambda item: (item[0], item[1], item[2]))
        return [item[3] for item in ranked[: max(1, limit)]]

    @staticmethod
    def _picker_keyboard(rows: Sequence[AnalysisRow]) -> Optional[List[List[Dict[str, str]]]]:
        if not rows:
            return None
        buttons: List[Dict[str, str]] = []
        for r in rows:
            emoji = SIGNAL_ICONS[r.signal].split()[0]
            sc = f"{r.score}p" if r.score is not None else "-p"
            short_name = r.name if len(r.name) <= 14 else r.name[:13].rstrip() + "…"
            buttons.append({
                "text": f"{emoji} {r.code} · {short_name} ({sc})",
                "callback_data": f"/hisse {r.code}",
            })
        return [buttons[i : i + 2] for i in range(0, len(buttons), 2)]

    def handle_stock_command(
        self,
        args: Sequence[str],
        *,
        today: Optional[date] = None,
    ) -> Tuple[str, Optional[List[List[Dict[str, str]]]]]:
        """Handle /hisse with empty quick-picker, exact lookup, or fuzzy suggestion buttons."""
        if not args:
            top_rows = self.search_symbols("", limit=8)
            base_msg = self.format_stock_detail(args, today=today)
            if not top_rows:
                return base_msg, None
            return (
                f"{base_msg}\n\n🔎 Hızlı seçim için bir hisseye dokunun (veya doğrudan adını yazın):",
                self._picker_keyboard(top_rows),
            )

        symbol = args[0].strip().upper()
        explicit_date = parse_date_arg(args[1], today=today) if len(args) > 1 else None
        rows = self.get_stock_history(symbol, target_date=explicit_date, limit=5)
        if rows:
            return self.format_stock_detail(args, today=today), None

        if not explicit_date:
            matches = self.search_symbols(args[0], limit=8)
            if len(matches) == 1:
                return self.format_stock_detail([matches[0].code], today=today), None
            if len(matches) > 1:
                lines = [f"🔎 '{args[0].strip()}' için {len(matches)} eşleşme bulundu (detay için seçin):", ""]
                for m in matches:
                    sc = f"{m.score}p" if m.score is not None else "-p"
                    lines.append(f"• {m.code} — {m.name} ({sc} · {SIGNAL_ICONS[m.signal]})")
                return "\n".join(lines), self._picker_keyboard(matches)

        return self.format_stock_detail(args, today=today), None

    def build_inline_query_results(self, query: str, *, limit: int = 8) -> List[Dict[str, Any]]:
        """Build Telegram InlineQueryResultArticle list for live `@Bot <query>` autocomplete."""
        matches = self.search_symbols(query, limit=limit)
        results: List[Dict[str, Any]] = []
        for m in matches:
            emoji = SIGNAL_ICONS[m.signal].split()[0]
            sc = f"{m.score}p" if m.score is not None else "-p"
            desc = f"{SIGNAL_ICONS[m.signal]} | {self._short(m.summary, 90)}" if m.summary else SIGNAL_ICONS[m.signal]
            results.append({
                "type": "article",
                "id": f"stock_{m.code}",
                "title": f"{emoji} {m.code} — {m.name} ({sc})",
                "description": desc,
                "input_message_content": {
                    "message_text": self.format_stock_detail([m.code]),
                },
            })
        return results

    def format_system_status(self) -> str:
        lines = ["🖥️ Sunucu & Otomasyon Durumu", ""]
        try:
            with urllib.request.urlopen(f"{self.api_base_url}/api/v1/automation/status", timeout=6) as r:
                auto = json.load(r)
            for j in auto.get("jobs", []):
                st = "🟢 Çalışıyor" if j.get("running") else ("✅ Aktif" if j.get("enabled") else "⚪ Kapalı")
                extra = f" | son: {j['last_success_at'][:16]}" if j.get("last_success_at") else ""
                lines.append(f"• {j.get('label', j['name'])}: {st}{extra}")
        except Exception as exc:
            lines.append(f"• Otomasyon API erişilemedi: {type(exc).__name__}")

        try:
            with urllib.request.urlopen(f"{self.api_base_url}/api/v1/scanner/terminal", timeout=6) as r:
                sc = json.load(r)
            st1 = (sc.get("proof_gates") or {}).get("scanner_stage1") or {}
            lines.append("")
            lines.append(
                f"🪙 Kripto Tarayıcı: {sc.get('cycles', 0)} döngü · "
                f"{st1.get('days_running', 0)}/{st1.get('min_days', 60)} gün · "
                f"işlem {sc.get('trade_count', 0)}"
            )
            forwards = (sc.get("proof_gates") or {}).get("frozen_forward") or []
            if forwards:
                lines.append("")
                lines.append("🧪 120 Günlük İleri Doğrulama:")
                for f in forwards:
                    lines.append(
                        f"• {f['strategy_key']}: {f['forward_days']}/{f['min_trading_days']} gün "
                        f"(son: {f['last_date']}, getiri: %{f['forward_return_pct']:+.2f})"
                    )
        except Exception as exc:
            lines.append(f"• Tarayıcı API erişilemedi: {type(exc).__name__}")

        if self.tavily_budget_file.exists():
            try:
                tb = json.loads(self.tavily_budget_file.read_text(encoding="utf-8"))
                lines.append("")
                lines.append(
                    f"🔍 Tavily Kredi: bugün {tb.get('day_credits', 0)} · "
                    f"bu ay {tb.get('month_credits', 0)}"
                )
            except Exception:
                pass
        else:
            lines.append("")
            lines.append("🔍 Tavily Kredi: 0 (tamamen ücretsiz akışta)")

        latest_d = self.get_latest_date()
        if latest_d:
            lines.append(f"📅 Son AI Rapor Tarihi: {latest_d}")
        return "\n".join(lines)

    def handle_command(self, raw_text: str, *, today: Optional[date] = None) -> Tuple[str, Optional[List[List[Dict[str, str]]]]]:
        """Dispatch a Telegram command text and return (reply_text, optional_inline_keyboard)."""
        text = (raw_text or "").strip()
        if not text:
            return self.format_help(), self.main_menu_keyboard()

        parts = text.split()
        cmd_raw = parts[0].strip()
        args = parts[1:]
        # Strip leading '/' and '@BotUsername'
        cmd = cmd_raw.lstrip("/").split("@", 1)[0].lower()

        if cmd in ("start", "help", "yardim", "yardım", "menu", "menü"):
            return self.format_help(), self.main_menu_keyboard()
        if cmd in ("rapor", "report", "gun", "gün"):
            return self.format_daily_report(args, today=today), self.main_menu_keyboard()
        if cmd in ("borsa", "market", "piyasa"):
            return self.format_market_batch(args, today=today), None
        if cmd in ("sinyaller", "sinyal", "signals", "signal"):
            return self.format_signals_batch(args, default_signal="ALL", today=today), None
        if cmd in ("al", "buy"):
            return self.format_signals_batch(args, default_signal="AL", today=today), None
        if cmd in ("sat", "azalt", "sell"):
            return self.format_signals_batch(args, default_signal="SAT", today=today), None
        if cmd in ("izle", "watch"):
            return self.format_signals_batch(args, default_signal="IZLE", today=today), None
        if cmd in ("tut", "hold"):
            return self._handle_tut_command(), self.main_menu_keyboard()
        if cmd in ("portfoy", "portföy", "portfolio", "midas"):
            return self._handle_portfolio_command(args, raw_text=text), self.portfolio_menu_keyboard()
        if cmd in ("qvm", "rank", "faktör", "faktor"):
            return self._handle_qvm_command(args), None
        if cmd in ("kripto", "crypto", "coin"):
            return self._handle_crypto_command(args, today=today)
        if cmd in ("hisse", "stock", "detay"):
            return self.handle_stock_command(args, today=today)
        if cmd in ("karne", "scorecard"):
            return self._handle_scorecard_command(), self.main_menu_keyboard()
        if cmd in ("tarihler", "dates", "gunler", "günler"):
            msg, top_dates = self.format_dates_list()
            kb = None
            if top_dates:
                kb = [
                    [{"text": f"📅 {d}", "callback_data": f"/rapor {d}"} for d in top_dates[i : i + 2]]
                    for i in range(0, len(top_dates), 2)
                ]
            return msg, kb
        if cmd in ("radar", "tarama", "firsatlar", "fırsatlar"):
            return self.format_equity_radar(args)
        if cmd in ("durum", "status", "ozet", "özet"):
            return self.format_system_status(), self.main_menu_keyboard()

        if not cmd_raw.startswith("/") and 1 <= len(parts) <= 2 and 2 <= len(text) <= 24:
            matches = self.search_symbols(text, limit=8)
            if len(matches) == 1:
                return self.format_stock_detail([matches[0].code], today=today), None
            if len(matches) > 1:
                lines = [f"🔎 '{text}' için şunları mı aradınız?", ""]
                for m in matches:
                    sc = f"{m.score}p" if m.score is not None else "-p"
                    lines.append(f"• {m.code} — {m.name} ({sc} · {SIGNAL_ICONS[m.signal]})")
                return "\n".join(lines), self._picker_keyboard(matches)
            return (
                f"❓ '{text}' için eşleşen hisse veya komut bulunamadı. Komut listesi için /yardim yazabilirsiniz.",
                self.main_menu_keyboard(),
            )

        return (
            f"❓ Bilinmeyen komut: /{cmd}\nKomut listesi için /yardim yazın veya aşağıdaki butonları kullanın.",
            self.main_menu_keyboard(),
        )

    def format_equity_radar(
        self,
        args: Sequence[str] = (),
    ) -> Tuple[str, Optional[List[List[Dict[str, str]]]]]:
        """Format latest Stage-1 BIST/ABD/EU equity radar summary for Telegram."""
        if not self.equity_radar_file.exists():
            return (
                "📡 1. Aşama Hisse Radarı henüz çalışmadı.\n"
                "Gece 23:15 analizinde BIST + ABD + Avrupa evreni taranıp öne çıkanlar buraya kaydedilir."
            ), self.main_menu_keyboard()

        try:
            data = json.loads(self.equity_radar_file.read_text(encoding="utf-8"))
        except Exception as exc:
            return f"⚠️ Radar verisi okunamadı: {exc}", self.main_menu_keyboard()

        markets = data.get("markets") or {}
        if not markets:
            return "📡 Radar dosyası boş; bir sonraki taramayı bekleyin.", self.main_menu_keyboard()

        raw_filter = (args[0].strip().lower() if args else "")
        ipo_only = raw_filter in ("ipo", "yeni", "halkaarz")
        mkt_filter = MARKET_ALIASES.get(raw_filter, "ALL") if raw_filter and not ipo_only else "ALL"

        updated_at = str(data.get("updated_at") or "-")
        promoted = list(data.get("promoted_new_codes") or [])
        base_cnt = int(data.get("base_count") or 0)
        merged_total = int(data.get("merged_total") or 0)

        lines = [
            f"📡 Çok-Pazarlı 1. Aşama Hisse Radarı ({updated_at})",
            f"Çekirdek: {base_cnt} · Toplam Analiz Havuzu: {merged_total} (+{len(promoted)} yeni aday)",
        ]
        if promoted:
            lines.append("🚀 AI Analize Terfi Edenler: " + ", ".join(promoted[:16]))
        lines.append("")

        top_buttons: List[Dict[str, str]] = []
        seen_btns: set[str] = set()
        order = ("BIST", "ABD", "EU")
        for key in order:
            if mkt_filter != "ALL" and key != mkt_filter:
                continue
            block = markets.get(key)
            if not block:
                continue
            label = MARKET_LABELS.get(key, key)
            u_cnt = int(block.get("universe_count") or 0)
            e_cnt = int(block.get("evaluated_count") or 0)
            cands = list(block.get("candidates") or [])
            if ipo_only:
                cands = [c for c in cands if c.get("is_recent_ipo")]
            lines.append(f"{label} (evren: {u_cnt}, veri: {e_cnt}, seçilen: {len(cands)})")
            if not cands:
                lines.append("• Kriterlere uyan aday yok.")
            else:
                for c in cands[:6]:
                    code = str(c.get("stock_code") or "").upper()
                    score = c.get("score")
                    sc_txt = f"{float(score):.0f}p" if score is not None else "-p"
                    close_val = c.get("close")
                    px_txt = f" | {close_val}" if close_val is not None else ""
                    reasons = ", ".join(list(c.get("reasons") or [])[:3])
                    reason_txt = f" — {reasons}" if reasons else ""
                    lines.append(f"• {code} ({sc_txt}{px_txt}){reason_txt}")
                    if code and code not in seen_btns and len(top_buttons) < 6:
                        seen_btns.add(code)
                        top_buttons.append({"text": f"🔎 {code}", "callback_data": f"/hisse {code}"})
            lines.append("")

        kb = [top_buttons[i : i + 3] for i in range(0, len(top_buttons), 3)] if top_buttons else self.main_menu_keyboard()
        return "\n".join(lines).strip(), kb

    def _handle_qvm_command(self, args: Sequence[str]) -> str:
        from src.services.qvm_ranker import QvmRanker

        mkt = args[0] if args else "ALL"
        return QvmRanker(db_path=str(self.db_path)).format_qvm_report(market=mkt, limit=12)

    @staticmethod
    def crypto_menu_keyboard() -> List[List[Dict[str, str]]]:
        return [
            [
                {"text": "🪙 100+ Özet", "callback_data": "/kripto"},
                {"text": "📡 Kripto Radar", "callback_data": "/kripto sinyaller"},
                {"text": "🔄 Canlı Tara", "callback_data": "/kripto tara"},
            ],
            [
                {"text": "₿ BTC", "callback_data": "/kripto BTC"},
                {"text": "Ξ ETH", "callback_data": "/kripto ETH"},
                {"text": "◎ SOL", "callback_data": "/kripto SOL"},
                {"text": "💼 Portföy", "callback_data": "/portfoy"},
            ],
        ]

    def _handle_crypto_command(
        self,
        args: Sequence[str],
        *,
        today: Optional[date] = None,
    ) -> Tuple[str, Optional[List[List[Dict[str, str]]]]]:
        from src.services.crypto_signal_service import CryptoSignalService
        from src.services.midas_portfolio_service import MidasPortfolioService, _parse_tr_or_us_number

        kb = self.crypto_menu_keyboard()
        c_svc = CryptoSignalService(db_path=str(self.db_path))

        if not args:
            report = c_svc.load_saved_scan()
            if report is None:
                report = c_svc.scan_universe(limit=100, save_to_db=True)
            if not report.assets:
                return "⚠️ Kripto verisi şu an alınamadı; biraz sonra /kripto tara ile tekrar deneyin.", kb
            return c_svc.format_overview_report(report), kb

        sub = args[0].strip().lower()
        rest = list(args[1:])

        # Kripto portfolio subcommands: /kripto al|sat|ayarla|sil ...
        if sub in ("al", "buy", "sat", "sell", "ayarla", "set", "guncelle", "güncelle", "sync", "sil", "kaldir", "kaldır", "delete"):
            m_svc = MidasPortfolioService(db_path=str(self.db_path), report_service=self)
            if sub in ("sil", "kaldir", "kaldır", "delete"):
                if not rest:
                    return "Kullanım: /kripto sil BTC", kb
                res = m_svc.sync_position(raw_symbol=rest[0], quantity=0.0, avg_cost=0.0, market_hint="CRYPTO")
                return f"🗑️ {res['symbol']} kripto portföyünden çıkarıldı.\n\n" + m_svc.format_portfolio_report(), kb
            if len(rest) < 3:
                return f"Kullanım: /kripto {sub} COIN ADET FİYAT\nÖrnek: /kripto {sub} BTC 0.05 62000", kb
            qty = _parse_tr_or_us_number(rest[1])
            px = _parse_tr_or_us_number(rest[2])
            if qty is None or qty < 0 or (qty > 0 and (px is None or px <= 0)):
                return "⚠️ Geçerli adet ve USD fiyat girin.", kb
            if sub in ("al", "buy", "sat", "sell"):
                if qty <= 0:
                    return "⚠️ Adet 0'dan büyük olmalıdır.", kb
                side = "buy" if sub in ("al", "buy") else "sell"
                res = m_svc.record_quick_trade(side=side, raw_symbol=rest[0], quantity=qty, price=px or 0.0, market_hint="CRYPTO")
                self._record_portfolio_touch(source="telegram_crypto_cmd")
                icon = "🟢 Alış" if side == "buy" else "🔴 Satış"
                return (
                    f"✅ {icon} kaydedildi: {res['symbol']} · {qty:g} adet @ ${px:g}\n\n"
                    + m_svc.format_portfolio_report()
                ), kb
            res = m_svc.sync_position(raw_symbol=rest[0], quantity=qty, avg_cost=px or 0.0, market_hint="CRYPTO")
            self._record_portfolio_touch(source="telegram_crypto_cmd")
            return (
                f"✅ Kripto pozisyonu eşitlendi: {res['symbol']} → {res['quantity']:g} adet @ ${res['avg_cost']:g}\n\n"
                + m_svc.format_portfolio_report()
            ), kb

        if sub in ("tara", "scan", "yenile", "refresh"):
            report = c_svc.scan_universe(limit=100, save_to_db=True, force_refresh=True)
            if not report.assets:
                return "⚠️ Canlı 100-coin taraması şu an veri döndüremedi.", kb
            return c_svc.format_overview_report(report), kb

        if sub in ("sinyaller", "sinyal", "signals", "firsatlar", "fırsatlar"):
            explicit_date = parse_date_arg(rest[0], today=today) if rest else None
            report = c_svc.load_saved_scan(scan_date=explicit_date)
            if report is None and explicit_date is None:
                report = c_svc.scan_universe(limit=100, save_to_db=True)
            if report is None or not report.assets:
                return f"📭 {explicit_date or 'Bugün'} için kayıtlı kripto taraması bulunamadı. /kripto tara ile başlatabilirsiniz.", kb
            return c_svc.format_signals_report(report), kb

        if sub in ("tarih", "date"):
            dt = parse_date_arg(rest[0], today=today) if rest else None
            if not dt:
                return "Kullanım: /kripto tarih YYYY-MM-DD (veya /kripto dün)", kb
            report = c_svc.load_saved_scan(scan_date=dt)
            if report is None:
                return f"📭 {dt} tarihinde kayıtlı kripto taraması yok.", kb
            return c_svc.format_overview_report(report), kb

        parsed_dt = parse_date_arg(args[0], today=today)
        if parsed_dt:
            report = c_svc.load_saved_scan(scan_date=parsed_dt)
            if report is None:
                return f"📭 {parsed_dt} tarihinde kayıtlı kripto taraması yok.", kb
            return c_svc.format_overview_report(report), kb

        # Otherwise treat first argument as ANY Binance USDT crypto symbol (BTC, SOL, PEPE, ...)
        analysis, macro, btc_regime = c_svc.analyze_single_coin(args[0])
        if analysis is None:
            return (
                f"📭 '{args[0].upper()}' için Binance USDT paritesi bulunamadı.\n"
                "Örnekler: /kripto BTC · /kripto SOL · /kripto PEPE · /kripto sinyaller"
            ), kb
        return c_svc.format_single_coin_report(analysis, macro, btc_regime), kb

    def _watch_state_path(self) -> Path:
        return self.db_path.parent / "midas_watch_state.json"

    def _record_portfolio_touch(
        self,
        *,
        cash: Optional[Dict[str, float]] = None,
        source: str = "telegram",
    ) -> Optional[Dict[str, Any]]:
        try:
            from src.services.midas_gist_bridge import record_manual_portfolio_update

            return record_manual_portfolio_update(
                cash=cash,
                source=source,
                state_path=self._watch_state_path(),
            )
        except Exception:
            return None

    def _handle_tut_command(self) -> str:
        from src.services.midas_portfolio_service import MidasPortfolioService

        return MidasPortfolioService(db_path=str(self.db_path), report_service=self).format_tut_report()

    @staticmethod
    def _handle_scorecard_command() -> str:
        from src.services.signal_scorecard import build_signal_scorecard, format_signal_scorecard

        try:
            return format_signal_scorecard(build_signal_scorecard())
        except Exception as exc:
            logging.getLogger(__name__).warning("Sinyal karnesi hazırlanamadı: %s", exc)
            return f"⚠️ Sinyal karnesi hazırlanamadı: {exc}"

    def _handle_portfolio_command(self, args: Sequence[str], *, raw_text: str = "") -> str:
        from src.services.midas_gist_bridge import format_hourly_portfolio_update, sync_midas_from_gist
        from src.services.midas_portfolio_service import (
            MidasPortfolioService,
            _parse_tr_or_us_number,
            normalize_midas_symbol,
            parse_trade_quantity,
        )
        from src.services.midas_telegram_parser import _extract_cash_line, parse_bulk_portfolio_text

        svc = MidasPortfolioService(db_path=str(self.db_path), report_service=self)
        if not args:
            return svc.format_portfolio_report()

        sub = args[0].strip().lower()
        rest = list(args[1:])
        if sub in ("al", "buy", "sat", "sell"):
            if len(rest) < 3:
                return f"Kullanım: /portfoy {sub} SEMBOL ADET FİYAT\nÖrnek: /portfoy {sub} THYAO 50 312.50"
            qty = parse_trade_quantity(rest[1], normalize_midas_symbol(rest[0])[1])
            px = _parse_tr_or_us_number(rest[2])
            if not qty or qty <= 0 or not px or px <= 0:
                return "⚠️ Adet ve fiyat 0'dan büyük sayı olmalıdır."
            side = "buy" if sub in ("al", "buy") else "sell"
            try:
                res = svc.record_quick_trade(side=side, raw_symbol=rest[0], quantity=qty, price=px)
                self._record_portfolio_touch(source="telegram_cmd")
                icon = "🟢 Alış" if side == "buy" else "🔴 Satış"
                return (
                    f"✅ {icon} kaydedildi: {res['symbol']} · {qty:g} adet @ {px:g} {res['currency']}\n\n"
                    + svc.format_portfolio_report()
                )
            except Exception as exc:
                return f"⚠️ İşlem kaydedilemedi: {exc}"

        if sub in ("ayarla", "set", "guncelle", "güncelle", "sync"):
            if len(rest) < 3:
                return "Kullanım: /portfoy ayarla SEMBOL ADET ORTALAMA_MALİYET\nÖrnek: /portfoy ayarla THYAO 100 295.50"
            qty = parse_trade_quantity(rest[1], normalize_midas_symbol(rest[0])[1])
            avg = _parse_tr_or_us_number(rest[2])
            if qty is None or qty < 0 or (qty > 0 and (avg is None or avg <= 0)):
                return "⚠️ Geçerli adet ve ortalama maliyet girin."
            res = svc.sync_position(raw_symbol=rest[0], quantity=qty, avg_cost=avg or 0.0)
            self._record_portfolio_touch(source="telegram_cmd")
            return (
                f"✅ Midas pozisyonu eşitlendi: {res['symbol']} → {res['quantity']:g} adet @ {res['avg_cost']:g} {res['currency']}\n\n"
                + svc.format_portfolio_report()
            )

        if sub in ("sil", "kaldir", "kaldır", "delete", "remove"):
            if not rest:
                return "Kullanım: /portfoy sil SEMBOL"
            res = svc.sync_position(raw_symbol=rest[0], quantity=0.0, avg_cost=0.0)
            self._record_portfolio_touch(source="telegram_cmd")
            return f"🗑️ {res['symbol']} Midas portföyünden çıkarıldı.\n\n" + svc.format_portfolio_report()

        if sub in ("toplu", "bulk", "yukle", "yükle"):
            body = re.sub(
                r"^\s*/?(?:portfoy|portföy|portfolio|midas)(?:@\S+)?\s+(?:toplu|bulk|yukle|yükle)\b",
                "",
                raw_text or "",
                count=1,
                flags=re.IGNORECASE,
            )
            first_line, sep, rest_lines = body.partition("\n")
            first_tokens = first_line.strip().split()
            replace_flag = False
            if first_tokens and first_tokens[0].lower() in ("sifirla", "sıfırla", "replace", "temizle"):
                replace_flag = True
                first_line = " ".join(first_tokens[1:])
            clean_body = f"{first_line}{sep}{rest_lines}".strip()
            if not clean_body:
                return (
                    "📥 Portföyü Yükle (tek seferlik)\n\n"
                    "En kolayı: Midas'taki portföy ekranının görüntüsünü bu sohbete gönderin. "
                    "Okuduğum listeyi önce size gösteririm, onaylamadan kaydetmem.\n\n"
                    "Elle yazmak isterseniz (hisse, adet, ortalama maliyet):\n\n"
                    "/portfoy toplu\n"
                    "THYAO 100 295,50\n"
                    "ASELS 200 68,20\n"
                    "NVDA 5 135.20\n"
                    "BTC 0.05 62000\n"
                    "nakit 15000 TL\n"
                    "nakit 450 USD\n\n"
                    "💡 Eski pozisyonları silip yalnızca bu listeyi bırakmak için ilk satırı `/portfoy toplu sifirla` yazın.\n"
                    "💡 Midas PDF ekstresi de gönderebilirsiniz."
                )

            try:
                parsed = parse_bulk_portfolio_text(clean_body, replace_all=replace_flag)
            except Exception as exc:
                return f"⚠️ Toplu portföy metni ayrıştırılamadı: {exc}"

            if not parsed.snapshots and not parsed.cash:
                warn_txt = ("\n⚠️ " + "; ".join(parsed.warnings[:4])) if parsed.warnings else ""
                return (
                    "❌ Geçerli pozisyon veya nakit satırı bulunamadı."
                    + warn_txt
                    + "\nÖrnek:\n/portfoy toplu\nTHYAO 100 295,50\nNVDA 5 135.20"
                )

            existing_before = svc.get_held_positions()
            updated = 0
            synced_symbols: set[str] = set()
            synced_markets: set[str] = set()
            for snap in parsed.snapshots:
                res = svc.sync_position(
                    raw_symbol=snap.symbol,
                    quantity=snap.quantity,
                    avg_cost=snap.avg_cost,
                    market_hint=snap.market,
                )
                updated += 1
                synced_markets.add(res["market"])
                if snap.quantity > 0:
                    synced_symbols.add(res["symbol"].upper())

            removed = 0
            if parsed.replace_all and parsed.snapshots:
                for existing in existing_before:
                    if not replace_flag and existing.market not in synced_markets:
                        continue
                    if existing.symbol.upper() not in synced_symbols:
                        svc.sync_position(
                            raw_symbol=existing.symbol,
                            quantity=0.0,
                            avg_cost=0.0,
                            market_hint=existing.market,
                        )
                        removed += 1

            self._record_portfolio_touch(cash=parsed.cash or None, source="telegram_bulk")
            summary_parts = [f"{updated} pozisyon işlendi"]
            if removed:
                summary_parts.append(f"{removed} eski pozisyon kapatıldı")
            if parsed.cash:
                cash_str = ", ".join(f"{amt:,.2f} {curr}" for curr, amt in sorted(parsed.cash.items()))
                summary_parts.append(f"nakit: {cash_str}")
            header = "✅ Toplu portföy güncellendi (" + ", ".join(summary_parts) + ")."
            if parsed.warnings:
                header += "\n⚠️ Atlanan satırlar: " + "; ".join(parsed.warnings[:4])
            return f"{header}\n\n{svc.format_portfolio_report()}"

        if sub in ("nakit", "cash", "bakiye"):
            if not rest:
                return (
                    "💵 Kullanım: /portfoy nakit [TRY|USD|EUR] TUTAR\n"
                    "Örnekler:\n• /portfoy nakit 15000 TL\n• /portfoy nakit USD 450"
                )
            hit = _extract_cash_line("nakit " + " ".join(rest))
            if hit is None:
                return "⚠️ Geçerli bir nakit tutarı girin. Örnek: `/portfoy nakit 15000 TL` veya `/portfoy nakit USD 450`"
            curr, amt = hit
            state = self._record_portfolio_touch(cash={curr: amt}, source="telegram_cash") or {}
            cash_map = state.get("last_cash") if isinstance(state.get("last_cash"), dict) else {curr: amt}
            balances = " · ".join(f"{float(v):,.2f} {k}" for k, v in sorted(cash_map.items()))
            return f"💵 Nakit bakiyesi güncellendi: {amt:,.2f} {curr}\nKayıtlı Nakit: {balances}"

        if sub in ("canli", "canlı", "anlik", "anlık", "live", "ozet", "özet"):
            digest = format_hourly_portfolio_update(svc, state_path=self._watch_state_path())
            if not digest:
                return (
                    "💼 Portföyünüzde henüz kayıtlı pozisyon yok.\n"
                    "Başlamak için `/portfoy yardim` yazabilir veya Midas ekran görüntüsü gönderebilirsiniz."
                )
            return digest

        if sub in ("yardim", "yardım", "nasil", "nasıl", "help"):
            return "\n".join(
                [
                    "💼 Midas Portföy Yönetimi — Hızlı Rehber (Köprüsüz)",
                    "",
                    "1️⃣ İlk Yükleme (Tek Seferlik):",
                    "• 📸 Midas Portföy ekran görüntüsünü fotoğraf olarak gönderin",
                    "• 📄 Midas PDF / CSV hesap ekstresi gönderin",
                    "• 📋 Tek mesajla yapıştırın (`/portfoy toplu` şablonu için yazın)",
                    "",
                    "2️⃣ Alış / Satış Bildirme (Slashsız, Onay Butonlu):",
                    "• 🟢 Aldım veya 🔴 Sattım butonuna basın, soruları yanıtlayın",
                    "• Ya da tek cümle yazın; eksik bilgiyi sorarım: `THYAO 50 sattım`",
                    "• `THYAO 50 adet 312,50 aldım`",
                    "• `NVDA 3 adet 142 sattım`",
                    "• `ASELS tamamen sattım`",
                    "• `elimde 100 THYAO 295 maliyet`",
                    "• `nakit 15000 TL`  |  `nakit 450 USD`",
                    "",
                    "3️⃣ Anlık Takip Komutları:",
                    "• `/portfoy` — Özet tablo & aksiyonlar",
                    "• `/portfoy canli` — Canlı fiyatlarla anlık K/Z & stoplar",
                    "• `/portfoy saatler` — Hafta içi 09:00–23:00 rastgele bildirim dakikaları",
                    "• `/tut` — TUT (HOLD) & iz süren stop seviyeleri",
                ]
            )

        if sub in ("gist", "senkron", "sync_gist", "atlas"):
            try:
                res = sync_midas_from_gist(
                    db_path=str(self.db_path),
                    state_path=self._watch_state_path(),
                    force=True,
                )
            except Exception as exc:
                return f"⚠️ GitHub Gist senkronizasyonu başarısız: {exc}"
            st = res.get("status")
            if st == "unconfigured":
                return (
                    "⚠️ Özel GitHub Gist köprüsü henüz yapılandırılmadı.\n"
                    "Köprü kurmadan devam etmek için `/portfoy toplu`, Midas ekran görüntüsü veya "
                    "`THYAO 50 adet 312,50 aldım` gibi doğrudan Telegram mesajlarını kullanabilirsiniz."
                )
            if st == "skipped_empty_payload":
                return "⚠️ Gist içindeki pozisyon listesi boş olduğu için mevcut portföy korundu."
            header = (
                f"✅ Midas Gist senkronize edildi "
                f"({res.get('updated', 0)} güncellendi, {res.get('removed', 0)} çıkarıldı)."
            )
            if res.get("warnings"):
                header += "\n⚠️ Uyarılar: " + "; ".join(str(w) for w in res["warnings"][:3])
            return f"{header}\n\n{svc.format_portfolio_report()}"

        if sub in ("saatler", "takvim", "schedule", "saat"):
            from src.services.automation_service import AutomationService, REPO_ROOT

            auto_svc = AutomationService(root=REPO_ROOT)
            slots = auto_svc.get_today_jitter_slots("midas_portfolio_watch")
            st_line = auto_svc.next_run_text("midas_portfolio_watch")
            return (
                "🕒 Bugünkü Rastgele Küsuratlı Midas Bildirim Saatleri\n\n"
                + ("• " + ", ".join(slots) if slots else "• Slot yok")
                + f"\n\nDurum: {st_line}"
            )

        return "Kullanım: /portfoy [al|sat|ayarla|sil|toplu|nakit|canli|saatler|yardim]"

    @staticmethod
    def portfolio_menu_keyboard() -> List[List[Dict[str, str]]]:
        return [
            [
                {"text": "🟢 Aldım", "callback_data": "/aldim"},
                {"text": "🔴 Sattım", "callback_data": "/sattim"},
            ],
            [
                {"text": "🔄 Canlı K/Z", "callback_data": "/portfoy canli"},
                {"text": "🔵 TUT & Stoplar", "callback_data": "/tut"},
            ],
            [
                {"text": "📥 Portföyü Yükle", "callback_data": "/portfoy toplu"},
                {"text": "❔ Nasıl Kullanılır", "callback_data": "/portfoy yardim"},
            ],
            [
                {"text": "📊 Son Rapor", "callback_data": "/rapor"},
                {"text": "🪙 Kripto (100+)", "callback_data": "/kripto"},
            ],
        ]

    @staticmethod
    def main_menu_keyboard() -> List[List[Dict[str, str]]]:
        return [
            [
                {"text": "🟢 Aldım", "callback_data": "/aldim"},
                {"text": "🔴 Sattım", "callback_data": "/sattim"},
            ],
            [
                {"text": "📊 Son Rapor", "callback_data": "/rapor"},
                {"text": "📅 Tarihler", "callback_data": "/tarihler"},
                {"text": "💼 Portföyüm", "callback_data": "/portfoy"},
            ],
            [
                {"text": "🟢 AL", "callback_data": "/al"},
                {"text": "🔵 TUT", "callback_data": "/tut"},
                {"text": "🟡 İZLE", "callback_data": "/izle"},
                {"text": "🔴 SAT", "callback_data": "/sat"},
            ],
            [
                {"text": "🇹🇷 BIST", "callback_data": "/borsa bist"},
                {"text": "🇺🇸 ABD", "callback_data": "/borsa abd"},
                {"text": "🪙 Kripto (100+)", "callback_data": "/kripto"},
            ],
            [
                {"text": "🏆 QVM", "callback_data": "/qvm"},
                {"text": "📡 Hisse Radarı", "callback_data": "/radar"},
                {"text": "📋 Karne", "callback_data": "/karne"},
                {"text": "🖥️ Durum", "callback_data": "/durum"},
            ],
        ]
