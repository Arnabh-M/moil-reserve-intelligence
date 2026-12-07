# MANGANEX: real MOIL mine data from IBM inspection reports

All data in this folder comes from **Indian Bureau of Mines (IBM) MCDR inspection reports** for MOIL mines. IBM publishes these PDFs on ibm.gov.in. Each row carries the URL of the report it came from and that report's inspection date. No value is estimated. A blank cell means the report did not state the value.

Compiled: 7 Dec 2026, from 11 reports covering 10 MOIL mines.

## Files

| File | Rows × cols | What it holds | Website table it feeds |
|---|---|---|---|
| `mines.csv` | 10 × 15 | One row per mine: IBM mine code, district, lease area, underground/opencast, mining method, which MANGANEX site it belongs to | new `mines` table, linked to `sites` |
| `annual_production.csv` | 44 × 12 | ROM ore production per mine per fiscal year: **proposed (plan) vs actual**, plus derived `shortfall_pct` | new `mine_annual_production`; calibrates `production_records` |
| `reserves.csv` | 27 × 11 | Reserves and resources by UNFC code, tonnes, as-on date, with a suggested confidence score | `reserve_zones` (mine-level) |
| `grade_production.csv` | 25 × 14 | Ore by Mn grade band: opening stock, production, despatch, closing stock, ex-mine price (₹/t) | `production_records.quality_grade`, revenue views |
| `mine_operations.csv` | 12 × 22 | Cost of production (₹/t), saleable ore, recovery %, rejects, overburden, sand stowing, exploration boreholes and spend | KPI panel |
| `equipment_roster.csv` | 49 × 9 | Real machinery per mine: type, count, capacity | `equipment` |
| `inspection_findings.csv` | 20 × 7 | IBM violations and observations as short text | `site_notes`, `risk_events`, Neo4j |
| `sources.csv` | 11 × 4 | The 11 report URLs | — |
| `ibm_moil_dataset.json` | — | Everything above in one JSON bundle | API seed |
| `build_ibm_dataset.py` | — | Script that rebuilds every file above from the transcribed values | — |

## How the mines map to MANGANEX sites

| Site (`site_id`) | Mines | Latest real annual output in this dataset | Synthetic target in repo |
|---|---|---|---|
| `balaghat` | Balaghat (Bharveli) UG, Ukwa UG | 496,329 t ≈ **1,360 t/day** | 1,200 t/day |
| `nagpur` | Kandri UG, Munsar UG, Beldongri UG, Gumgaon UG | 160,518 t ≈ **440 t/day** | 900 t/day |
| `bhandara` | Chikla UG, Dongri Buzurg OC | 432,655 t ≈ **1,185 t/day** | 700 t/day |
| unassigned | Tirodi OC, Sitapatore OC | 125,985 t ≈ 345 t/day | — |

Daily figures are annual actual ÷ 365. The years differ by mine: Balaghat 2023-24, Ukwa 2022-23, Chikla 2022-23, Kandri and Dongri Buzurg 2016-17 (the latest public report). Use them as a scale check, not as one year's total. **Nagpur's synthetic target is about 2× too high and Bhandara's about 1.7× too low.**

## Is it relevant and viable for the website?

| Website feature | Fit | How |
|---|---|---|
| Shortfall forecasting | **Partly** | IBM data is **annual**, not daily. It gives a real plan-vs-actual shortfall per mine-year: 43 full years, 0–96% shortfall. Use it to calibrate daily targets and to validate the size of predicted shortfalls. It cannot train the daily XGBoost model alone. |
| Reserve map | **Yes** | Real reserve tonnage by UNFC category per mine. The UNFC code gives a defensible confidence score. No polygons: attach to the existing site/mine points. |
| Equipment / Watcher agent | **Yes** | Real machine types and counts (e.g. Chikla: 6 tippers, 9 compressors, 4 locomotives) replace invented rosters. |
| Causal graph / site notes | **Yes** | IBM violations are real, dated risk signals (e.g. Balaghat show-cause 20.02.2025; Sitapatore ROM 16,985 t vs 409,096 t planned). |
| Grade / quality | **Yes** | Real Mn grade bands with ex-mine prices from ₹2,426 to ₹25,074 per tonne. |
| Daily weather | Not applicable | Keep CHIRPS/SMAP/Open-Meteo (already real). |

**Verdict:** viable as the real-data layer for reserves, equipment, grade, compliance and annual plan-vs-actual. The daily production series must stay synthetic, or be scaled to these real annual totals. Label it that way in the UI.

## Column notes

- `fiscal_year`: Indian FY, April–March (e.g. `2023-24`).
- `rom_proposed_t`: production in the IBM-approved mining plan, in tonnes. `rom_actual_t`: production reported to IBM.
- `shortfall_pct` (derived) = (proposed − actual) / proposed × 100. Negative means the mine produced above plan. Blank for partial years.
- `column_label`:
  - `labelled`: the report names the columns.
  - `inferred_by_match`: the 5-year table is unlabelled, but the review-year pair matches the labelled proposed/actual. 21 of 44 rows are inferred this way.
- `suggested_confidence` (derived, reserves) is our mapping, not IBM's: 111 → 0.95, 121 → 0.85, 122 → 0.80, 211 → 0.70, 221 → 0.60, 222 → 0.55, 332 → 0.40, 333 → 0.25.
- Equipment capacity units are as printed. Generators are printed in "kWh", which is probably kVA; placeholder fan capacities (99999) are left blank.

## Caveats to state to judges

1. **Values were extracted with automated text reading of IBM's PDFs.** These were spot-checked a second time: the Chikla 5-year table, reserves and cost; the Balaghat 2023-24 reserves, grade table and cost; the Kandri 5-year table. Re-check anything you quote.
2. **Conflicts are kept, not fixed.** For example, Balaghat reserves on 01.04.2023 are 13,959,581 t in one report and 14,244,963 t in the other. Tirodi's 2023-24 ROM is 109,000 t in item 3b but 26,766 t in item 1e. Both values are in the files, with notes.
3. Kandri and Dongri Buzurg have only 2017 inspection reports public. Gumgaon 2021-22 covers April–November only.
4. No coordinates: IBM reports give local grid references, not lat/long. `repo_lat`/`repo_lon` are copied from the repo's own `data/moil_sites.json`.
5. **Repo bug found:** the repo places Sitapatore in Bhandara at 21.5317, 79.7479 ("also spelled Sitasaongi"). IBM shows Sitasaongi is Chikla's postal address. Sitapatore (40MPR01016) is in Balaghat district, MP, with post office Tirodi. That coordinate should be removed or moved near Tirodi.
