# -*- coding: utf-8 -*-
"""Deterministic zero-LLM parser for Telegram bulk portfolio pastes & natural-language trade updates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from src.services.midas_gist_bridge import parse_midas_gist_payload
from src.services.midas_portfolio_service import (
    ParsedPositionSnapshot,
    _parse_tr_or_us_number,
    normalize_midas_symbol,
    parse_trade_quantity,
)

_TR_FOLD_MAP = str.maketrans("ığüşöç", "igusoc")

_TICKER_RE = re.compile(r"^[A-Za-z]{2,10}(?:\.[A-Za-z]{2}|-USD|/USDT|/USD)?$")

_STOPWORD_TOKENS = frozenset({
    "ADET", "ADEDI", "LOT", "TANE", "TANESI", "HISSE", "HISSEYI", "HISSEDEN",
    "HISSESI", "HISSESINI", "NAKIT", "TL", "TRY", "USD", "EUR", "DOLAR",
    "DOLARDAN", "DOLARLA", "EURO", "PARA", "BAKIYE", "MALIYET", "MALIYETLE",
    "MALIYETLI", "MALIYETTEN", "FIYAT", "FIYATI", "FIYATTAN", "FIYATINDAN",
    "ORTALAMA", "ORTALAMADAN", "ORTALAMAYLA", "ALDIM", "SATTIM", "EKLEDIM",
    "AZALTTIM", "CIKTIM", "KAPATTIM", "BOSALTTIM", "SIFIRLADIM", "YAPTIM",
    "EKLEME", "ALIS", "SATIS", "HEPSINI", "TAMAMEN", "TAMAMINI", "TUMUNU",
    "KOMPLE", "ELIMDE", "ELIMDEKI", "PORTFOY", "PORTFOYDE", "PORTFOYUMDE",
    "POZISYON", "POZISYONUM", "POZISYONU", "BIST", "ABD", "KRIPTO", "CRYPTO",
    "GUNCELLE", "AYARLA", "TOPLU", "SIFIRLA", "DEN", "DAN", "TEN", "TAN",
    "ILE", "VAR", "YOK", "KADAR", "BUGUN", "DUN", "YENI", "MEVCUT",
    "SYMBOL", "SEMBOL", "TICKER", "CODE", "QUANTITY", "COST", "PRICE",
    "MARKET", "AVG", "KOD",
})

_PRICE_CUE_RE = re.compile(
    r"(?:₺|\$|€|tl|try|usd|eur|dolar|euro|fiyat|maliyet|'[dt][ae]n)\b",
    re.IGNORECASE,
)
_QTY_CUE_RE = re.compile(r"\b(?:adet|lot|tane)\b", re.IGNORECASE)


@dataclass
class NaturalPortfolioAction:
    """Single confirmed portfolio mutation parsed from natural Turkish text."""

    kind: str  # "buy" | "sell" | "sell_all" | "set" | "cash"
    symbol: str
    market: str
    currency: str
    quantity: float
    price: float
    raw_text: str


@dataclass
class BulkPortfolioParseResult:
    """Parsed result of a multi-line or JSON bulk portfolio submission."""

    snapshots: List[ParsedPositionSnapshot] = field(default_factory=list)
    cash: Dict[str, float] = field(default_factory=dict)
    replace_all: bool = False
    warnings: List[str] = field(default_factory=list)
    parsed_lines: int = 0
    ignored_lines: int = 0


def _fold_tr(text: str) -> str:
    """Normalize Turkish dotted/dotless letters to ASCII-folded lowercase."""
    s = (text or "").replace("İ", "i").replace("I", "i").lower().replace("\u0307", "")
    return s.translate(_TR_FOLD_MAP)


def _infer_market_hint_from_text(text: str) -> Optional[str]:
    low = _fold_tr(text)
    if "₺" in text or re.search(r"\b(?:tl|try|bist)\b", low):
        return "BIST"
    if "€" in text or re.search(r"\b(?:eur|euro)\b", low):
        return "EU"
    if "$" in text or re.search(r"\b(?:usd|dolar\w*|abd)\b", low):
        return "ABD"
    if re.search(r"\b(?:kripto|crypto|usdt)\b", low):
        return "CRYPTO"
    return None


def _currency_from_text(text: str, default: str = "TRY") -> str:
    low = _fold_tr(text)
    if "$" in text or re.search(r"\b(?:usd|dolar\w*)\b", low):
        return "USD"
    if "€" in text or re.search(r"\b(?:eur|euro)\b", low):
        return "EUR"
    if "₺" in text or re.search(r"\b(?:tl|try)\b", low):
        return "TRY"
    return default


def _is_valid_ticker_token(tok: str) -> bool:
    clean = (tok or "").strip(".,;:!?()[]{}\"'")
    if not clean or not _TICKER_RE.match(clean):
        return False
    folded = _fold_tr(clean).upper()
    if folded in _STOPWORD_TOKENS:
        return False
    return True


def _extract_cash_line(line: str) -> Optional[Tuple[str, float]]:
    low = _fold_tr(line).strip()
    if not re.search(r"\b(?:nakit|bakiye)\b", low):
        return None
    if re.search(r"\b(?:aldim|sattim|ekledim|azalttim|ciktim)\b", low):
        return None
    curr = _currency_from_text(line, default="TRY")
    # Handle Turkish thousands dot notation like "15.000 TL" or "1.250.000"
    cleaned = re.sub(
        r"(\d[\d.,]*)(?:\s*(?:₺|\$|€|tl|try|usd|eur|dolar\w*|euro))?(?:'[dt][ae]n)?",
        r"\1",
        line,
        flags=re.IGNORECASE,
    )
    nums: List[float] = []
    for raw_num in re.findall(r"\d+(?:[.,]\d+)*", cleaned):
        normalized_raw = raw_num
        if raw_num.count(".") >= 2 and "," not in raw_num and re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+", raw_num):
            normalized_raw = raw_num.replace(".", "")
        elif (
            curr == "TRY"
            and "," not in raw_num
            and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", raw_num)
        ):
            normalized_raw = raw_num.replace(".", "")
        val = _parse_tr_or_us_number(normalized_raw)
        if val is not None and val >= 0:
            nums.append(val)
    if len(nums) != 1:
        return None
    return curr, float(nums[0])


def _looks_like_header_line(line: str) -> bool:
    low = _fold_tr(line)
    has_sym = bool(re.search(r"\b(?:sembol|hisse|symbol|ticker|kod)\b", low))
    has_qty = bool(re.search(r"\b(?:adet|quantity|maliyet|cost|price|fiyat)\b", low))
    return has_sym and has_qty


def parse_bulk_portfolio_text(
    text: str,
    *,
    replace_all: bool = False,
) -> BulkPortfolioParseResult:
    """Parse multi-line text or JSON payload into portfolio snapshots and cash balances."""
    stripped = (text or "").strip()
    if not stripped:
        return BulkPortfolioParseResult(replace_all=replace_all)

    if stripped.startswith("{"):
        parsed_gist = parse_midas_gist_payload(stripped)
        return BulkPortfolioParseResult(
            snapshots=list(parsed_gist.positions),
            cash=dict(parsed_gist.cash),
            replace_all=bool(replace_all or parsed_gist.replace_missing),
            warnings=list(parsed_gist.warnings),
            parsed_lines=len(parsed_gist.positions) + len(parsed_gist.cash),
        )

    result = BulkPortfolioParseResult(replace_all=replace_all)
    dedup_snapshots: Dict[str, ParsedPositionSnapshot] = {}

    for line_no, raw_line in enumerate(stripped.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if _looks_like_header_line(line):
            continue

        cash_hit = _extract_cash_line(line)
        if cash_hit is not None:
            curr, amt = cash_hit
            result.cash[curr] = amt
            result.parsed_lines += 1
            continue

        line_hint = _infer_market_hint_from_text(line)
        if re.search(r"[\t;|]", line):
            parts = [p.strip() for p in re.split(r"[\t;|]+", line) if p.strip()]
            tokens: List[str] = []
            for p in parts:
                tokens.extend(p.split())
        else:
            # Replace comma separators only when used as column delimiter, keep decimal commas like 295,50
            spaced = re.sub(r",(?=\s|[A-Za-z])", " ", line)
            tokens = spaced.split()

        tickers: List[str] = []
        numbers: List[float] = []
        raw_numbers: List[str] = []
        for tok in tokens:
            cleaned = tok.strip().strip(":=;()[]{}\"'")
            if not cleaned or cleaned in ("@", "-", "—", "|"):
                continue
            # Strip attached currency/suffixes like 295,50TL or 135.20$
            num_candidate = re.sub(r"(?:₺|\$|€|tl|try|usd|eur|dolar\w*|euro)$", "", cleaned, flags=re.IGNORECASE)
            if num_candidate and re.fullmatch(r"\d+(?:[.,]\d+)*", num_candidate):
                val = _parse_tr_or_us_number(num_candidate)
                if val is not None:
                    numbers.append(float(val))
                    raw_numbers.append(num_candidate)
                    continue
            if _is_valid_ticker_token(cleaned):
                tickers.append(cleaned)

        if len(tickers) != 1 or len(numbers) < 2:
            result.warnings.append(f"Satır {line_no} atlandı: '{line[:60]}'")
            result.ignored_lines += 1
            continue

        sym, market, currency = normalize_midas_symbol(tickers[0], market_hint=line_hint)
        qty = parse_trade_quantity(raw_numbers[0], market)
        avg_cost = numbers[1]
        if qty < 0 or (qty > 0 and avg_cost <= 0):
            result.warnings.append(f"Satır {line_no} geçersiz adet/maliyet: '{line[:60]}'")
            result.ignored_lines += 1
            continue

        dedup_snapshots[sym] = ParsedPositionSnapshot(
            symbol=sym,
            market=market,
            currency=currency,
            quantity=float(qty),
            avg_cost=float(avg_cost if qty > 0 else 0.0),
        )
        result.parsed_lines += 1

    result.snapshots = list(dedup_snapshots.values())
    return result


def parse_natural_portfolio_message(text: str) -> Optional[NaturalPortfolioAction]:
    """Parse a single-line natural Turkish trade or cash message (returns None if uncertain)."""
    raw = (text or "").strip()
    if not raw or len(raw) > 180:
        return None
    if raw.startswith("/") or "\n" in raw or "?" in raw:
        return None

    low = _fold_tr(raw)

    # Rule A: Cash update
    cash_hit = _extract_cash_line(raw)
    if cash_hit is not None:
        curr, amt = cash_hit
        return NaturalPortfolioAction(
            kind="cash",
            symbol="",
            market="",
            currency=curr,
            quantity=0.0,
            price=amt,
            raw_text=raw,
        )

    market_hint = _infer_market_hint_from_text(raw)

    # Rule B: Full exit ("ASELS tamamen sattım", "BTC hepsini sattım")
    full_exit = bool(
        re.search(
            r"\b(?:tamamen|hepsini|tamamini|tumunu)\s+(?:sattim|ciktim|kapattim|bosalttim)\b"
            r"|\b(?:sattim|ciktim|kapattim)\s+(?:hepsini|tamamini)\b"
            r"|\b(?:sifirladim|komple\s+sattim|tamamen\s+ciktim)\b",
            low,
        )
    )
    if full_exit:
        tickers = [tok.strip(".,;:!?()[]{}\"'") for tok in raw.split() if _is_valid_ticker_token(tok)]
        if len(tickers) != 1:
            return None
        sym, mkt, curr = normalize_midas_symbol(tickers[0], market_hint=market_hint)
        return NaturalPortfolioAction(
            kind="sell_all",
            symbol=sym,
            market=mkt,
            currency=curr,
            quantity=0.0,
            price=0.0,
            raw_text=raw,
        )

    # Rule C: Buy / Partial Sell / Position Set
    intent: Optional[str] = None
    if re.search(r"\b(?:aldim|ekledim|ekleme\s+yaptim|alis)\b", low):
        intent = "buy"
    elif re.search(r"\b(?:sattim|azalttim|ciktim|satis)\b", low):
        intent = "sell"
    elif re.search(r"\b(?:elimde|maliyet\w*|portfoyde|portfoyumde|pozisyonum)\b", low):
        intent = "set"

    if intent is None:
        return None

    tickers: List[str] = []
    # Match numbers plus immediately trailing currency/Turkish case suffixes so we can classify order
    raw_tokens = raw.split()
    num_entries: List[Tuple[str, bool, bool]] = []  # (raw number, has_price_cue, has_qty_cue)

    for idx, tok in enumerate(raw_tokens):
        clean_tok = tok.strip(".,;:()[]{}\"")
        next_tok = raw_tokens[idx + 1] if idx + 1 < len(raw_tokens) else ""
        m_num = re.match(
            r"^[₺$€]?(\d+(?:[.,]\d+)*)(?:['’](?:[dt][ae]n|ten|tan|den|dan))?(?:₺|\$|€|tl|try|usd|eur)?$",
            clean_tok,
            flags=re.IGNORECASE,
        )
        if m_num:
            val = _parse_tr_or_us_number(m_num.group(1))
            if val is not None and val > 0:
                context_after = f"{tok} {next_tok}"
                has_px = bool(_PRICE_CUE_RE.search(context_after))
                has_qty = bool(_QTY_CUE_RE.search(next_tok))
                num_entries.append((m_num.group(1), has_px, has_qty))
                continue
        if _is_valid_ticker_token(clean_tok):
            tickers.append(clean_tok)

    if len(tickers) != 1 or len(num_entries) != 2:
        return None

    (v1, px1, qty1), (v2, px2, qty2) = num_entries
    # Swap if the first number clearly carries a price cue (e.g. "312,50'den 50 adet")
    # and the second clearly carries an amount cue or lacks price cue.
    if (px1 and not px2 and (qty2 or not qty1)):
        raw_qty, raw_price = v2, v1
    else:
        raw_qty, raw_price = v1, v2

    sym, mkt, curr = normalize_midas_symbol(tickers[0], market_hint=market_hint)
    qty = parse_trade_quantity(raw_qty, mkt)
    price = _parse_tr_or_us_number(raw_price)
    if not qty or qty <= 0 or not price or price <= 0:
        return None

    return NaturalPortfolioAction(
        kind=intent,
        symbol=sym,
        market=mkt,
        currency=curr,
        quantity=float(qty),
        price=float(price),
        raw_text=raw,
    )


def parse_partial_trade_message(text: str) -> Optional[Tuple[str, Optional[str], Optional[str], Optional[str]]]:
    """Parse an incomplete trade sentence into ``(side, ticker, raw_quantity, raw_price)``.

    ``THYAO 50 sattım`` or a bare ``aldım`` lacks details the button dialog can ask for.
    """
    raw = (text or "").strip()
    if not raw or len(raw) > 180 or raw.startswith("/") or "\n" in raw or "?" in raw:
        return None
    low = _fold_tr(raw)
    if re.search(r"\b(?:aldim|ekledim)\b", low):
        side = "buy"
    elif re.search(r"\b(?:sattim|azalttim)\b", low):
        side = "sell"
    else:
        return None
    tickers, numbers = split_trade_tokens(raw)
    if len(tickers) > 1 or len(numbers) > 1:
        return None
    ticker = tickers[0] if tickers else None
    if not numbers:
        return side, ticker, None, None
    has_price_cue = not _QTY_CUE_RE.search(raw) and bool(
        _PRICE_CUE_RE.search(raw) or re.search(r"\b(?:dolar|euro|lira)\w*|\d['’]?[dt][ae]n\b", low)
    )
    return (side, ticker, None, numbers[0]) if has_price_cue else (side, ticker, numbers[0], None)


def split_trade_tokens(text: str) -> Tuple[List[str], List[str]]:
    """Split free text into ticker tokens and raw number tokens, dropping filler words."""
    tickers: List[str] = []
    numbers: List[str] = []
    for tok in (text or "").split():
        clean = tok.strip(".,;:()[]{}\"@")
        m_num = re.match(
            r"^[₺$€]?(\d+(?:[.,]\d+)*)(?:['’]?[dt][ae]n)?(?:₺|\$|€|tl|try|usd|eur)?$",
            clean,
            flags=re.IGNORECASE,
        )
        if m_num:
            numbers.append(m_num.group(1))
        elif _is_valid_ticker_token(clean):
            tickers.append(clean)
    return tickers, numbers


def format_natural_action_preview(action: NaturalPortfolioAction) -> str:
    """Format a pending-confirmation preview message for a parsed natural action."""
    if action.kind == "cash":
        return (
            "💵 Nakit Güncellemesi Algılandı (Onay Bekliyor):\n\n"
            f"• Para Birimi: {action.currency}\n"
            f"• Yeni Nakit Tutarı: {action.price:,.2f} {action.currency}\n\n"
            "Doğruysa '✅ Onayla ve Güncelle' butonuna basın:"
        )
    if action.kind == "sell_all":
        return (
            "🗑️ Pozisyon Kapatma Algılandı (Onay Bekliyor):\n\n"
            f"• Varlık: {action.symbol} ({action.market})\n"
            "• İşlem: Tüm pozisyonu portföyden çıkar\n\n"
            "Doğruysa '✅ Onayla ve Güncelle' butonuna basın:"
        )

    labels = {
        "buy": "🟢 ALIŞ",
        "sell": "🔴 SATIŞ",
        "set": "⚙️ POZİSYON EŞİTLEME",
    }
    label = labels.get(action.kind, action.kind.upper())
    return (
        f"{label} İşlemi Algılandı (Onay Bekliyor):\n\n"
        f"• Varlık: {action.symbol} ({action.market})\n"
        f"• Adet: {action.quantity:g}\n"
        f"• Fiyat / Maliyet: {action.price:g} {action.currency}\n\n"
        "Doğruysa '✅ Onayla ve Güncelle' butonuna basın:"
    )


def format_bulk_preview(parsed: BulkPortfolioParseResult) -> str:
    """Format a pending-confirmation preview message for an unprefixed bulk paste."""
    lines = [
        f"📋 Toplu Portföy Listesi Algılandı ({len(parsed.snapshots)} varlık · Onay Bekliyor):",
        "",
    ]
    for snap in parsed.snapshots[:20]:
        if snap.quantity <= 0:
            lines.append(f"• {snap.symbol} ({snap.market}) — sıfırla/çıkar")
        else:
            lines.append(f"• {snap.symbol} ({snap.market}) — {snap.quantity:g} adet @ {snap.avg_cost:g} {snap.currency}")
    if len(parsed.snapshots) > 20:
        lines.append(f"… ve {len(parsed.snapshots) - 20} varlık daha.")
    if parsed.cash:
        cash_str = ", ".join(f"{amt:,.2f} {curr}" for curr, amt in sorted(parsed.cash.items()))
        lines.append(f"💵 Nakit: {cash_str}")
    if parsed.warnings:
        lines.append(f"⚠️ Atlanan satır: {len(parsed.warnings)}")
    lines.append("")
    lines.append("Doğruysa '✅ Onayla ve Güncelle' butonuna basın:")
    return "\n".join(lines)


__all__ = [
    "BulkPortfolioParseResult",
    "NaturalPortfolioAction",
    "format_bulk_preview",
    "format_natural_action_preview",
    "parse_bulk_portfolio_text",
    "parse_natural_portfolio_message",
    "parse_partial_trade_message",
    "split_trade_tokens",
]
