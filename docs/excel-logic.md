# GRID Master Workbook — Excel Logic Reference

> **Purpose**: This document describes the complete data-flow and formula logic of
> `GRID_Master_mock_data.xlsx` so that a Python project (or an AI agent) can
> faithfully reproduce every calculation without opening Excel.

---

## 1. Workbook Overview

The workbook implements a **country-level benchmarking dashboard** for ~30
development indicators (agriculture, climate, environment, governance, water).
A user selects a country and a benchmark (regional or income_group) in the `Query_Max_County_Year` sheet; the workbook then:

1. Finds the best available data year for each indicator (per-country *and* globally).
2. Pulls that country's value for each indicator at the selected year.
3. Computes percentile ranks across all countries.
4. Computes a benchmarking score (0–1) that normalises the country's value
   between the worst and best performers.
5. Computes group means (by income group and by region).
6. Feeds everything into chart-ready output sheets.

### Sheet Inventory

| Sheet | Role |
|---|---|
| **Notes** | Free-text description of the methodology. |
| **Data** | Raw data warehouse (~90 000 rows). |
| **Ref** | Reference/lookup tables (country metadata, indicator metadata, income-group codes). |
| **best_year_ global** | For each indicator, determines the year with the most coverage globally, for all indicators. |
| **Query_Max_County_Year** | Central control panel — holds the selected country and benchmark, derives all per-indicator statistics. |
| **Master2_Max_County_Year** | Country × indicator matrix using the country-specific best year. |
| **Master2** | Country × indicator matrix using the global best year. |
| **Tables** | Presentation-ready tables that pull from Query_Max_County_Year. |
| **Bar Chart_Global** | Data arranged for bar-chart visualisation (income-group comparison). |
| **Data for Graphs (R)** | Flat export table (indicator, benchmarking score, percentile rank) for R/Python charting. |

---

## 2. Data Sheet

**Range**: `A1:I89973` (row 1 = headers)

| Column | Header | Description |
|---|---|---|
| A | `sector` | Thematic sector (Agriculture, Climate change, …) |
| B | `indicator` | Full indicator name |
| C | `indicator_short` | Short/code name used as the join key everywhere |
| D | `country_Code` | ISO-3 country code |
| E | `country` | Country name |
| F | `year` | Data year (integer) |
| G | `values` | Numeric indicator value |
| H | `region` | **Formula**: `INDEX(Ref!E6:E225, MATCH(D<row>, Ref!D6:D225, 0))` — looks up region from Ref by country code |
| I | `income group` | **Formula**: `INDEX(Ref!F6:F225, MATCH(D<row>, Ref!D6:D225, 0))` — looks up income group from Ref by country code |

---

## 3. Ref Sheet

A multi-purpose reference sheet with three lookup zones:

### 3a. Country Metadata (rows 5–225, cols C–I)

| Column | Content |
|---|---|
| C | Economy (country name) |
| D | ISO-3 Code |
| E | Region |
| F | Income group |
| G | Lending category |
| H–I | Other classifications (SIDS, etc.) |

### 3b. Indicator Metadata (rows 5–50, cols L–N)

| Column | Content |
|---|---|
| L | Sector |
| M | Indicator (full name) — **lookup key** |
| N | `short_name` (code name) — **the join key used in Data.C and all Master sheets** |

### 3c. Income Group Code Map (rows 5–8, cols P–Q)

Maps income-group long names to short codes (LIC, LMI, UMI, HIC).

### 3d. Aggregate/Region Codes (rows 228–273, cols C–D)

Maps aggregate region names (e.g. "East Asia & Pacific") to World Bank group codes.

---

## 4. best_year_ global Sheet

**Purpose**: For each indicator, find the year (2001–2025) that has the most
countries with data. This becomes the "global best year".

### Layout

- **A2** = `"Indicator"` header; **A3:A37** = `indicator_short` names.
- **B2:Z2** = years 2001–2025.
- **AA2** = `"Max"` header.

### Cell Formula (B3–Z37)

```
=IF(
    COUNTIFS(Data!$C$2:$C$100000, $A3, Data!$F$2:$F$100000, B$2) = 0,
    "",
    NUMBERVALUE( COUNTIFS(Data!$F$2:$F$100000, B$2) & B$2 )
)
```

**Logic**: If no data exists for this indicator+year combination → blank.
Otherwise produce a composite number: `<total_country_count_for_that_year><year>`.
Because the year is appended as the last 4 digits, a MAX over the row picks the
year with the highest row count (ties broken by later year).

### AA column (Max / "global best year")

```
=NUMBERVALUE( RIGHT( MAX(B3:Z3), 4 ) )
```

Extracts the 4-digit year from the winning composite number.

**Python equivalent**:
```python
# For each indicator_short:
counts = data[data.indicator_short == ind].groupby('year').size()
best_year = counts.idxmax()  # year with most countries
```

---

## 5. Query_Max_County_Year Sheet (the Control Panel)

### 5a. Inputs (row 2)

| Cell | Content |
|---|---|
| B2 | **Selected country name** (e.g. `"Peru"`) — the single user input |
| B3 | Country code: `=INDEX(Ref!D6:D273, MATCH(B2, Ref!C6:C273, 0))` |
| Q2 | Country's income group: `=INDEX(Ref!F6:F225, MATCH(B3, Ref!D6:D225, 0))` |
| P2 | Income group short code: `=INDEX(Ref!Q5:Q8, MATCH(Q2, Ref!P5:P8, 0))` |
| V2 | Country's region: `=INDEX(Ref!E6:E225, MATCH(B3, Ref!D6:D225, 0))` |
| AA2 | Region aggregate code: `=INDEX(Ref!D228:D273, MATCH(V2, Ref!C228:C273, 0))` |
| AC2 | Benchmarking mode toggle: `"Income Group"` or `"Regional"` |

### 5b. Indicator Rows (rows 4–33, one row per indicator)

| Column | Header (row 3) | Formula / Logic |
|---|---|---|
| B | Sector | Static sector name (e.g. "Agriculture") |
| C | Indicator name | Full indicator name |
| D | Polarity | `"*"` = **negative** (lower is better), blank = **positive** (higher is better) |
| F | Master Col Name | `=INDEX(Ref!N6:N50, MATCH(C<row>, Ref!M6:M50, 0))` → `indicator_short` code |
| E | coln | `=SUBSTITUTE(ADDRESS(1, MATCH(D<r>&F<r>, Master2_Max_County_Year!A2:EE2, 0), 4), "1", "")` — resolves the Excel column letter of this indicator in the Master2_Max_County_Year sheet |
| G | Min Year | `=IFERROR(1/(1/MINIFS(Data!F, Data!D, country_code, Data!C, indicator_short)), "")` — earliest year with data for this country+indicator |
| H | Max Year | Same pattern with `MAXIFS` — latest year |
| I | Selected Year | `=IF(J<r> > 80, H<r>, ">2010")` — use the max year if ≥80 countries have data for it; otherwise fall back to ">2010" |
| J | Count (max year) | `=COUNTIFS(Data!C, indicator_short, Data!F, max_year, Data!G, ">0")` |
| K | Best year global | `=XLOOKUP(F<r>, best_year_global!A2:A50, best_year_global!AA2:AA50)` |
| L | Count (best year global) | `=COUNTIFS(Data!C, indicator_short, Data!F, best_year_global)` |
| M | **Indicator Value** (country) | `=AVERAGEIFS(Data!G, Data!C, indicator_short, Data!D, country_code, Data!F, selected_year)` |
| N | Indicator Value (income group mean) | `=AVERAGEIFS(Data!G, Data!C, ind, Data!F, selected_year, Data!I, income_group)` |
| O | Indicator Value (regional mean) | `=AVERAGEIFS(Data!G, Data!C, ind, Data!F, selected_year, Data!H, region)` |
| P | **Percentile Rank (World)** | `=100 * INDEX(Master2_Max_County_Year!<matrix>, MATCH(country_code, …), MATCH(polarity & "PR_" & indicator_short, …))` — pulls the pre-computed percentile rank from Master2_Max_County_Year |
| Q | Best year (for income group) | `= K<r>` (same as global best year) |
| R | Count (income group) | Countries in same income group with data at best year |
| S | Mean (income group) | `=AVERAGEIFS(Data!G, Data!I, income_group, Data!C, ind, Data!F, selected_year)` |
| T | **Worst performer (income group)** | If polarity = `"*"`: `MAXIFS` over Master2_Max_County_Year column (filtered to income group); else `MINIFS` |
| U | **Best performer (income group)** | Reverse of T: if polarity = `"*"`: `MINIFS`; else `MAXIFS` |
| V | Best year (regional) | `= K<r>` |
| W | Count (regional) | Countries in same region with data at best year |
| X | Mean (regional) | `=AVERAGEIFS(…, Data!H, region, …)` |
| Y | Worst performer (regional) | Same MAXIFS/MINIFS pattern filtered by region |
| Z | Best performer (regional) | Reverse of Y |
| AA | **World worst performer (corrected)** | Caps the raw worst performer against the max of the regional and income-group worst values — see formula below |
| AB | World worst performer (raw) | If polarity = `"*"`: `MAX` of entire Master2 column; else `MIN` |
| AC | **Benchmarking Score** | See §5c |
| AD | Score (clamped) | `=IF(OR(AC<r> < 0, AC<r> > 1), "N/A", AC<r>)` |
| AE–AH | Income group means | `=100 * AVERAGEIF(Master2_Max_County_Year!D3:D222, <income_group>, <indicator_PR_column>)` — mean percentile rank for LIC, HIC, UMI, LMI |
| AI | Regional mean | `=100 * AVERAGEIF(Master2_Max_County_Year!C3:C222, <region>, <indicator_PR_column>)` |

### 5c. Benchmarking Score Formula (column AC)

```
=IFERROR(
    IF( AC$2 = "Regional",
        (AA<r> - M<r>) / (AA<r> - Z<r>),
        IF( AC$2 = "Income Group",
            (AA<r> - M<r>) / (AA<r> - U<r>),
            "NA"
        )
    ),
    ""
)
```

**Interpretation**: A min-max normalisation where:
- Numerator = distance from the worst performer to the country's value
- Denominator = distance from the worst performer to the best performer
- Result 0 = worst, 1 = best

The comparison group (best/worst performer) is selected by `AC$2` ("Regional" or "Income Group").

### 5d. World Worst Performer Correction (column AA)

```
=IF( polarity = "*",
    IF( raw_worst < MAX(regional_worst, income_worst),
        MAX(regional_worst, income_worst),
        raw_worst
    ),
    IF( raw_worst > MIN(regional_worst, income_worst),
        MIN(regional_worst, income_worst),
        raw_worst
    )
)
```

This clips the global worst value so it doesn't exceed the worst within the
comparison groups, preventing score inversions.

---

## 6. Master2_Max_County_Year Sheet

**Purpose**: Build the country × indicator matrix using each country's own
best available year for the selected country (from column I in Query_Max_County_Year).

### Layout

- **Row 2** (header): alternating pairs — `indicator_short` (odd cols E, G, I, …)
  then `<polarity>PR_<indicator_short>` (even cols F, H, J, …)
- **Row 1**: populated by formula — the selected year for each indicator:
  `=XLOOKUP(E2, Query_Max_County_Year!F4:F33, Query_Max_County_Year!I4:I33)`.
  The adjacent cell resolves the polarity marker.
- **Column A** = country name, **B** = country code, **C** = region (from Ref), **D** = income group (from Ref)
- **Rows 3–222** = one row per country

### Value Columns (odd: E, G, I, …)

```
=IFERROR(
    AVERAGEIFS(
        Data!G$2:G$100000,        -- values
        Data!C$2:C$100000, E$2,   -- match indicator_short
        Data!D$2:D$100000, $B<r>, -- match country code
        Data!F$2:F$100000, E$1    -- match selected year
    ),
    ""
)
```

### Percentile Rank Columns (even: F, H, J, …)

```
=IF( E<r> = "", "",
    IF( LEFT(F$2, 1) = "*",
        1 - PERCENTRANK.INC(E$3:E$222, E<r>),
        PERCENTRANK.INC(E$3:E$222, E<r>)
    )
)
```

**Key logic**: If the indicator polarity is `"*"` (negative = lower is better),
the percentile rank is **inverted** (`1 - rank`) so that a high percentile
always means "good".

---

## 7. Master2 Sheet

Identical structure to `Master2_Max_County_Year` but uses the **global best year**
from `best_year_ global!AA` instead of the country-specific year.

### Row 1 year lookup

```
=XLOOKUP(E2, 'best_year_ global'!A3:A30, 'best_year_ global'!AA3:AA30)
```

### Value & PR columns: same AVERAGEIFS / PERCENTRANK.INC pattern as §6.

---

## 8. Output / Chart Sheets

### 8a. Tables Sheet

Pulls indicator values and income-group means for the selected country from
`Query_Max_County_Year` using `XLOOKUP` on indicator names. Organised into
four thematic groups (rows 3–10, 12–18, 20–25, 27–40) matching the sectors.

### 8b. Bar Chart_Global Sheet

Builds income-group comparison data for charting. For each indicator:
- Columns F–I pull the percentile rank for representative income-group countries
  (HIC, LMI, UMI, LIC) from `Master2_Max_County_Year` using INDEX/MATCH.
- Column J = selected region's value; Column K = selected country's value.

### 8c. Data for Graphs (R)

A flat 30-row table for external charting (R or Python):

| Column | Content |
|---|---|
| A | Group (sector) — looked up from Ref |
| B | Indicator (full name) |
| C | `indicator_short` — looked up from Ref |
| D | Benchmarking Score — `=ABS(XLOOKUP(C<r>, Query!F4:F33, Query!AC4:AC33))` |
| E | Percentile Rank — `=XLOOKUP(C<r>, Query!F4:F33, Query!P4:P33)` |

---

## 9. Indicator Polarity Reference

The `D` column in `Query_Max_County_Year` (rows 4–33) marks each indicator's
polarity. `"*"` means **negative** (lower values = better outcomes); blank
means **positive** (higher values = better outcomes).

| Indicator Short Name | Polarity | Meaning |
|---|---|---|
| `food_price_inflation` | `*` | Lower is better |
| `ipc_phase3_plus_population` | `*` | Lower is better |
| `agrifood_ghg_emissions_co2e` | `*` | Lower is better |
| `stunting_height_for_age_pct` | `*` | Lower is better |
| `crops_and_livestock_products_rice` | (blank) | Higher is better |
| `crops_and_livestock_products_cereals` | (blank) | Higher is better |
| `cereal_yield` | (blank) | Higher is better |
| `population%_unable_to_afford_health_ diet` | `*` | Lower is better |
| `consecutive_dry_days` | `*` | Lower is better |
| `days_heat_index_gt35c` | `*` | Lower is better |
| `total_ghg_emissions` | `*` | Lower is better |
| `ghg_excl_lulucf_per_capita_tco2e` | `*` | Lower is better |
| `exposure_to_droughts` | `*` | Lower is better |
| `flood_occurrence` | `*` | Lower is better |
| `ocean_health_index` | (blank) | Higher is better |
| `hazardous_air_exposure_pct` | `*` | Lower is better |
| `key_ecosystems_hectares` | (blank) | Higher is better |
| `marine_protected_areas` | (blank) | Higher is better |
| `protected_land_water_area_share` | (blank) | Higher is better |
| `civic_space_index` | (blank) | Higher is better |
| `insecure_in_neighborhood_pct` | `*` | Lower is better |
| `trust_most_people_pct` | (blank) | Higher is better |
| `confidence_in_elections_pct` | (blank) | Higher is better |
| `women_in_parliament_pct` | (blank) | Higher is better |
| `water_stress_withdrawal_ratio` | `*` | Lower is better |
| `safely_managed_drinking_water_pct` | (blank) | Higher is better |
| `safely_managed_sanitation_pct` | (blank) | Higher is better |
| `irrig_agri_water_use_eff_usd_m3` | (blank) | Higher is better |
| `water_availability_per_capita` | (blank) | Higher is better |
| `wetlands_loss_score` | `*` | Lower is better |

---

## 10. End-to-End Data Flow (Pipeline Summary)

```
┌─────────┐    ┌─────┐
│  Data   │───▶│ Ref │  (country code → region, income group)
│ (raw)   │    └──┬──┘
└────┬────┘       │
     │            │
     ▼            ▼
┌────────────────────┐
│ best_year_ global  │  Step 1: For each indicator, find the year with
│                    │          the most country coverage globally.
└────────┬───────────┘
         │
         ▼
┌──────────────────────────┐
│ Query_Max_County_Year    │  Step 2: For the selected country:
│  (control panel)         │   • Resolve country code, region, income group
│                          │   • Per indicator: find min/max year, selected year
│                          │   • Pull global best year from best_year_global
│                          │   • Compute indicator value, group means
│                          │   • Pull percentile rank from Master2_Max_County_Year
│                          │   • Compute benchmarking score
│                          │   • Compute income-group & regional means
└──────┬──────┬────────────┘
       │      │
       ▼      ▼
┌──────────────────┐  ┌─────────┐
│ Master2_Max_     │  │ Master2 │
│ County_Year      │  │         │
│ (country-year)   │  │(global- │
│                  │  │  year)  │
│ Per country ×    │  │ Same    │
│ indicator:       │  │ but uses│
│  • AVERAGEIFS    │  │ global  │
│    value         │  │ best yr │
│  • PERCENTRANK   │  └────┬────┘
│    (polarity-    │       │
│     aware)       │       │
└──────┬───────────┘       │
       │                   │
       ▼                   ▼
┌──────────────────────────────┐
│  Output Sheets               │
│  • Tables (formatted)        │
│  • Bar Chart_Global          │
│  • Data for Graphs (R)       │
└──────────────────────────────┘
```

---

## 12. Important Implementation Notes

1. **`indicator_short`** (column C in Data, column N in Ref) is the universal
   join key across all sheets. Always match on this, never on the full
   indicator name which may have slight variations.

2. **Polarity marker `"*"`** in `Query_Max_County_Year!D4:D33` controls:
   - PERCENTRANK inversion in the Master sheets
   - MAXIFS vs MINIFS swap for worst/best performer
   - Benchmarking score direction

3. **The "selected year" logic** has a coverage threshold of 80 countries.
   If the max year doesn't meet this, the workbook falls back to `">2010"`,
   which Excel uses as a comparison string in AVERAGEIFS (matching years > 2010).

4. **Master2_Max_County_Year** uses the **country-specific** selected year
   (from `Query_Max_County_Year!I`), while **Master2** uses the **global**
   best year (from `best_year_ global!AA`). Both produce percentile ranks,
   but the dashboard primarily reads from Master2_Max_County_Year.

5. **AVERAGEIFS** is used instead of simple lookups because a country may
   have multiple data points for the same indicator+year; the average
   handles this gracefully.

6. **The two-column pattern** in Master sheets (value column then PR column)
   repeats for all ~35 indicators, spanning columns E–BV.

7. **Benchmarking mode** (`AC$2`) switches between "Regional" and
   "Income Group" comparison. This changes which best/worst performers
   are used in the score denominator.
