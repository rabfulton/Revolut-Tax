from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, getcontext
from typing import Iterable, Literal

from .revolut import RevolutRow


getcontext().prec = 28


MatchKind = Literal["same_day", "bed_and_breakfast", "section104"]


@dataclass
class BuyLot:
    trade_date: date
    timestamp_utc: str
    quantity_remaining: Decimal
    cost_per_share_gbp: Decimal


@dataclass(frozen=True)
class Match:
    kind: MatchKind
    quantity: Decimal
    allowable_cost_gbp: Decimal
    acquisition_date: date | None = None
    acquisition_timestamp_utc: str | None = None
    unit_cost_gbp: Decimal | None = None
    pool_before_qty: Decimal | None = None
    pool_before_cost: Decimal | None = None
    pool_after_qty: Decimal | None = None
    pool_after_cost: Decimal | None = None


@dataclass(frozen=True)
class DisposalResult:
    disposal_date: date
    ticker: str
    quantity: Decimal
    proceeds_gbp: Decimal
    allowable_cost_gbp: Decimal
    gain_gbp: Decimal
    matches: tuple[Match, ...]

    def match_breakdown(self) -> str:
        parts = []
        for m in self.matches:
            q = m.quantity.normalize()
            c = m.allowable_cost_gbp.quantize(Decimal("0.01"))
            if m.acquisition_date:
                parts.append(f"{m.kind}:{q}@{c}({m.acquisition_date.isoformat()})")
            else:
                parts.append(f"{m.kind}:{q}@{c}")
        return "|".join(parts)


def _min(a: Decimal, b: Decimal) -> Decimal:
    return a if a <= b else b


def _group_by_ticker(rows: Iterable[RevolutRow]) -> dict[str, list[RevolutRow]]:
    out: dict[str, list[RevolutRow]] = {}
    for r in rows:
        if r.ticker is None:
            continue
        if r.kind not in ("buy", "sell"):
            continue
        out.setdefault(r.ticker, []).append(r)
    return out


def compute_disposals(rows: list[RevolutRow]) -> list[DisposalResult]:
    results: list[DisposalResult] = []
    for ticker, rs in sorted(_group_by_ticker(rows).items()):
        results.extend(_compute_disposals_for_ticker(ticker, rs))
    return sorted(results, key=lambda r: (r.disposal_date, r.ticker))


def _compute_disposals_for_ticker(ticker: str, rows: list[RevolutRow]) -> list[DisposalResult]:
    buys_by_date: dict[date, list[BuyLot]] = {}
    sells_by_date: dict[date, list[RevolutRow]] = {}

    for r in sorted(rows, key=lambda x: x.trade_datetime):
        if r.kind == "buy":
            lot = BuyLot(
                trade_date=r.trade_date,
                timestamp_utc=r.raw_timestamp,
                quantity_remaining=r.quantity,
                cost_per_share_gbp=(r.amount_gbp / r.quantity),
            )
            buys_by_date.setdefault(r.trade_date, []).append(lot)
        elif r.kind == "sell":
            sells_by_date.setdefault(r.trade_date, []).append(r)

    all_dates = sorted(set(buys_by_date) | set(sells_by_date))
    pool_qty = Decimal("0")
    pool_cost = Decimal("0")

    out: list[DisposalResult] = []

    for d in all_dates:
        buys_today = buys_by_date.get(d, [])
        sells_today = sorted(sells_by_date.get(d, []), key=lambda x: x.trade_datetime)

        for s in sells_today:
            remaining = s.quantity
            matches: list[Match] = []

            proceeds = s.amount_gbp

            # 1) Same-day matching
            for lot in buys_today:
                if remaining <= 0:
                    break
                if lot.quantity_remaining <= 0:
                    continue
                take = _min(lot.quantity_remaining, remaining)
                if take <= 0:
                    continue
                lot.quantity_remaining -= take
                remaining -= take
                matches.append(
                    Match(
                        "same_day",
                        take,
                        take * lot.cost_per_share_gbp,
                        acquisition_date=lot.trade_date,
                        acquisition_timestamp_utc=lot.timestamp_utc,
                        unit_cost_gbp=lot.cost_per_share_gbp,
                    )
                )

            # 2) 30-day matching ("bed & breakfast")
            if remaining > 0:
                for offset in range(1, 31):
                    fd = d + timedelta(days=offset)
                    for lot in buys_by_date.get(fd, []):
                        if remaining <= 0:
                            break
                        if lot.quantity_remaining <= 0:
                            continue
                        take = _min(lot.quantity_remaining, remaining)
                        if take <= 0:
                            continue
                        lot.quantity_remaining -= take
                        remaining -= take
                        matches.append(
                            Match(
                                "bed_and_breakfast",
                                take,
                                take * lot.cost_per_share_gbp,
                                acquisition_date=lot.trade_date,
                                acquisition_timestamp_utc=lot.timestamp_utc,
                                unit_cost_gbp=lot.cost_per_share_gbp,
                            )
                        )
                    if remaining <= 0:
                        break

            # 3) Section 104 pool
            if remaining > 0:
                if pool_qty <= 0:
                    raise ValueError(f"{ticker} {d}: disposal exceeds holdings; no Section 104 pool available")
                if remaining > pool_qty:
                    raise ValueError(
                        f"{ticker} {d}: disposal exceeds holdings; pool has {pool_qty} shares, need {remaining}"
                    )
                pool_before_qty = pool_qty
                pool_before_cost = pool_cost
                avg_cost = pool_cost / pool_qty
                cost = remaining * avg_cost
                pool_qty -= remaining
                pool_cost -= cost
                matches.append(
                    Match(
                        "section104",
                        remaining,
                        cost,
                        acquisition_date=None,
                        acquisition_timestamp_utc=None,
                        unit_cost_gbp=avg_cost,
                        pool_before_qty=pool_before_qty,
                        pool_before_cost=pool_before_cost,
                        pool_after_qty=pool_qty,
                        pool_after_cost=pool_cost,
                    )
                )
                remaining = Decimal("0")

            allowable_cost = sum((m.allowable_cost_gbp for m in matches), Decimal("0"))
            gain = proceeds - allowable_cost
            out.append(
                DisposalResult(
                    disposal_date=d,
                    ticker=ticker,
                    quantity=s.quantity,
                    proceeds_gbp=proceeds,
                    allowable_cost_gbp=allowable_cost,
                    gain_gbp=gain,
                    matches=tuple(matches),
                )
            )

        # After all disposals on this date, add leftover buys to Section 104 pool.
        for lot in buys_today:
            if lot.quantity_remaining <= 0:
                continue
            pool_qty += lot.quantity_remaining
            pool_cost += lot.quantity_remaining * lot.cost_per_share_gbp

    return out
