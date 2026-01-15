from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from .revolut import FxAssumption, RevolutRow, read_revolut_csv
from .tax_year import uk_tax_year_label, uk_tax_year_start_year
from .uk_rates import annual_exempt_amount_gbp, dividend_allowance_gbp
from .hmrc_cgt import DisposalResult, compute_disposals


@dataclass(frozen=True)
class YearSummary:
    tax_year: str
    disposal_count: int
    proceeds_gbp: Decimal
    allowable_cost_gbp: Decimal
    gains_gbp: Decimal
    losses_gbp: Decimal
    net_gain_gbp: Decimal
    annual_exempt_amount_gbp: Decimal
    taxable_gain_gbp: Decimal
    cgt_due_basic_rate_gbp: Decimal
    cgt_due_higher_rate_gbp: Decimal
    dividends_gbp: Decimal
    dividend_allowance_gbp: Decimal
    taxable_dividends_gbp: Decimal
    dividend_tax_basic_rate_gbp: Decimal
    dividend_tax_higher_rate_gbp: Decimal
    dividend_tax_additional_rate_gbp: Decimal


def _money(x: Decimal) -> str:
    q = x.quantize(Decimal("0.01"))
    return f"£{q:,}"


def _print_summary(summaries: list[YearSummary]) -> None:
    headers = [
        "Tax year",
        "Disposals",
        "Proceeds",
        "Costs",
        "Gains",
        "Losses",
        "Net gain",
        "AEA",
        "Taxable gain",
        "CGT (10%)",
        "CGT (20%)",
        "Dividends",
        "Div allow",
    ]
    rows: list[list[str]] = []
    for s in summaries:
        rows.append(
            [
                s.tax_year,
                str(s.disposal_count),
                _money(s.proceeds_gbp),
                _money(s.allowable_cost_gbp),
                _money(s.gains_gbp),
                _money(s.losses_gbp),
                _money(s.net_gain_gbp),
                _money(s.annual_exempt_amount_gbp),
                _money(s.taxable_gain_gbp),
                _money(s.cgt_due_basic_rate_gbp),
                _money(s.cgt_due_higher_rate_gbp),
                _money(s.dividends_gbp),
                _money(s.dividend_allowance_gbp),
            ]
        )

    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt(row: list[str]) -> str:
        parts = []
        for i, cell in enumerate(row):
            align = ">" if i != 0 else "<"
            parts.append(f"{cell:{align}{widths[i]}}")
        return "  ".join(parts)

    print(fmt(headers))
    print(fmt(["-" * w for w in widths]))
    for row in rows:
        print(fmt(row))


def _summarize_disposals(disposals: Iterable[DisposalResult]) -> dict[str, list[DisposalResult]]:
    by_year: dict[str, list[DisposalResult]] = {}
    for d in disposals:
        label = uk_tax_year_label(d.disposal_date)
        by_year.setdefault(label, []).append(d)
    return by_year


def _sum_dividends(rows: Iterable[RevolutRow]) -> dict[str, Decimal]:
    by_year: dict[str, Decimal] = {}
    for r in rows:
        if r.kind != "dividend":
            continue
        label = uk_tax_year_label(r.trade_date)
        by_year[label] = by_year.get(label, Decimal("0")) + r.amount_gbp
    return by_year


def _build_summaries(
    disposals: list[DisposalResult],
    dividends_by_year: dict[str, Decimal],
) -> list[YearSummary]:
    by_year = _summarize_disposals(disposals).items()
    out: list[YearSummary] = []
    for label, ds in sorted(by_year, key=lambda x: uk_tax_year_start_year(x[0])):
        proceeds = sum((d.proceeds_gbp for d in ds), Decimal("0"))
        costs = sum((d.allowable_cost_gbp for d in ds), Decimal("0"))
        net_gain = sum((d.gain_gbp for d in ds), Decimal("0"))
        gains = sum((d.gain_gbp for d in ds if d.gain_gbp > 0), Decimal("0"))
        losses = sum((d.gain_gbp for d in ds if d.gain_gbp < 0), Decimal("0"))

        start_year = uk_tax_year_start_year(label)
        aea = annual_exempt_amount_gbp(start_year)
        taxable_gain = max(Decimal("0"), net_gain - aea)

        cgt_basic = (taxable_gain * Decimal("0.10")).quantize(Decimal("0.01"))
        cgt_higher = (taxable_gain * Decimal("0.20")).quantize(Decimal("0.01"))

        dividends = dividends_by_year.get(label, Decimal("0"))
        div_allow = dividend_allowance_gbp(start_year)
        taxable_dividends = max(Decimal("0"), dividends - div_allow)
        div_basic = (taxable_dividends * Decimal("0.0875")).quantize(Decimal("0.01"))
        div_higher = (taxable_dividends * Decimal("0.3375")).quantize(Decimal("0.01"))
        div_addl = (taxable_dividends * Decimal("0.3935")).quantize(Decimal("0.01"))

        out.append(
            YearSummary(
                tax_year=label,
                disposal_count=len(ds),
                proceeds_gbp=proceeds,
                allowable_cost_gbp=costs,
                gains_gbp=gains,
                losses_gbp=losses,
                net_gain_gbp=net_gain,
                annual_exempt_amount_gbp=aea,
                taxable_gain_gbp=taxable_gain,
                cgt_due_basic_rate_gbp=cgt_basic,
                cgt_due_higher_rate_gbp=cgt_higher,
                dividends_gbp=dividends,
                dividend_allowance_gbp=div_allow,
                taxable_dividends_gbp=taxable_dividends,
                dividend_tax_basic_rate_gbp=div_basic,
                dividend_tax_higher_rate_gbp=div_higher,
                dividend_tax_additional_rate_gbp=div_addl,
            )
        )
    return out


def _write_details_csv(path: Path, disposals: list[DisposalResult]) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "tax_year",
                "date",
                "ticker",
                "quantity",
                "proceeds_gbp",
                "allowable_cost_gbp",
                "gain_gbp",
                "match_breakdown",
            ]
        )
        for d in disposals:
            w.writerow(
                [
                    uk_tax_year_label(d.disposal_date),
                    d.disposal_date.isoformat(),
                    d.ticker,
                    str(d.quantity),
                    str(d.proceeds_gbp.quantize(Decimal("0.01"))),
                    str(d.allowable_cost_gbp.quantize(Decimal("0.01"))),
                    str(d.gain_gbp.quantize(Decimal("0.01"))),
                    d.match_breakdown(),
                ]
            )


def _write_computations_csv(path: Path, disposals: list[DisposalResult]) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "tax_year",
                "disposal_date",
                "ticker",
                "disposal_quantity",
                "disposal_proceeds_gbp",
                "disposal_allowable_cost_gbp",
                "disposal_gain_gbp",
                "match_kind",
                "acquisition_date",
                "acquisition_timestamp_utc",
                "matched_quantity",
                "matched_unit_cost_gbp",
                "matched_allowable_cost_gbp",
                "pool_before_qty",
                "pool_before_cost_gbp",
                "pool_after_qty",
                "pool_after_cost_gbp",
            ]
        )
        for d in disposals:
            for m in d.matches:
                w.writerow(
                    [
                        uk_tax_year_label(d.disposal_date),
                        d.disposal_date.isoformat(),
                        d.ticker,
                        str(d.quantity),
                        str(d.proceeds_gbp.quantize(Decimal("0.01"))),
                        str(d.allowable_cost_gbp.quantize(Decimal("0.01"))),
                        str(d.gain_gbp.quantize(Decimal("0.01"))),
                        m.kind,
                        "" if m.acquisition_date is None else m.acquisition_date.isoformat(),
                        "" if m.acquisition_timestamp_utc is None else m.acquisition_timestamp_utc,
                        str(m.quantity),
                        "" if m.unit_cost_gbp is None else str(m.unit_cost_gbp.quantize(Decimal("0.00000001"))),
                        str(m.allowable_cost_gbp.quantize(Decimal("0.01"))),
                        "" if m.pool_before_qty is None else str(m.pool_before_qty),
                        "" if m.pool_before_cost is None else str(m.pool_before_cost.quantize(Decimal("0.01"))),
                        "" if m.pool_after_qty is None else str(m.pool_after_qty),
                        "" if m.pool_after_cost is None else str(m.pool_after_cost.quantize(Decimal("0.01"))),
                    ]
                )


def _write_sa_summary_csv(
    path: Path, summaries: list[YearSummary], *, fx_assumption: FxAssumption, input_path: Path
) -> None:
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", str(input_path)])
        w.writerow(["fx_assumption", fx_assumption.value])
        w.writerow([])
        w.writerow(
            [
                "tax_year",
                "disposals",
                "disposal_proceeds_gbp",
                "allowable_costs_gbp",
                "gains_gbp",
                "losses_gbp",
                "net_gain_gbp",
                "annual_exempt_amount_gbp",
                "taxable_gain_gbp",
                "cgt_due_basic_rate_gbp_10pct",
                "cgt_due_higher_rate_gbp_20pct",
                "dividends_gbp",
                "dividend_allowance_gbp",
                "taxable_dividends_gbp",
                "dividend_tax_basic_rate_gbp_8_75pct",
                "dividend_tax_higher_rate_gbp_33_75pct",
                "dividend_tax_additional_rate_gbp_39_35pct",
            ]
        )
        for s in summaries:
            w.writerow(
                [
                    s.tax_year,
                    s.disposal_count,
                    str(s.proceeds_gbp.quantize(Decimal("0.01"))),
                    str(s.allowable_cost_gbp.quantize(Decimal("0.01"))),
                    str(s.gains_gbp.quantize(Decimal("0.01"))),
                    str(s.losses_gbp.quantize(Decimal("0.01"))),
                    str(s.net_gain_gbp.quantize(Decimal("0.01"))),
                    str(s.annual_exempt_amount_gbp.quantize(Decimal("0.01"))),
                    str(s.taxable_gain_gbp.quantize(Decimal("0.01"))),
                    str(s.cgt_due_basic_rate_gbp.quantize(Decimal("0.01"))),
                    str(s.cgt_due_higher_rate_gbp.quantize(Decimal("0.01"))),
                    str(s.dividends_gbp.quantize(Decimal("0.01"))),
                    str(s.dividend_allowance_gbp.quantize(Decimal("0.01"))),
                    str(s.taxable_dividends_gbp.quantize(Decimal("0.01"))),
                    str(s.dividend_tax_basic_rate_gbp.quantize(Decimal("0.01"))),
                    str(s.dividend_tax_higher_rate_gbp.quantize(Decimal("0.01"))),
                    str(s.dividend_tax_additional_rate_gbp.quantize(Decimal("0.01"))),
                ]
            )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tax_calcs", description="UK tax-year report for Revolut stock trades.")
    p.add_argument("--input", type=Path, required=True, help="Path to Revolut trading CSV export.")
    p.add_argument(
        "--assume-fx",
        choices=[a.value for a in FxAssumption],
        default=FxAssumption.usd_per_gbp.value,
        help="How to interpret Revolut 'FX Rate' column.",
    )
    p.add_argument("--tax-year", help="Only output a single UK tax year (e.g. 2024-25).")
    p.add_argument("--details", type=Path, help="Write disposal-by-disposal details CSV.")
    p.add_argument("--computations", type=Path, help="Write per-disposal computations CSV (one row per match).")
    p.add_argument("--sa-summary", type=Path, help="Write Self Assessment-style year totals as CSV.")
    args = p.parse_args(argv)

    fx_assumption = FxAssumption(args.assume_fx)
    rows = read_revolut_csv(args.input, fx_assumption=fx_assumption)
    disposals = compute_disposals(rows)
    dividends_by_year = _sum_dividends(rows)
    summaries = _build_summaries(disposals, dividends_by_year)

    if args.tax_year:
        disposals = [d for d in disposals if uk_tax_year_label(d.disposal_date) == args.tax_year]
        summaries = [s for s in summaries if s.tax_year == args.tax_year]
        if not summaries:
            raise SystemExit(f"Tax year not found in data: {args.tax_year}")

    _print_summary(summaries)

    if args.details:
        _write_details_csv(args.details, disposals)
        print(f"\nWrote details: {args.details}")

    if args.computations:
        _write_computations_csv(args.computations, disposals)
        print(f"\nWrote computations: {args.computations}")

    if args.sa_summary:
        _write_sa_summary_csv(args.sa_summary, summaries, fx_assumption=fx_assumption, input_path=args.input)
        print(f"\nWrote SA summary: {args.sa_summary}")

    return 0
