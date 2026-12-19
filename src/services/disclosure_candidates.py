# -*- coding: utf-8 -*-
"""Public disclosure candidates. A candidate is never an order.

SEC Form 4 open-market purchases and KAP filings that are already public
(insider buys, executed buybacks, numeric earnings surprises) can be logged
and later measured against the index. Material non-public information is not
accepted. Sales, pre-planned programs, and buyback announcements are rejected.
European single names are rejected; Europe belongs in the UCITS basket map.

``order_allowed`` is always false. Beating the index on one event does not
authorize a trade, and a source is not tradable until a stored study is
significant over at least 12 months on the harder benchmark.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

DEFAULT_BOOK_PATH = Path("data") / "signal_candidates" / "candidates.jsonl"
CANDIDATE_COST_BPS = 10.0
ORDER_ALLOWED = False

_PREPLANNED = ("10b5-1", "10b5–1", "otomatik plan", "otomatik emir", "önceden planlan", "onceden planlan")
_INSIDER = ("içeriden öğrenen", "iceriden ogrenilen", "içsel bilgi", "icsel bilgi")
_SELL = ("satış", "satis", "sattı", "satti", "satmıştır", "satmistir", "elden çıkar")
_BUY = ("alım", "alim", "aldı", "aldi", "almıştır", "almistir", "satın al", "satin al")
_EXECUTION = (
    "gerçekleştir",
    "gerceklestir",
    "geri alınan",
    "geri alinan",
    "fiilen",
    "bu işlemle alınan",
    "bu islemle alinan",
    "işlem tarihi",
    "islem tarihi",
)
_ANNOUNCEMENT = ("programı", "programi", "kararı", "karari", "başlan", "baslan", "onaylandı", "onaylandi")
_SURPRISE_CONTEXT = ("beklenti", "sürpriz", "surpriz", "surprise")
_PERCENT = re.compile(r"%\s*([+-]?\d+(?:[.,]\d+)?)|([+-]?\d+(?:[.,]\d+)?)\s*%")


def _fold(text: str) -> str:
    """Turkish-insensitive fold. ``İ``.casefold() is not a plain ``i``."""
    return text.replace("İ", "i").replace("I", "ı").casefold()


def _has_any(text: str, needles: Sequence[str]) -> bool:
    return any(needle in text for needle in needles)


def usd_excess_return_pct(
    stock_return_pct: float,
    index_return_pct: float,
    fx_return_pct: float,
) -> float:
    """Index-excess return after converting both legs by the same USD quote.

    ``fx_return_pct`` is the change in local currency per 1 USD (TRY=X).
    The same FX move is removed from the stock and the index, so the result
    is the dollar excess, not the lira excess.
    """
    fx = 1.0 + float(fx_return_pct) / 100.0
    if fx <= 0:
        raise ValueError("fx_return_pct must leave a positive FX level")
    stock_usd = (1.0 + float(stock_return_pct) / 100.0) / fx - 1.0
    index_usd = (1.0 + float(index_return_pct) / 100.0) / fx - 1.0
    return (stock_usd - index_usd) * 100.0


def parse_surprise_pct(text: str) -> Optional[float]:
    """Return a numeric earnings surprise when the text states one. Otherwise None."""
    folded = _fold(text)
    if not _has_any(folded, _SURPRISE_CONTEXT):
        return None
    match = _PERCENT.search(folded)
    if not match:
        return None
    raw = match.group(1) or match.group(2)
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return None


def study_allows_source(study: Optional[Dict[str, Any]]) -> bool:
    """True only for a stored study that cleared the project's own evidence bar.

    This does not authorize an order. It only says the source is allowed to
    stay in the measured-candidate set.
    """
    if not isinstance(study, dict):
        return False
    try:
        months = int(study.get("months") or 0)
    except (TypeError, ValueError):
        return False
    return (
        study.get("significant") is True
        and months >= 12
        and study.get("harder_benchmark_passed") is True
    )


def _decision(
    *,
    status: str,
    kind: str,
    reason: str,
    symbol: str,
    source: str,
    source_id: str,
    title: str = "",
    surprise_pct: Optional[float] = None,
) -> Dict[str, Any]:
    return {
        "id": source_id,
        "status": status,
        "kind": kind,
        "reason": reason,
        "symbol": symbol,
        "source": source,
        "title": title,
        "surprise_pct": surprise_pct,
        "order_allowed": ORDER_ALLOWED,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _eu_symbol(symbol: str) -> bool:
    from src.services.market_symbol_utils import is_eu_suffix_symbol

    return is_eu_suffix_symbol(symbol)


def classify_kap_disclosure(
    *,
    symbol: str,
    title: str,
    details: str = "",
    tags: Sequence[str] = (),
    source_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Classify one public KAP item. ``None`` means it is outside this gate."""
    symbol = str(symbol or "").strip().upper()
    if not symbol:
        return None
    if _eu_symbol(symbol):
        return _decision(
            status="rejected",
            kind="eu_single_name",
            reason="Avrupa tek hisse aday değil; sepet UCITS eşlemesi kullanılır.",
            symbol=symbol,
            source="kap",
            source_id=source_id or f"kap:{symbol}:eu",
            title=title,
        )
    folded = _fold(f"{title} {details}")
    tag_set = {str(tag) for tag in tags}
    identity = source_id or "kap:" + hashlib.sha256(f"{symbol}|{title}".encode("utf-8")).hexdigest()[:16]
    if _has_any(folded, _PREPLANNED):
        return _decision(
            status="rejected", kind="preplanned", reason="Önceden planlanmış veya otomatik işlem elenir.",
            symbol=symbol, source="kap", source_id=identity, title=title,
        )
    if _has_any(folded, _INSIDER):
        sold = _has_any(folded, _SELL)
        bought = _has_any(folded, _BUY)
        if sold and not bought:
            return _decision(
                status="rejected", kind="insider_sell", reason="Kamuya açıklanmış satış aday değildir.",
                symbol=symbol, source="kap", source_id=identity, title=title,
            )
        if bought and not sold:
            return _decision(
                status="candidate", kind="insider_buy", reason="Kamuya açıklanmış alım. Emir değildir.",
                symbol=symbol, source="kap", source_id=identity, title=title,
            )
        return _decision(
            status="rejected", kind="insider_direction_unknown",
            reason="İçeriden işlem bildiriminde alım/satım ayrılmadı.",
            symbol=symbol, source="kap", source_id=identity, title=title,
        )
    if "buyback" in tag_set or "geri alım" in folded or "geri alim" in folded:
        if _has_any(folded, _EXECUTION):
            return _decision(
                status="candidate", kind="buyback_execution",
                reason="Gerçekleşen geri alım. Açıklama değil. Emir değildir.",
                symbol=symbol, source="kap", source_id=identity, title=title,
            )
        return _decision(
            status="rejected", kind="buyback_announcement",
            reason="Geri alım açıklaması gerçekleşen alım değildir.",
            symbol=symbol, source="kap", source_id=identity, title=title,
        )
    if "earnings" in tag_set or _has_any(folded, ("bilanço", "bilanco", "net kâr", "net kar", "net dönem")):
        surprise = parse_surprise_pct(f"{title} {details}")
        if surprise is None:
            return _decision(
                status="rejected", kind="earnings_unquantified",
                reason="Bilanço metninde sayısal sürpriz yok.",
                symbol=symbol, source="kap", source_id=identity, title=title,
            )
        row = _decision(
            status="candidate", kind="earnings_surprise",
            reason="Sayısal bilanço sürprizi. Emir değildir.",
            symbol=symbol, source="kap", source_id=identity, title=title, surprise_pct=surprise,
        )
        return row
    return None


def classify_form4(
    *,
    symbol: str,
    filing_date: str = "",
    total_value: float = 0.0,
    is_cluster: bool = False,
    has_c_level: bool = False,
    has_10b51: bool = False,
    cmp_class: str = "",
    ten_pct_only: bool = False,
    company_name: str = "",
) -> Dict[str, Any]:
    """Classify one public Form 4 purchase cluster. Sales never reach this function."""
    symbol = str(symbol or "").strip().upper()
    identity = f"form4:{symbol}:{filing_date}:{int(bool(is_cluster))}:{round(float(total_value), 2)}"
    title = company_name or symbol
    if not symbol or _eu_symbol(symbol):
        return _decision(
            status="rejected", kind="eu_single_name",
            reason="Avrupa tek hisse aday değil; sepet UCITS eşlemesi kullanılır.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    if ten_pct_only:
        return _decision(
            status="rejected", kind="ten_pct_only", reason="Yalnızca %10 pay sahibi alımı elenir.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    if str(cmp_class) == "routine":
        return _decision(
            status="rejected", kind="routine", reason="Rutin takvim alımı elenir.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    if has_10b51 and not is_cluster:
        return _decision(
            status="rejected", kind="preplanned", reason="10b5-1 planlı tek alım elenir.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    if not is_cluster and not has_c_level:
        return _decision(
            status="rejected", kind="single_non_csuite",
            reason="Küme veya C-suite olmayan tek alım elenir.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    if float(total_value) < 50_000 and not is_cluster:
        return _decision(
            status="rejected", kind="small_buy", reason="50.000 USD altı tek alım elenir.",
            symbol=symbol, source="form4", source_id=identity, title=title,
        )
    return _decision(
        status="candidate", kind="form4_buy",
        reason="Kamuya açıklanmış Form 4 alımı. Emir değildir.",
        symbol=symbol, source="form4", source_id=identity, title=title,
    )


def measure_candidate(
    *,
    stock_return_pct: float,
    index_return_pct: float,
    fx_return_pct: Optional[float] = None,
    cost_bps: float = CANDIDATE_COST_BPS,
    study: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Score one finished 10-day window. The result is a measurement, not an order."""
    if fx_return_pct is None:
        excess = float(stock_return_pct) - float(index_return_pct)
        basis = "local"
    else:
        excess = usd_excess_return_pct(stock_return_pct, index_return_pct, fx_return_pct)
        basis = "usd"
    net = excess - float(cost_bps) / 100.0
    return {
        "status": "measured_beat" if net > 0 else "measured_miss",
        "basis": basis,
        "excess_pct": round(excess, 4),
        "net_excess_pct": round(net, 4),
        "cost_bps": float(cost_bps),
        "source_tradable": study_allows_source(study),
        "order_allowed": ORDER_ALLOWED,
    }


class CandidateBook:
    """Append-only JSONL log. Re-recording the same id does not create a second row."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path or DEFAULT_BOOK_PATH)

    def list_rows(self) -> List[Dict[str, Any]]:
        if not self.path.is_file():
            return []
        rows: List[Dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                row["order_allowed"] = False
                rows.append(row)
        return rows

    def add(self, row: Dict[str, Any]) -> bool:
        source_id = str(row.get("id") or "")
        if not source_id:
            return False
        if any(existing.get("id") == source_id for existing in self.list_rows()):
            return False
        stored = dict(row)
        stored["order_allowed"] = False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(stored, ensure_ascii=False) + "\n")
        return True


def ingest_public_disclosure(item: Dict[str, Any], *, book: Optional[CandidateBook] = None) -> Optional[Dict[str, Any]]:
    """Record one KAP alert when it belongs to this gate. Fail-open for the caller."""
    if str(item.get("kind") or "kap") != "kap":
        return None
    row = classify_kap_disclosure(
        symbol=str(item.get("stock_code") or ""),
        title=str(item.get("title") or ""),
        details=str(item.get("details") or ""),
        tags=item.get("tags") or [],
        source_id=f"kap:{item.get('stock_code')}:{item.get('index') or item.get('title')}",
    )
    if row is None:
        return None
    (book or CandidateBook()).add(row)
    return row


def record_form4_candidate(event: Any, *, book: Optional[CandidateBook] = None) -> Optional[Dict[str, Any]]:
    """Record one Form 4 cluster object from the existing fetcher."""
    filing = getattr(event, "filing_date", None)
    filing_text = filing.isoformat() if hasattr(filing, "isoformat") else str(filing or "")
    row = classify_form4(
        symbol=str(getattr(event, "symbol", "") or ""),
        filing_date=filing_text,
        total_value=float(getattr(event, "total_value", 0.0) or 0.0),
        is_cluster=bool(getattr(event, "is_cluster", False)),
        has_c_level=bool(getattr(event, "has_c_level", False)),
        has_10b51=bool(getattr(event, "has_10b51", False)),
        cmp_class=str(getattr(event, "cmp_class", "") or ""),
        ten_pct_only=bool(getattr(event, "ten_pct_only", False)),
        company_name=str(getattr(event, "company_name", "") or ""),
    )
    (book or CandidateBook()).add(row)
    return row
