from __future__ import annotations

import unittest
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from tax_calcs.hmrc_cgt import compute_disposals
from tax_calcs.revolut import RevolutRow


UK_TZ = ZoneInfo("Europe/London")


def _dt(s: str) -> datetime:
    # "2023-01-01T12:00:00+00:00"
    return datetime.fromisoformat(s).astimezone(UK_TZ)


class TestHmrcMatching(unittest.TestCase):
    def test_same_day_matching_beats_section104(self) -> None:
        rows = [
            RevolutRow(
                raw_timestamp="",
                trade_datetime=_dt("2023-01-01T10:00:00+00:00"),
                trade_date=_dt("2023-01-01T10:00:00+00:00").date(),
                ticker="ABC",
                kind="buy",
                quantity=Decimal("10"),
                amount_gbp=Decimal("100"),  # £10/share
            ),
            RevolutRow(
                raw_timestamp="",
                trade_datetime=_dt("2023-01-01T12:00:00+00:00"),
                trade_date=_dt("2023-01-01T12:00:00+00:00").date(),
                ticker="ABC",
                kind="sell",
                quantity=Decimal("5"),
                amount_gbp=Decimal("75"),  # £15/share proceeds
            ),
        ]

        disposals = compute_disposals(rows)
        self.assertEqual(len(disposals), 1)
        d = disposals[0]
        self.assertEqual(d.allowable_cost_gbp, Decimal("50"))
        self.assertEqual(d.gain_gbp, Decimal("25"))
        self.assertEqual(d.matches[0].kind, "same_day")
        self.assertEqual(d.matches[0].acquisition_date, d.disposal_date)

    def test_30_day_matching(self) -> None:
        rows = [
            RevolutRow(
                raw_timestamp="",
                trade_datetime=_dt("2023-01-01T10:00:00+00:00"),
                trade_date=_dt("2023-01-01T10:00:00+00:00").date(),
                ticker="ABC",
                kind="buy",
                quantity=Decimal("100"),
                amount_gbp=Decimal("100"),  # £1/share
            ),
            RevolutRow(
                raw_timestamp="",
                trade_datetime=_dt("2023-02-01T10:00:00+00:00"),
                trade_date=_dt("2023-02-01T10:00:00+00:00").date(),
                ticker="ABC",
                kind="sell",
                quantity=Decimal("50"),
                amount_gbp=Decimal("200"),  # £4/share proceeds
            ),
            RevolutRow(
                raw_timestamp="",
                trade_datetime=_dt("2023-02-10T10:00:00+00:00"),
                trade_date=_dt("2023-02-10T10:00:00+00:00").date(),
                ticker="ABC",
                kind="buy",
                quantity=Decimal("50"),
                amount_gbp=Decimal("150"),  # £3/share within 30 days
            ),
        ]

        disposals = compute_disposals(rows)
        self.assertEqual(len(disposals), 1)
        d = disposals[0]
        # Matched entirely to the later buy: 50 * £3 = £150 cost; proceeds £200 -> gain £50
        self.assertEqual(d.allowable_cost_gbp, Decimal("150"))
        self.assertEqual(d.gain_gbp, Decimal("50"))
        self.assertEqual(d.matches[0].kind, "bed_and_breakfast")
        self.assertEqual(d.matches[0].acquisition_date.isoformat(), "2023-02-10")


if __name__ == "__main__":
    unittest.main()
