# Gensurv/NUM-SAR collection-date outliers (2026-12-10)

## What was reported

The "Collection dates" chart on the gensurv statistics page started at
**1933**, with almost the entire chart empty before a brief burst of real
data around 2023-2024.

## Root cause

Not a parsing bug — the chart logic (`_calendar_months()` in
`gensurvapp/services/gensurv_statistics_service.py`) fills in every single
month between the earliest and latest *parsed* collection date, with zero
counts for months with no samples. A single bad date therefore sets the
chart's start, however far back it is.

Two real data-entry errors were found in submission 22's metadata
(`MetaData_fixed.csv` / `cleaned_MetaData_fixed.csv`, uploader
`sgatermann`), both consistent with a single mistyped year digit relative
to their neighboring samples (sample IDs are numbered sequentially and
roughly chronological, so neighboring rows' dates are good evidence of
intent):

| Sample | Stored value | Neighboring samples | Corrected to |
|---|---|---|---|
| `NRZ-91846` | `1932-10-19` | `NRZ-91675` → 2023-10-13, `NRZ-92129a` → 2023-10-30 | `2023-10-19` |
| `NRZ-94660` | `2004-12-24` | `NRZ-94659` → 2024-01-26, `NRZ-94682` → 2023-11-26 | `2024-12-24` |

The `1932` value alone was enough to balloon the chart to **1,104 months**
(92 years), almost entirely empty, before this fix.

## What was fixed

1. **Data correction**: both values corrected in
   `cleaned_MetaData_fixed.csv` (the file the stats/pipeline actually reads —
   `_get_submission_metadata_df()` prefers `cleaned_file` over the raw
   upload). The original raw upload (`MetaData_fixed.csv`) was left
   untouched, by design, as the historical record of what was actually
   submitted.
2. **Code hardening** (kept regardless of the data fix, per explicit
   request): added `MIN_COLLECTION_YEAR = 2019` in
   `gensurv_statistics_service.py`, and applied it in both
   `build_gensurv_statistics()` and `build_num_sar_statistics()` (which
   shares the same `_calendar_months()` helper). Any collection date older
   than that is now counted as invalid instead of being allowed to set the
   chart's start. Verified against real data: every genuinely valid
   collection date in either dataset is 2023 or later, so this guard only
   ever catches bad rows, never real data.

## Result

- `collection_months` for gensurv now spans 2023-01 to 2024-12 (24 months,
  all real data) instead of 1,104 months starting in 1932.
- `invalid_collection_dates` dropped from 312 to 310 — the 310 are
  pre-existing unparseable/missing values, unrelated to this fix; the 2
  genuine bad rows are now corrected and counted as real data points
  instead.
- `num-sar` statistics use the same guard, though no outlier was found
  there at the time of this fix — the guard is defense-in-depth against
  the same class of typo recurring.

Branch: `fix/gensurv-collection-date-outliers` (off `main`).
