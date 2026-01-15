from __future__ import annotations

from decimal import Decimal


def annual_exempt_amount_gbp(tax_year_start: int) -> Decimal:
    # UK CGT annual exempt amount (AEA) for individuals (recent years).
    # If you need older years, extend this mapping.
    mapping = {
        2020: Decimal("12300"),
        2021: Decimal("12300"),
        2022: Decimal("12300"),
        2023: Decimal("6000"),
        2024: Decimal("3000"),
        2025: Decimal("3000"),
    }
    return mapping.get(tax_year_start, Decimal("0"))


def dividend_allowance_gbp(tax_year_start: int) -> Decimal:
    # Dividend allowance (nil rate band) for individuals (recent years).
    mapping = {
        2020: Decimal("2000"),
        2021: Decimal("2000"),
        2022: Decimal("2000"),
        2023: Decimal("1000"),
        2024: Decimal("500"),
        2025: Decimal("500"),
    }
    return mapping.get(tax_year_start, Decimal("0"))

