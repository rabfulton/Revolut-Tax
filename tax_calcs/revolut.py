from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from zoneinfo import ZoneInfo


UK_TZ = ZoneInfo("Europe/London")


class FxAssumption(str, Enum):
    usd_per_gbp = "usd_per_gbp"
    gbp_per_usd = "gbp_per_usd"


Kind = str  # "buy" | "sell" | "dividend" | "other"


@dataclass(frozen=True)
class RevolutRow:
    raw_timestamp: str
    trade_datetime: datetime
    trade_date: date
    ticker: str | None
    kind: Kind
    quantity: Decimal
    amount_gbp: Decimal


def _parse_decimal(s: str) -> Decimal:
    return Decimal(s.strip())


def _parse_money(s: str) -> tuple[str, Decimal]:
    # Examples: "USD 10000", "USD -5.30", "GBP 12.34"
    s = (s or "").strip()
    if not s:
        raise ValueError("empty money cell")
    parts = s.split()
    if len(parts) < 2:
        raise ValueError(f"unparseable money value: {s!r}")
    currency = parts[0]
    amount = Decimal(parts[1].replace(",", ""))
    return currency, amount


def _parse_timestamp(ts: str) -> datetime:
    # Revolut: 2022-11-10T16:27:24.812031Z
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.fromisoformat(ts)
    return dt.astimezone(UK_TZ)


def _to_gbp(
    currency: str,
    amount: Decimal,
    fx_rate: Decimal | None,
    fx_assumption: FxAssumption,
) -> Decimal:
    if currency.upper() == "GBP":
        return amount
    if fx_rate is None:
        raise ValueError(f"missing FX rate for {currency} amount {amount}")
    if fx_assumption == FxAssumption.usd_per_gbp:
        # GBP = USD / (USD per GBP)
        return amount / fx_rate
    # GBP per USD
    return amount * fx_rate


def read_revolut_csv(path: Path, fx_assumption: FxAssumption = FxAssumption.usd_per_gbp) -> list[RevolutRow]:
    with path.open(newline="") as f:
        r = csv.DictReader(f)
        rows: list[RevolutRow] = []
        for line in r:
            ts = line["Date"]
            dt = _parse_timestamp(ts)
            ticker = (line.get("Ticker") or "").strip() or None
            typ = (line.get("Type") or "").strip().upper()
            qty_s = (line.get("Quantity") or "").strip()
            quantity = _parse_decimal(qty_s) if qty_s else Decimal("0")

            amt_currency, amt = _parse_money(line.get("Total Amount") or "")
            fx_rate_s = (line.get("FX Rate") or "").strip()
            fx_rate = _parse_decimal(fx_rate_s) if fx_rate_s else None
            amount_gbp = _to_gbp(amt_currency, amt, fx_rate, fx_assumption)

            if typ.startswith("BUY"):
                kind: Kind = "buy"
            elif typ.startswith("SELL"):
                kind = "sell"
            elif typ == "DIVIDEND":
                kind = "dividend"
            else:
                kind = "other"

            rows.append(
                RevolutRow(
                    raw_timestamp=line["Date"],
                    trade_datetime=dt,
                    trade_date=dt.date(),
                    ticker=ticker,
                    kind=kind,
                    quantity=quantity,
                    amount_gbp=amount_gbp.copy_abs() if kind in ("buy", "sell") else amount_gbp,
                )
            )
    return rows

