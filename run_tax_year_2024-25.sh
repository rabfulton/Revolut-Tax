#!/usr/bin/env bash
set -euo pipefail

# Repeatable run for UK tax year 2024-25 (6 Apr 2024 to 5 Apr 2025).

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
input_csv="${1:-$repo_root/revolut.csv}"
out_dir="${OUT_DIR:-$repo_root/out}"

mkdir -p "$out_dir"

python -m tax_calcs \
  --input "$input_csv" \
  --tax-year 2024-25 \
  --assume-fx usd_per_gbp \
  --details "$out_dir/details_2024-25.csv" \
  --computations "$out_dir/computations_2024-25.csv" \
  --sa-summary "$out_dir/sa_summary_2024-25.csv"
