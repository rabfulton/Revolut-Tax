## HMRC tax calculator for Revolut stock trades

This repo contains a small Python CLI that reads a Revolut trading export (`revolut.csv`) and produces UK tax-year summaries for:

- Capital Gains Tax (CGT) share disposals using HMRC share matching rules (same-day, 30-day, then Section 104 pool)
- Dividend totals (reported separately; exact tax depends on your wider income situation)

## Requirements

- Python 3.11+ (you have Python 3.13 in this environment)

## Usage

### 1) Export your Revolut trades

Export a CSV from Revolut that contains at least these columns:
`Date`, `Ticker`, `Type`, `Quantity`, `Price per share`, `Total Amount`, `Currency`, `FX Rate`.

Place it in this repo (for example as `revolut.csv`).

### 2) Run the report

```sh
python -m tax_calcs --input revolut.csv
```

This prints one line per UK tax year with the key Self Assessment-style CGT totals:

- `Proceeds`: total disposal proceeds in GBP
- `Costs`: total allowable cost in GBP (after applying HMRC matching)
- `Gains`: sum of positive disposal gains in GBP
- `Losses`: sum of negative disposal gains in GBP
- `Net gain`: `Gains + Losses`
- `AEA`: annual exempt amount (mapped for recent years in `tax_calcs/uk_rates.py`)
- `Taxable gain`: `max(0, Net gain - AEA)`
- `CGT (10%)` / `CGT (20%)`: indicative CGT at those rates (your actual rate depends on your income and asset type)
- `Dividends`: total dividends received in the tax year
- `Div allow`: dividend allowance for the year (recent years in `tax_calcs/uk_rates.py`)

### 2a) Run for a single tax year

```sh
python -m tax_calcs --input revolut.csv --tax-year 2024-25
```

### 3) Write an audit trail (per-disposal details)

```sh
python -m tax_calcs --input revolut.csv --details out/details.csv
```

This writes one row per disposal with `proceeds_gbp`, `allowable_cost_gbp`, `gain_gbp`, and a matching breakdown
(`same_day` / `bed_and_breakfast` / `section104`).

### 3a) Export per-disposal computations (one row per match)

```sh
python -m tax_calcs --input revolut.csv --computations out/computations.csv
```

This produces a more audit-friendly breakdown: each disposal is expanded into one row per matched acquisition
(or Section 104 pool match), including matched quantities/costs and (for Section 104) the pool before/after.

### 4) Export a Self Assessment-style year summary CSV

```sh
python -m tax_calcs --input revolut.csv --sa-summary out/sa_summary.csv
```

This writes a CSV containing per-tax-year totals (proceeds, allowable costs, gains/losses, net gain, AEA, taxable gain),
plus the tool’s FX assumption, so you can keep it with your broker statements as working papers.

## FX rate interpretation

By default the tool assumes Revolut’s `FX Rate` is **USD per GBP** (e.g. ~1.17), and converts amounts using:

`GBP = USD / FX`

If your CSV uses the inverse, run:

```sh
python -m tax_calcs --input revolut.csv --assume-fx gbp_per_usd
```

## Tests

```sh
python -m unittest discover -s tests
```

## Notes / limitations

- If you have historical reports that used a different FX source (e.g. HMRC/BoE daily or monthly rates) or a different cost-basis method (e.g. FIFO), totals will not match this tool.
- Custody fees / cash movements are ignored for CGT in this tool; only buy/sell trades and dividends are used.
- This is an estimation tool and does not handle carried-forward losses, other disposals, or your full income picture.
