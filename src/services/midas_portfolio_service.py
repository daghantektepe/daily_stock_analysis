# -*- coding: utf-8 -*-
"""
Midas portfolio integration, statement/screenshot parsing, and position-aware TUT engine.

Supports:
- Dual Midas accounts in SQLite PortfolioService: Midas BIST (TRY) & Midas ABD (USD)
- Quick trade / position sync commands (/portfoy al|sat|ayarla|sil)
- Midas PDF statement text parsing (via pypdf) + CSV/XLSX delegation (PortfolioImportService)
- Midas Atlas / Mobile screenshot parsing via multimodal Gemini Vision (with user confirmation)
- Position-aware decision resolver separating TUT (HOLD, held stock) from IZLE (WATCH, not held)
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from data_provider.base import normalize_stock_code
from src.config import get_config
from src.repositories.portfolio_repo import PortfolioRepository
from src.services.crypto_signal_service import UNPROVEN_SIGNAL_NOTE, _signal_emoji
from src.services.portfolio_import_service import PortfolioImportService
from src.services.portfolio_service import OPENING_POSITION_NOTE, PortfolioConflictError, PortfolioService
from src.services.telegram_report_service import (
    AnalysisRow,
    MARKET_LABELS,
    TelegramReportService,
    classify_market,
)

logger = logging.getLogger(__name__)

MIDAS_BIST_BROKER = "midas_bist"
MIDAS_US_BROKER = "midas_us"
MIDAS_CRYPTO_BROKER = "midas_crypto"

KNOWN_CRYPTO_BASES = frozenset({
    "BTC", "ETH", "SOL", "BNB", "XRP", "AVAX", "LINK", "SUI", "ADA", "DOGE",
    "DOT", "LTC", "TRX", "TON", "SHIB", "PEPE", "ARB", "OP", "NEAR", "APT",
    "ATOM", "UNI", "AAVE", "XLM", "HBAR", "FIL", "ICP", "INJ", "SEI", "FET",
    "RENDER", "WIF", "BONK", "FLOKI", "TAO", "ALGO", "VET", "SAND", "MANA",
    "POL", "MATIC", "BCH", "ETC", "KAS", "TIA", "JUP", "ENA", "ONDO", "PENDLE",
    "CRV", "LDO", "MKR", "RUNE", "STX", "IMX", "GALA", "AXS", "CHZ", "ENS",
})

KNOWN_BIST_ROOTS = frozenset({
    "THYAO", "PGSUS", "ASELS", "FROTO", "TOASO", "SISE", "EREGL", "ENKAI",
    "AKBNK", "GARAN", "ISCTR", "YKBNK", "KCHOL", "SAHOL", "TUPRS", "BIMAS",
    "MGROS", "TCELL", "TTKOM", "PETKM", "ARCLK", "VESTL", "KOZAL", "KOZAA",
    "HEKTS", "SASA", "EKGYO", "HALKB", "VAKBN", "DOAS", "OTKAR", "ULKER",
    "AEFES", "CCOLA", "GUBRF", "KRDMD", "TAVHL", "TTRAK", "TKFEN", "MAVI",
    "OYAKC", "CIMSA", "AKSEN", "ASTOR", "KONTR", "MIATK", "EUPWR", "GESAN",
    "ALARK", "BRSAN", "DOHOL", "ODAS", "SMRTG", "CWENE", "ENERY", "TABGD",
})


@dataclass
class HeldPosition:
    account_id: int
    account_name: str
    broker: str
    symbol: str
    market: str
    currency: str
    quantity: float
    avg_cost: float
    current_price: Optional[float] = None
    market_value: Optional[float] = None
    unrealized_pnl: Optional[float] = None
    unrealized_pnl_pct: Optional[float] = None
    weight_pct: float = 0.0


@dataclass
class PositionDecision:
    action_code: str      # EKLE | TUT | AZALT | SAT | AL | IZLE | UZAK_DUR | VERI_YOK
    action_label: str     # 🟢 EKLE | 🔵 TUT | 🟠 AZALT | 🔴 SAT ...
    reason: str
    trailing_stop: Optional[float] = None
    score: Optional[int] = None


@dataclass
class ParsedPositionSnapshot:
    symbol: str
    market: str           # BIST | ABD | EU
    currency: str         # TRY | USD | EUR
    quantity: float
    avg_cost: float


@dataclass
class ParsedTradeRow:
    trade_date: date
    symbol: str
    market: str
    currency: str
    side: str             # buy | sell
    quantity: float
    price: float
    fee: float = 0.0
    trade_uid: Optional[str] = None


@lru_cache(maxsize=1)
def _bist_roots() -> frozenset:
    """All listed BIST share codes (3-letter codes are bank debt issuers and clash with US tickers)."""
    from src.services.bist_screener import load_bist_universe

    listed = (row["symbol"].split(".", 1)[0] for row in load_bist_universe())
    return KNOWN_BIST_ROOTS | {root for root in listed if len(root) >= 4}


def normalize_midas_symbol(raw_symbol: str, *, market_hint: Optional[str] = None) -> Tuple[str, str, str]:
    """Normalize a user/PDF/screenshot symbol into (canonical_symbol, market_bucket, currency)."""
    sym = (raw_symbol or "").strip().upper().replace(" ", "")
    hint = (market_hint or "").strip().upper()
    if (
        hint in {"CRYPTO", "KRIPTO", "USDT"}
        or sym.endswith(("-USD", "USDT", "/USDT", "/USD"))
        or ("." not in sym and sym in KNOWN_CRYPTO_BASES and hint not in {"BIST", "TR", "TRY", "ABD", "US"})
    ):
        base = sym.replace("/", "").replace("-", "")
        for sfx in ("USDT", "USD"):
            if base.endswith(sfx) and len(base) > len(sfx):
                base = base[: -len(sfx)]
                break
        return f"{base}-USD", "CRYPTO", "USD"
    if sym.endswith(".IS"):
        return sym, "BIST", "TRY"
    if hint in {"BIST", "TR", "TRY"} and "." not in sym:
        return f"{sym}.IS", "BIST", "TRY"
    if "." not in sym and hint not in {"ABD", "US", "USD", "EU"} and sym in _bist_roots():
        return f"{sym}.IS", "BIST", "TRY"
    bucket = classify_market(sym)
    if bucket == "BIST":
        return (sym if sym.endswith(".IS") else f"{sym}.IS"), "BIST", "TRY"
    if bucket == "EU":
        return sym, "EU", "EUR"
    return sym, "ABD", "USD"


def _parse_tr_or_us_number(raw: str) -> Optional[float]:
    text = (raw or "").strip()
    if not text:
        return None
    text = re.sub(r"[^\d.,-]", "", text)
    if not text or text in {"-", ".", ","}:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        after = text.split(",")[-1]
        text = text.replace(",", ".") if len(after) <= 4 else text.replace(",", "")
    try:
        val = float(text)
        return val if val == val else None
    except ValueError:
        return None


def parse_trade_quantity(raw: str, market: str) -> Optional[float]:
    """Parse a share count; BIST trades whole shares, so ``1.000`` / ``1,000`` mean one thousand there."""
    text = (raw or "").strip()
    if market == "BIST" and re.fullmatch(r"[1-9]\d{0,2}(?:[.,]\d{3})+", text):
        text = re.sub(r"[.,]", "", text)
    return _parse_tr_or_us_number(text)


def compute_trailing_stop(
    *,
    current_price: Optional[float],
    atr_14: Optional[float] = None,
    ma20: Optional[float] = None,
    recent_high_20d: Optional[float] = None,
    fallback_stop: Optional[float] = None,
) -> Optional[float]:
    """Compute a sensible ATR/Chandelier or MA20 trailing stop below current price."""
    if current_price is None or current_price <= 0:
        return fallback_stop
    candidates: List[float] = []
    if atr_14 is not None and atr_14 > 0:
        anchor = recent_high_20d if (recent_high_20d and recent_high_20d >= current_price) else current_price
        chandelier = anchor - 2.5 * atr_14
        if 0 < chandelier < current_price * 0.985:
            candidates.append(chandelier)
        simple_atr = current_price - 2.0 * atr_14
        if 0 < simple_atr < current_price * 0.985:
            candidates.append(simple_atr)
    if ma20 is not None and 0 < ma20 * 0.985 < current_price * 0.99:
        candidates.append(ma20 * 0.985)
    if fallback_stop is not None and 0 < fallback_stop < current_price * 0.995:
        candidates.append(fallback_stop)
    if not candidates:
        return round(current_price * 0.92, 2)
    return round(max(candidates), 2)


def resolve_position_decision(
    *,
    held: Optional[HeldPosition],
    analysis: Optional[AnalysisRow],
    atr_14: Optional[float] = None,
    ma20: Optional[float] = None,
    recent_high_20d: Optional[float] = None,
    account_position_count: int = 3,
) -> PositionDecision:
    """
    Position-aware decision engine separating TUT (HOLD) from IZLE (WATCH).

    Applies No-Trade Zone hysteresis:
    - Held stocks stay in 🔵 TUT while score is 45-64 (or trend/stop intact),
      instead of being collapsed into 🟡 İZLE.
    - Concentration guard prevents 🟢 EKLE when single-stock weight >= 25%.
    """
    score = analysis.score if analysis is not None else None
    raw_signal = analysis.signal if analysis is not None else "IZLE"
    current_price = held.current_price if (held and held.current_price) else None

    fallback_stop = None
    if analysis and analysis.stop_loss:
        fallback_stop = _parse_tr_or_us_number(analysis.stop_loss)
    trailing_stop = compute_trailing_stop(
        current_price=current_price,
        atr_14=atr_14,
        ma20=ma20,
        recent_high_20d=recent_high_20d,
        fallback_stop=fallback_stop,
    )

    if held is None or held.quantity <= 0:
        if raw_signal == "AL" or (score is not None and score >= 65):
            return PositionDecision("AL", "🟢 AL", "Yeni giriş kurulumu olumlu", trailing_stop, score)
        if raw_signal == "SAT" or (score is not None and score < 40):
            return PositionDecision("UZAK_DUR", "⚪ UZAK DUR", "Zayıf teknik yapı / risk yüksek", trailing_stop, score)
        return PositionDecision("IZLE", "🟡 İZLE", "Giriş için geri çekilme veya hacimli kırılım bekle", trailing_stop, score)

    if analysis is None and atr_14 is None and ma20 is None:
        # Freshly imported: the "current price" is only the cost, so no trend claim is possible yet.
        return PositionDecision(
            "VERI_YOK",
            "⚪ VERİ BEKLENİYOR",
            "Henüz fiyat ve analiz kaydı yok; K/Z ve öneri sonraki gece analizinden sonra gelir",
        )

    below_stop = (
        current_price is not None
        and trailing_stop is not None
        and current_price < trailing_stop
    )
    weight = held.weight_pct

    if (score is not None and score < 25) or (raw_signal == "SAT" and below_stop):
        return PositionDecision(
            "SAT",
            "🔴 SAT",
            "Ana destek/stop kırıldı veya puan kritik eşiğin (<25) altında",
            trailing_stop,
            score,
        )
    if (score is not None and score < 45) or raw_signal == "SAT":
        return PositionDecision(
            "AZALT",
            "🟠 AZALT",
            "Momentum zayıfladı; kademeli kâr al / risk düşür",
            trailing_stop,
            score,
        )
    if account_position_count >= 3 and weight >= 35.0 and (score is None or score < 65):
        return PositionDecision(
            "AZALT",
            "🟠 AZALT",
            f"Tek hisse yoğunlaşması yüksek (%{weight:.1f} >= %35); ağırlık dengele",
            trailing_stop,
            score,
        )
    if raw_signal == "AL" and (score is None or score >= 65):
        if account_position_count >= 3 and weight >= 25.0:
            return PositionDecision(
                "TUT",
                "🔵 TUT",
                f"Sinyal güçlü ama portföy ağırlığı %{weight:.1f} (ekleme sınırı %25); kârı sür",
                trailing_stop,
                score,
            )
        return PositionDecision(
            "EKLE",
            "🟢 EKLE",
            "Trend + akış teyitli ve portföy ağırlığı müsait (kademeli ekleme)",
            trailing_stop,
            score,
        )

    return PositionDecision(
        "TUT",
        "🔵 TUT",
        "Trend/destek korunuyor; iz süren stop kırılmadıkça pozisyonu sürdür",
        trailing_stop,
        score,
    )


def crypto_position_decision(snapshot: Optional[Dict[str, Any]]) -> PositionDecision:
    """BTC/ETH follow the 5-SMA rule saved by the crypto scan; other coins have no validated rule (radar)."""
    if not snapshot:
        return PositionDecision("RADAR", "📡 RADAR", "Kayıtlı kripto taraması yok: /kripto tara")
    if snapshot.get("trend_target_pct") is not None:
        code = snapshot["decision_code"]
        return PositionDecision(
            code,
            _signal_emoji(code),
            f"5-SMA trend kuralı: hedef %{snapshot['trend_target_pct']} (önceki gün %{snapshot['trend_prev_target_pct']})",
            None,
            snapshot.get("score"),
        )
    return PositionDecision(
        "RADAR",
        "📡 RADAR",
        "Bu coin için doğrulanmış kural yok; skor ve stop yalnızca bilgi",
        snapshot.get("chandelier_stop"),
        snapshot.get("score"),
    )


def parse_midas_pdf_text(text: str) -> List[ParsedTradeRow]:
    """Parse Midas PDF statement text lines into trade rows (supports BIST & ABD)."""
    if not text:
        return []
    rows: List[ParsedTradeRow] = []
    line_re = re.compile(
        r"(?P<dt>\d{2}[./-]\d{2}[./-]\d{4}|\d{4}[./-]\d{2}[./-]\d{2})\s+"
        r"(?:(?:\d{2}:\d{2}(?::\d{2})?)\s+)?"
        r"(?P<sym>[A-Z0-9]{1,8}(?:\.IS)?)\s+"
        r"(?P<side>Alış|Alis|ALIS|ALIŞ|Satış|Satis|SATIS|SATIŞ|Buy|BUY|Sell|SELL)\s+"
        r"(?P<qty>[\d.,]+)\s+"
        r"(?P<price>[\d.,]+)",
        re.IGNORECASE,
    )
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        m = line_re.search(line)
        if not m:
            continue
        dt_str = m.group("dt")
        parsed_dt: Optional[date] = None
        for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
            try:
                parsed_dt = datetime.strptime(dt_str, fmt).date()
                break
            except ValueError:
                continue
        if parsed_dt is None:
            continue
        side_raw = m.group("side").lower()
        side = "buy" if side_raw in {"alış", "alis", "buy"} else "sell"
        qty = _parse_tr_or_us_number(m.group("qty"))
        price = _parse_tr_or_us_number(m.group("price"))
        if not qty or qty <= 0 or not price or price <= 0:
            continue
        market_hint = "TRY" if side_raw in {"alış", "alis", "satış", "satis"} and "USD" not in line.upper() else None
        if "USD" in line.upper() or "$" in line:
            market_hint = "USD"
        sym, market, currency = normalize_midas_symbol(m.group("sym"), market_hint=market_hint)
        uid_seed = f"{parsed_dt.isoformat()}|{sym}|{side}|{qty:.6f}|{price:.6f}"
        uid = "MPDF-" + hashlib.sha256(uid_seed.encode("utf-8")).hexdigest()[:12]
        rows.append(
            ParsedTradeRow(
                trade_date=parsed_dt,
                symbol=sym,
                market=market,
                currency=currency,
                side=side,
                quantity=qty,
                price=price,
                trade_uid=uid,
            )
        )
    return rows


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extract plain text from a PDF byte buffer using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("PDF okumak için 'pypdf' paketi kurulu değil (pip install pypdf).") from exc
    reader = PdfReader(io.BytesIO(pdf_bytes))
    parts = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    return "\n".join(parts)


_MIDAS_VISION_SYSTEM_PROMPT = (
    "You are a precision financial screenshot OCR parser for Turkish Midas "
    "(Midas Mobil, Midas Atlas, Midas Kripto) and crypto exchange (Binance, OKX, Bybit) "
    "portfolio tables. Always extract EVERY visible stock, ETF, or cryptocurrency holding row "
    "accurately without inventing values. Output ONLY a valid JSON array of objects using the "
    'exact schema [{"symbol":"THYAO","market":"BIST","currency":"TRY","quantity":50,"avg_cost":295.50}]. '
    "Rules: (1) No markdown code fences or prose commentary; (2) Use 'BIST'/'TRY' for Turkish equities (TL/TRY), "
    "'ABD'/'USD' for US equities ($), and 'CRYPTO'/'USD' for cryptocurrencies (BTC, ETH, SOL, etc.); "
    "(3) Parse Turkish formatted numbers carefully (e.g. '1.250,50' -> 1250.50); "
    "(4) If avg_cost is missing, use current unit price or total_value/quantity; "
    "(5) Ignore cash/fiat balances, stablecoin cash lines, summaries, and table headers."
)


def parse_midas_screenshot_bytes(
    image_bytes: bytes,
    *,
    mime_type: str = "image/jpeg",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> List[ParsedPositionSnapshot]:
    """Extract held positions from a Midas/crypto portfolio screenshot via LiteLLM Vision (DeepSeek Flash primary)."""
    import os
    import litellm
    from src.agent.llm_adapter import get_thinking_extra_body

    cfg = get_config()
    candidates: List[Tuple[str, str]] = []
    if model and api_key:
        candidates.append((model, api_key))
    else:
        ds_keys = getattr(cfg, "deepseek_api_keys", None) or []
        ds_key = (
            (api_key if (model or "").startswith("deepseek/") else None)
            or (ds_keys[0] if ds_keys else os.getenv("DEEPSEEK_API_KEY", "").strip())
        )
        or_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        vision_override = (os.getenv("VISION_MODEL", "") or getattr(cfg, "vision_model", "") or "").strip()

        if vision_override:
            if vision_override.startswith("deepseek/") and ds_key:
                candidates.append((vision_override, ds_key))
            elif vision_override.startswith("openrouter/") and or_key:
                candidates.append((vision_override, or_key))

        if ds_key:
            ds_model = model if (model and model.startswith("deepseek/")) else "deepseek/deepseek-flash"
            if all(m != ds_model for m, _ in candidates):
                candidates.append((ds_model, ds_key))

        if or_key:
            for fb_or in (
                "openrouter/qwen/qwen2.5-vl-72b-instruct:free",
                "openrouter/meta-llama/llama-3.2-11b-vision-instruct:free",
            ):
                if all(m != fb_or for m, _ in candidates):
                    candidates.append((fb_or, or_key))

        gkeys = getattr(cfg, "gemini_api_keys", None) or []
        g_key = (api_key if (model or "").startswith("gemini/") else None) or (
            gkeys[0] if gkeys else getattr(cfg, "gemini_api_key", None)
        )
        if g_key:
            g_model = model if (model and model.startswith("gemini/")) else "gemini/gemini-3.5-flash"
            if all(m != g_model for m, _ in candidates):
                candidates.append((g_model, g_key))

    if not candidates:
        raise RuntimeError(
            "Ekran görüntüsü okumak için DEEPSEEK_API_KEY, OPENROUTER_API_KEY veya GEMINI_API_KEY yapılandırılmalıdır."
        )

    b64 = base64.b64encode(image_bytes).decode("ascii")
    user_prompt = "Extract all equity, ETF, and crypto portfolio rows from this screenshot."
    resp = None
    last_err: Optional[Exception] = None
    for cand_model, cand_key in candidates:
        try:
            short_name = cand_model.split("/", 1)[-1] if "/" in cand_model else cand_model
            extra = get_thinking_extra_body(short_name)
            kwargs: Dict[str, Any] = {
                "model": cand_model,
                "api_key": cand_key,
                "messages": [
                    {"role": "system", "content": _MIDAS_VISION_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_prompt},
                            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                        ],
                    },
                ],
                "max_tokens": 1500,
                "timeout": 35,
            }
            if extra:
                kwargs["extra_body"] = extra
            resp = litellm.completion(**kwargs)
            usage = getattr(resp, "usage", None)
            if usage is not None:
                logger.info(
                    "[MidasVision Usage] model=%s prompt_tokens=%s cache_hit=%s cache_miss=%s completion_tokens=%s",
                    cand_model,
                    getattr(usage, "prompt_tokens", None),
                    getattr(usage, "prompt_cache_hit_tokens", None),
                    getattr(usage, "prompt_cache_miss_tokens", None),
                    getattr(usage, "completion_tokens", None),
                )
            break
        except Exception as exc:
            last_err = exc
            logger.warning("[MidasVision] %s başarısız, sonraki modele geçiliyor: %s", cand_model, exc)
    if resp is None:
        raise RuntimeError(f"Vision modeli yanıt vermedi: {last_err}")
    content = (resp.choices[0].message.content or "").strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE).strip()
    start_idx = content.find("[")
    end_idx = content.rfind("]")
    if start_idx >= 0 and end_idx > start_idx:
        content = content[start_idx : end_idx + 1]
    raw_items = json.loads(content)
    if not isinstance(raw_items, list):
        return []

    parsed: List[ParsedPositionSnapshot] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        raw_sym = str(item.get("symbol") or "").strip()
        qty = _parse_tr_or_us_number(str(item.get("quantity", "")))
        avg = _parse_tr_or_us_number(str(item.get("avg_cost", "")))
        if not raw_sym or not qty or qty <= 0 or not avg or avg <= 0:
            continue
        hint = str(item.get("market") or item.get("currency") or "")
        sym, market, currency = normalize_midas_symbol(raw_sym, market_hint=hint)
        parsed.append(
            ParsedPositionSnapshot(
                symbol=sym,
                market=market,
                currency=currency,
                quantity=round(qty, 6),
                avg_cost=round(avg, 4),
            )
        )
    return parsed


class MidasPortfolioService:
    """High-level Midas BIST/ABD portfolio manager wired to SQLite PortfolioService."""

    def __init__(
        self,
        db_path: str = "./data/stock_analysis.db",
        *,
        repo: Optional[PortfolioRepository] = None,
        portfolio_service: Optional[PortfolioService] = None,
        report_service: Optional[TelegramReportService] = None,
    ):
        self.db_path = Path(db_path)
        self.repo = repo or PortfolioRepository()
        self.portfolio_service = portfolio_service or PortfolioService(repo=self.repo)
        self.import_service = PortfolioImportService(repo=self.repo, portfolio_service=self.portfolio_service)
        self.report_service = report_service or TelegramReportService(db_path=str(self.db_path))

    def _list_all_trades(self, *, account_id: int, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        collected: List[Dict[str, Any]] = []
        page = 1
        while True:
            res = self.portfolio_service.list_trade_events(
                account_id=account_id,
                symbol=symbol,
                page=page,
                page_size=100,
            )
            items = list(res.get("items") or [])
            collected.extend(items)
            total = int(res.get("total") or 0)
            if not items or len(collected) >= total:
                break
            page += 1
        return collected

    def ensure_midas_accounts(self) -> Dict[str, int]:
        """Ensure 'Midas BIST' (TRY), 'Midas ABD' (USD), and 'Kripto Portföy' (USD) accounts exist."""
        accounts = self.portfolio_service.list_accounts(include_inactive=False)
        found: Dict[str, int] = {}
        for acc in accounts:
            broker = (acc.get("broker") or "").strip().lower()
            name = (acc.get("name") or "").strip().lower()
            if broker == MIDAS_CRYPTO_BROKER or "kripto" in name or "crypto" in name:
                found["CRYPTO"] = int(acc["id"])
            elif broker == MIDAS_BIST_BROKER or ("midas" in name and acc.get("base_currency") == "TRY"):
                found["BIST"] = int(acc["id"])
            elif broker == MIDAS_US_BROKER or ("midas" in name and acc.get("base_currency") == "USD"):
                found["ABD"] = int(acc["id"])

        if "BIST" not in found:
            created = self.portfolio_service.create_account(
                name="Midas BIST",
                broker=MIDAS_BIST_BROKER,
                market="tr",
                base_currency="TRY",
            )
            found["BIST"] = int(created["id"])
        if "ABD" not in found:
            created = self.portfolio_service.create_account(
                name="Midas ABD",
                broker=MIDAS_US_BROKER,
                market="us",
                base_currency="USD",
            )
            found["ABD"] = int(created["id"])
        if "CRYPTO" not in found:
            created = self.portfolio_service.create_account(
                name="Kripto Portföy",
                broker=MIDAS_CRYPTO_BROKER,
                market="us",
                base_currency="USD",
            )
            found["CRYPTO"] = int(created["id"])
        return found

    def _account_for_market(self, market: str) -> Tuple[int, str, str]:
        ids = self.ensure_midas_accounts()
        if market == "BIST":
            return ids["BIST"], "tr", "TRY"
        if market == "CRYPTO":
            return ids["CRYPTO"], "us", "USD"
        return ids["ABD"], "us", "USD"

    def record_quick_trade(
        self,
        *,
        side: str,
        raw_symbol: str,
        quantity: float,
        price: float,
        trade_date: Optional[date] = None,
        market_hint: Optional[str] = None,
        note: str = "telegram_midas",
    ) -> Dict[str, Any]:
        sym, mkt_bucket, _ = normalize_midas_symbol(raw_symbol, market_hint=market_hint)
        account_id, p_market, p_curr = self._account_for_market(mkt_bucket)
        res = self.portfolio_service.record_trade(
            account_id=account_id,
            symbol=sym,
            trade_date=trade_date or date.today(),
            side=side.lower(),
            quantity=float(quantity),
            price=float(price),
            market=p_market,
            currency=p_curr,
            note=note,
        )
        return {"trade_id": res["id"], "symbol": sym, "market": mkt_bucket, "currency": p_curr}

    def sync_position(
        self,
        *,
        raw_symbol: str,
        quantity: float,
        avg_cost: float,
        market_hint: Optional[str] = None,
        as_of: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Set exact net holding & average cost for one symbol inside its Midas account."""
        sym, mkt_bucket, _ = normalize_midas_symbol(raw_symbol, market_hint=market_hint)
        account_id, p_market, p_curr = self._account_for_market(mkt_bucket)
        existing_items = self._list_all_trades(account_id=account_id, symbol=sym)
        for tr in existing_items:
            self.portfolio_service.delete_trade_event(int(tr["id"]))

        if quantity <= 0:
            return {"symbol": sym, "market": mkt_bucket, "currency": p_curr, "quantity": 0.0, "avg_cost": 0.0}

        self.portfolio_service.record_trade(
            account_id=account_id,
            symbol=sym,
            trade_date=as_of or date.today(),
            side="buy",
            quantity=float(quantity),
            price=float(avg_cost),
            market=p_market,
            currency=p_curr,
            note=OPENING_POSITION_NOTE,
        )
        return {
            "symbol": sym,
            "market": mkt_bucket,
            "currency": p_curr,
            "quantity": float(quantity),
            "avg_cost": float(avg_cost),
        }

    def undo_trade(self, *, trade_id: int, raw_symbol: str, quantity: float, market_hint: Optional[str] = None) -> bool:
        """Delete one just-recorded trade; False when it no longer exists or the id now belongs to another trade."""
        sym, bucket, _ = normalize_midas_symbol(raw_symbol, market_hint=market_hint)
        account_id, _, _ = self._account_for_market(bucket)
        for tr in self._list_all_trades(account_id=account_id, symbol=sym):
            if int(tr["id"]) == int(trade_id) and abs(float(tr["quantity"]) - float(quantity)) < 1e-9:
                return bool(self.portfolio_service.delete_trade_event(int(trade_id)))
        return False

    def commit_parsed_trades(self, trades: Sequence[ParsedTradeRow]) -> Dict[str, int]:
        inserted = 0
        skipped = 0
        failed = 0
        for tr in trades:
            account_id, p_market, p_curr = self._account_for_market(tr.market)
            try:
                self.portfolio_service.record_trade(
                    account_id=account_id,
                    symbol=tr.symbol,
                    trade_date=tr.trade_date,
                    side=tr.side,
                    quantity=tr.quantity,
                    price=tr.price,
                    fee=tr.fee,
                    market=p_market,
                    currency=p_curr,
                    trade_uid=tr.trade_uid,
                    note="midas_pdf_import",
                )
                inserted += 1
            except PortfolioConflictError:
                skipped += 1
            except Exception as exc:
                logger.warning("[MidasImport] Satır atlandı (%s): %s", tr.symbol, exc)
                failed += 1
        return {"inserted": inserted, "skipped": skipped, "failed": failed}

    def commit_parsed_snapshots(self, snapshots: Sequence[ParsedPositionSnapshot]) -> Dict[str, int]:
        updated = 0
        failed = 0
        for snap in snapshots:
            try:
                self.sync_position(
                    raw_symbol=snap.symbol,
                    quantity=snap.quantity,
                    avg_cost=snap.avg_cost,
                    market_hint=snap.market,
                )
                updated += 1
            except Exception as exc:
                logger.warning("[MidasVision] Pozisyon işlenemedi (%s): %s", snap.symbol, exc)
                failed += 1
        return {"updated": updated, "failed": failed}

    def import_csv_bytes(self, content: bytes, *, broker: Optional[str] = None) -> Dict[str, Any]:
        text_preview = content[:1024].decode("utf-8", errors="ignore")
        if broker is None:
            broker = MIDAS_BIST_BROKER if any(k in text_preview for k in ("Hisse Kodu", "Alış", ".IS", "TRY")) else MIDAS_US_BROKER
        ids = self.ensure_midas_accounts()
        account_id = ids["BIST"] if broker == MIDAS_BIST_BROKER else ids["ABD"]
        return self.import_service.commit_csv_import(
            account_id=account_id,
            broker=broker,
            content=content,
            dry_run=False,
        )

    def _latest_db_prices_and_risk(self, symbols: Sequence[str]) -> Dict[str, Dict[str, Optional[float]]]:
        """Read latest close, MA20, 20d high, and ATR(14) from local stock_daily SQLite."""
        if not symbols or not self.db_path.exists():
            return {}
        out: Dict[str, Dict[str, Optional[float]]] = {}
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        try:
            for sym in symbols:
                rows = conn.execute(
                    """
                    SELECT high, low, close FROM stock_daily
                    WHERE UPPER(code) = ?
                    ORDER BY date DESC LIMIT 25
                    """,
                    (sym.upper(),),
                ).fetchall()
                if not rows:
                    continue
                rows = list(reversed(rows))
                closes = [float(r[2]) for r in rows if r[2] is not None]
                highs = [float(r[0]) for r in rows if r[0] is not None]
                lows = [float(r[1]) for r in rows if r[1] is not None]
                if not closes:
                    continue
                curr = closes[-1]
                ma20 = sum(closes[-20:]) / len(closes[-20:]) if len(closes) >= 5 else None
                hi20 = max(highs[-20:]) if highs else None
                atr = None
                if len(closes) >= 15 and len(highs) == len(closes) and len(lows) == len(closes):
                    trs = []
                    for i in range(1, len(closes)):
                        trs.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
                    atr = sum(trs[-14:]) / min(14, len(trs))
                out[sym.upper()] = {"close": curr, "ma20": ma20, "high_20d": hi20, "atr_14": atr}
        finally:
            conn.close()
        return out

    def get_held_positions(self) -> List[HeldPosition]:
        """Return all open positions across active accounts (replaying trades chronologically)."""
        accounts = self.portfolio_service.list_accounts(include_inactive=False)
        if not accounts:
            return []

        raw_positions: List[HeldPosition] = []
        for acc in accounts:
            acc_id = int(acc["id"])
            trades = self._list_all_trades(account_id=acc_id)
            if not trades:
                continue
            trades_sorted = sorted(trades, key=lambda t: (str(t.get("trade_date", "")), int(t.get("id", 0))))
            state: Dict[str, Tuple[float, float, str]] = {}
            for tr in trades_sorted:
                sym = normalize_stock_code(str(tr.get("symbol") or "")).upper()
                side = str(tr.get("side") or "").lower()
                qty = float(tr.get("quantity") or 0.0)
                px = float(tr.get("price") or 0.0)
                curr = str(tr.get("currency") or acc.get("base_currency") or "USD").upper()
                cur_q, cur_cost, _ = state.get(sym, (0.0, 0.0, curr))
                if side == "buy":
                    cur_q += qty
                    cur_cost += qty * px
                elif side == "sell" and cur_q > 0:
                    avg = cur_cost / cur_q
                    sell_q = min(qty, cur_q)
                    cur_q -= sell_q
                    cur_cost -= sell_q * avg
                state[sym] = (cur_q, max(0.0, cur_cost), curr)

            for sym, (qty, total_cost, curr) in state.items():
                if qty <= 1e-6:
                    continue
                avg_cost = total_cost / qty if qty > 0 else 0.0
                acc_broker = str(acc.get("broker") or "").strip().lower()
                if acc_broker == MIDAS_CRYPTO_BROKER or sym.endswith("-USD"):
                    mkt = "CRYPTO"
                else:
                    mkt = classify_market(sym)
                raw_positions.append(
                    HeldPosition(
                        account_id=acc_id,
                        account_name=str(acc.get("name") or f"Hesap #{acc_id}"),
                        broker=str(acc.get("broker") or ""),
                        symbol=sym,
                        market=mkt,
                        currency=curr,
                        quantity=round(qty, 6),
                        avg_cost=round(avg_cost, 4),
                    )
                )

        if not raw_positions:
            return []

        price_map = self._latest_db_prices_and_risk([p.symbol for p in raw_positions])
        crypto_snap_map = self._latest_crypto_snapshots([p.symbol for p in raw_positions if p.market == "CRYPTO"])
        totals_by_acc: Dict[int, float] = {}
        for p in raw_positions:
            info = price_map.get(p.symbol) or {}
            cinfo = crypto_snap_map.get(p.symbol) or {}
            px = cinfo.get("price") or info.get("close") or p.avg_cost
            p.current_price = round(px, 4)
            p.market_value = round(px * p.quantity, 2)
            cost_val = p.avg_cost * p.quantity
            p.unrealized_pnl = round(p.market_value - cost_val, 2)
            p.unrealized_pnl_pct = round((px / p.avg_cost - 1.0) * 100.0, 2) if p.avg_cost > 0 else 0.0
            totals_by_acc[p.account_id] = totals_by_acc.get(p.account_id, 0.0) + p.market_value

        for p in raw_positions:
            tot = totals_by_acc.get(p.account_id, 0.0)
            p.weight_pct = round((p.market_value or 0.0) / tot * 100.0, 1) if tot > 0 else 0.0

        raw_positions.sort(key=lambda x: (x.currency, -(x.market_value or 0.0)))
        return raw_positions

    def _latest_crypto_snapshots(self, symbols: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        """Read latest crypto scan price/score/decision/stop from crypto_analysis_history."""
        if not symbols or not self.db_path.exists():
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        try:
            exists = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='crypto_analysis_history'"
            ).fetchone()
            if not exists:
                return {}
            for sym in symbols:
                base = sym.upper().replace("-USD", "").replace("USDT", "")
                row = conn.execute(
                    """
                    SELECT price, score, raw_signal, decision_code, chandelier_stop, scan_date, payload_json
                    FROM crypto_analysis_history
                    WHERE UPPER(symbol) = ?
                    ORDER BY scan_date DESC, id DESC LIMIT 1
                    """,
                    (base,),
                ).fetchone()
                if row:
                    payload = json.loads(row[6]) if row[6] else {}
                    out[sym] = {
                        "price": float(row[0]) if row[0] is not None else None,
                        "score": int(row[1]) if row[1] is not None else None,
                        "raw_signal": str(row[2] or "IZLE"),
                        "decision_code": str(row[3] or "TUT"),
                        "chandelier_stop": float(row[4]) if row[4] is not None else None,
                        "scan_date": str(row[5] or ""),
                        "trend_target_pct": payload.get("trend_target_pct"),
                        "trend_prev_target_pct": payload.get("trend_prev_target_pct"),
                    }
        except Exception:
            return {}
        finally:
            conn.close()
        return out

    def get_held_symbols(self, *, include_crypto: bool = False) -> List[str]:
        return sorted({p.symbol for p in self.get_held_positions() if include_crypto or p.market != "CRYPTO"})

    def get_held_crypto_symbols(self) -> List[str]:
        return sorted({p.symbol for p in self.get_held_positions() if p.market == "CRYPTO"})

    def build_portfolio_context_for_stock(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Build structured portfolio_context dict for StockAnalysisPipeline if symbol is held."""
        target = normalize_stock_code(symbol).upper()
        for p in self.get_held_positions():
            if p.symbol == target:
                return {
                    "has_position": True,
                    "account_name": p.account_name,
                    "broker": p.broker or "midas",
                    "symbol": p.symbol,
                    "quantity": p.quantity,
                    "avg_cost": p.avg_cost,
                    "currency": p.currency,
                    "current_price": p.current_price,
                    "market_value": p.market_value,
                    "unrealized_pnl": p.unrealized_pnl,
                    "unrealized_pnl_pct": p.unrealized_pnl_pct,
                    "weight_pct": p.weight_pct,
                }
        return None

    def evaluate_portfolio_decisions(self) -> List[Tuple[HeldPosition, Optional[AnalysisRow], PositionDecision]]:
        positions = self.get_held_positions()
        if not positions:
            return []
        price_risk = self._latest_db_prices_and_risk([p.symbol for p in positions])
        crypto_snaps = self._latest_crypto_snapshots([p.symbol for p in positions if p.market == "CRYPTO"])
        counts_by_acc: Dict[int, int] = {}
        for p in positions:
            counts_by_acc[p.account_id] = counts_by_acc.get(p.account_id, 0) + 1
        evaluated: List[Tuple[HeldPosition, Optional[AnalysisRow], PositionDecision]] = []
        for p in positions:
            if p.market == "CRYPTO":
                cs = crypto_snaps.get(p.symbol)
                latest_row = (
                    AnalysisRow(
                        code=p.symbol,
                        name=p.symbol.replace("-USD", ""),
                        market="CRYPTO",
                        signal=cs["raw_signal"],
                        raw_advice=cs["raw_signal"],
                        score=cs["score"],
                        trend="",
                        summary="",
                        ideal_buy="",
                        secondary_buy="",
                        stop_loss=str(cs["chandelier_stop"]) if cs.get("chandelier_stop") else "",
                        take_profit="",
                        created_at=cs.get("scan_date") or "",
                        report_date=cs.get("scan_date") or "",
                    )
                    if cs
                    else None
                )
                evaluated.append((p, latest_row, crypto_position_decision(cs)))
                continue
            hist = self.report_service.get_stock_history(p.symbol, limit=1)
            latest_row = hist[0] if hist else None
            rk = price_risk.get(p.symbol) or {}
            dec = resolve_position_decision(
                held=p,
                analysis=latest_row,
                atr_14=rk.get("atr_14"),
                ma20=rk.get("ma20"),
                recent_high_20d=rk.get("high_20d"),
                account_position_count=counts_by_acc.get(p.account_id, 1),
            )
            evaluated.append((p, latest_row, dec))
        return evaluated

    def format_portfolio_report(self) -> str:
        items = self.evaluate_portfolio_decisions()
        if not items:
            return "\n".join(
                [
                    "💼 Midas Portföyünüz Henüz Boş",
                    "",
                    "Portföyünüzü eklemek için 3 kolay yol:",
                    "1) 📸 Midas Atlas veya Midas Mobil 'Portföyüm' ekran görüntüsünü bu sohbete gönderin.",
                    "2) 📄 Midas PDF ekstrenizi (veya CSV) bu sohbete dosya olarak atın.",
                    "3) ⚡ Tek satır yazın: /portfoy ayarla THYAO 100 295.50  veya  /portfoy al NVDA 5 135.20",
                ]
            )

        by_acc: Dict[str, List[Tuple[HeldPosition, Optional[AnalysisRow], PositionDecision]]] = {}
        for item in items:
            key = f"{item[0].account_name} ({item[0].currency})"
            by_acc.setdefault(key, []).append(item)

        lines = ["💼 Midas Portföy & Aksiyon Danışmanı", ""]
        for acc_title, acc_items in by_acc.items():
            tot_mv = sum(p.market_value or 0.0 for p, _, _ in acc_items)
            tot_cost = sum(p.avg_cost * p.quantity for p, _, _ in acc_items)
            tot_pnl = tot_mv - tot_cost
            tot_pct = (tot_pnl / tot_cost * 100.0) if tot_cost > 0 else 0.0
            lines.append(
                f"📌 {acc_title} — Değer: {tot_mv:,.2f} | K/Z: {tot_pnl:+,.2f} ({tot_pct:+.1f}%)"
            )
            for p, row, dec in acc_items:
                sc = f"{row.score}p" if (row and row.score is not None) else "-p"
                stop_str = f" | Stop:{dec.trailing_stop}" if dec.trailing_stop else ""
                lines.append(
                    f"• {p.symbol} ({p.quantity:g} ad · mal:{p.avg_cost:g} · K/Z:{p.unrealized_pnl_pct:+.1f}% · ağ:%{p.weight_pct:.0f})"
                )
                lines.append(f"  ↳ {dec.action_label} ({sc}{stop_str}) — {dec.reason}")
                if p.weight_pct >= 35.0:
                    lines.append(f"  ⚠️ Yoğunlaşma uyarısı: Tek hisse ağırlığı %{p.weight_pct:.1f}")
            lines.append("")

        lines.append("Güncelleme: 📸 Ekran görüntüsü / 📄 PDF atın veya /portfoy ayarla SEMBOL ADET MALİYET")
        lines.append(UNPROVEN_SIGNAL_NOTE)
        return "\n".join(lines).strip()

    def format_tut_report(self) -> str:
        items = self.evaluate_portfolio_decisions()
        if not items:
            return "🔵 TUT raporu için önce Midas portföyünüzü ekleyin (/portfoy yazarak kolayca başlayabilirsiniz)."
        tut_items = [(p, r, d) for p, r, d in items if d.action_code == "TUT"]
        if not tut_items:
            return "🔵 Şu an portföyünüzde TUT bandında hisse yok. Tüm aksiyonlar için: /portfoy"
        lines = [f"🔵 TUT (HOLD) Pozisyonları & İz Süren Stoplar ({len(tut_items)} hisse)", ""]
        for p, r, d in tut_items:
            sc = f"{r.score}p" if (r and r.score is not None) else "-p"
            stop_str = f"{d.trailing_stop} {p.currency}" if d.trailing_stop else "-"
            lines.append(
                f"• {p.symbol} ({MARKET_LABELS.get(p.market, p.market)}) | {sc} | K/Z: {p.unrealized_pnl_pct:+.1f}% | İz Süren Stop: {stop_str}"
            )
            lines.append(f"  ↳ {d.reason}")
        lines.append("")
        lines.append(UNPROVEN_SIGNAL_NOTE)
        return "\n".join(lines)
