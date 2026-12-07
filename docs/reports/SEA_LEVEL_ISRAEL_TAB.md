# "מפלס הים בישראל" — Sea Level in Israel tab

Annual mean sea level relative to the **national geodetic zero**, for everyone (signed-in users on AWS; everyone in
the on-prem beta). Admins publish and correct the values in the same tab.

## What it shows

| Chart | Series | Overlays |
|---|---|---|
| Mediterranean 1958– | national mean of the Mediterranean stations (Eilat excluded) | linear trend + equation, 6th-order polynomial trend, 19-year trailing moving average, zero line (as on MAPI's long-term slide) |
| Red Sea 1965– | Eilat | same |
| Mediterranean and Red Sea | both | linear trends |
| Red Sea − Mediterranean | difference, years with both values | linear trend |

Under the chart: trend chips (whole record and last 30 years, mm/yr), the table of annual means (newest first,
status badge for non-official values, tooltip with stations / notes / value computed from the gauges), CSV download,
and an optional column with the earlier calculation (sheet 2).

## Data — `Annual_Sea_Level` (migration `005_annual_sea_level.sql`)

Seeded from Ben's workbook *מפלס ממוצע 1958-2024.xlsx* (06.12.2026):

- `mediterranean` 1958–2025 — sheet 1, column *ים תיכון מפלס ממוצע מטרים* (official)
- `red_sea` 1965–2021 — sheet 1, column *ים אדום מפלס ממוצע מטרים* (official; gaps 1971–74 and 2004 as in the workbook)
- `psmsl_rlr_reference` 1958–2006 — sheet 2: an **earlier calculation of the Mediterranean annual mean** by the
  previous sea level officer, from the gauges of the time (Yafo, Ashdod, Haifa), in the **PSMSL RLR annual format**
  (year; mm; attention flag; …): millimetres above a local reference datum, **not** the geodetic zero, −99999 = missing
  (1992, 1995). Stored as metres (6983 → 6.983 m), read-only, shown only as a comparison column ("earlier
  calculation"). Its year-to-year correlation with the published series is only 0.34 and its 1958–2006 trend is
  +1.7 mm/yr against ≈0, so the two calculations differ (stations, method, datum); it is never merged into the
  published series.

`backend/reports/annual_mean_history.csv` stays as a fallback for the yearly report when the table is missing.

## How it keeps itself up to date

- **Live years:** complete years after the last stored year are computed by the API from the validated series
  (`Monitors_effective`) with exactly the yearly-report rules (`shared/reports.py`: ≥ 15 days per month, ≥ 11 months,
  station check against Yafo, Eilat excluded from the Mediterranean). Shown as hollow points with the badge
  *Computed*. Nothing is written; results are cached for 6 h.
  Example today: the Red Sea is stored to 2021, so 2022–2025 appear from Eilat's gauge data (if it has enough data).
- **Admin panel** (`POST /api/calibration/annual-sea-level`, admin only, audited in `Annual_Sea_Level_Audit`):
  - *Recompute from gauges* — stores the computed value; a non-official year becomes *Provisional*;
    an official value is never replaced (only the *computed* comparison value is updated).
  - *Approve* — makes the year official (a live year is computed and stored first).
  - *Save value* — types a value (e.g. after error correction), official or provisional, with a note.
  - *Delete* — removes a stored year (it may then reappear as a live year).
- The yearly website report's long-term chart now reads the published values from this table.

On AWS the admin route is under `/api/calibration/` so API Gateway sends it to the calibration function, the only
one with the database writer role (`sealevel_calibrator`); the API function stays read-only.

## Later: met/wave-corrected series

When the Israel Ports / CAMERI buoy and weather data arrive, a second "filtered" series (gauge minus pressure, wind
and wave effects, as anomalies so the datum does not move) is added next to the measured one. Method:
`docs/science/SEA_LEVEL_CORRECTIONS_METHOD.md`.
