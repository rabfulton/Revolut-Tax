from __future__ import annotations

from datetime import date


def uk_tax_year_start(d: date) -> int:
    # UK tax year runs 6 April .. 5 April. Return start year, e.g. 2022 for tax year 2022-23.
    if (d.month, d.day) >= (4, 6):
        return d.year
    return d.year - 1


def uk_tax_year_label(d: date) -> str:
    start = uk_tax_year_start(d)
    return f"{start}-{str(start + 1)[-2:]}"


def uk_tax_year_start_year(label: str) -> int:
    # "2022-23" -> 2022
    return int(label.split("-", 1)[0])

