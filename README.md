# CPF Data Analysis API

## For git-backed deployments on PositConnect
Run the following command, commit and push the output after each update that needs to be published:
`rsconnect write-manifest fastapi --overwrite --python .venv/Scripts/python.exe --entrypoint main:app .`

## Setup

### 1. Create and activate the virtual environment

```bash
uv venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
uv pip install -r requirements.txt
```

### 3. Place input files

The following files must be present before starting the server:

| File | Purpose |
|---|---|
| `inputs/GRID_Master_*.xlsx` | Source data workbook (gitignored — never committed) |
| `indicators.yaml` | Selects which of the 36 catalogue indicators are active |
| `aggregation_exclusions.yaml` | Indicators excluded from sector-level mean calculations |

### 4. Run locally

```bash
uvicorn main:app --reload
```

> [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)  (interactive Swagger UI)

# Deploy to Posit Connect

The deploy commands read server URL and API key from your shell environment. Add them to your `~/.bash_profile` (suffixed `_INT` / `_EXT` for internal and external instances):

```bash
# Posit Connect — Internal
export CONNECT_SERVER_INT="https://w0lxdrconn01.worldbank.org"
export CONNECT_API_KEY_INT="<your-internal-api-key>"

# Posit Connect — External
export CONNECT_SERVER_EXT="https://w0lxdshyprd1c01.worldbank.org"
export CONNECT_API_KEY_EXT="<your-external-api-key>"
```

Then deploy to the target instance:

```bash
uv pip install rsconnect-python

# Internal
rsconnect deploy fastapi \
  --server "$CONNECT_SERVER_INT" \
  --api-key "$CONNECT_API_KEY_INT" \
  --entrypoint main:app \
  .

# External
rsconnect deploy fastapi \
  --server "$CONNECT_SERVER_EXT" \
  --api-key "$CONNECT_API_KEY_EXT" \
  --entrypoint main:app \
  .
```

# What is this API about

## Overview and outputs

This API implements a **country-level benchmarking framework** for up to 36 development indicators (configurable via `indicators.yaml`) spanning five thematic sectors: Agriculture, Climate Change, Environment, Social Development, and Water.

Given a target country and a benchmark type (`income_group` or `region`), the API answers the question: *how does this country perform on each indicator relative to its peers?*

### Endpoints

| Endpoint | Description |
|---|---|
| `GET /get_data?country=<ISO3>&benchmark=<income_group\|region>` | v1 analysis for one country against a single benchmark type. Returns four result sets (see below). |
| `GET /v2/get_data?country=<ISO3>` | v2 analysis for one country. Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below). |
| `GET /indicators` | Returns the active indicator catalogue (`short_name`, `full_name`, `sub_category`), filtered by `indicators.yaml`. |
| `GET /regions` | Returns the region abbreviation table (`region_id`, `region_name`). |

### `/get_data` output (v1)

The endpoint returns a JSON object with four keys:

| Key | Description |
|---|---|
| `tables` | The country's raw indicator value alongside the mean raw value of its benchmark peer group, at the most relevant data year. |
| `bar_chart` | The country's world percentile rank for each indicator, plus mean percentile ranks broken down by income group and by region, all computed at the year with the highest global data coverage. |
| `bar_chart_sector_means` | Sector-level averages of the percentile ranks above, giving a bird's-eye view of relative performance by theme. Indicators listed in `aggregation_exclusions.yaml` are excluded from these means. |
| `graphs` | A normalised **benchmarking score** (0–1) and a world **percentile rank** for each indicator, intended as the primary inputs for charting. |

### `/v2/get_data` output (v2)

The v2 endpoint takes only a country code (no benchmark selector) and computes comparisons against **both** income group and region in one response. It returns a JSON object with four keys:

| Key | Description |
|---|---|
| `values` | The country's raw indicator value alongside mean raw values for both income group **and** region peers, at the country's best data year. Includes indicator `label` metadata. |
| `percentile_rank` | The country's percentile rank plus group-mean percentile ranks for all four income groups and the country's region, at the country's best year. Includes `sub_category` and `label` fields. |
| `percentile_rank_sector_mean` | Sub-category-weighted sector-level mean percentile ranks (0–100 scale). Includes `income_group` (3-letter code) and `country_relative_performance` classification (`beat_both`, `beat_region`, `beat_income_group`, or `beat_none`). |
| `distance` | Benchmarking scores (0–1) for each indicator, computed for **both** `income_group` and `region` benchmark types (two rows per indicator). |

Scores and ranks always account for indicator polarity: for "lower is better" indicators (e.g. GHG emissions), rankings are inverted so that a high score still means good performance.

## What happens under the hood

The calculations are a faithful Python re-implementation of the formula logic in the original GRID Excel workbook, spread across four source layers:

### `main.py` — FastAPI application

Loads the Excel data and YAML configuration files once at startup. Exposes the four endpoints listed above and uses `_serialize()` to recursively convert all numpy/pandas types to JSON-safe Python types before returning responses.

### `src/data_inputs.py` — I/O and catalogues

All Excel I/O, YAML configuration loading, and static catalogue definitions:

- **Constants** — `INDICATOR_CATALOGUE` (list of 36 indicator definitions with `label` and `sub_category` fields), plus derived lookup dicts: `INDICATOR_DIRECTION`, `INDICATOR_SECTOR`, `INDICATOR_FULLNAME`, `INDICATOR_SUBCATEGORY`, `INDICATOR_LABEL`, `ALL_INDICATORS`. Region and income-group mappings (`REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `REGION_FULL_TO_ABBREV`, `INCOME_GROUP_FULL_TO_ABBREV`, `VALID_REGIONS`, `VALID_INCOME_GROUPS`) are derived at import time from the WB SDMX JSON files in `inputs/reference/`. `VALID_BENCHMARK_TYPES` remains a fixed `["region", "income_group"]`.
- `load_raw_data()` / `load_country_reference()` / `load_data()` — load the Excel workbook's *Data* and *Ref* sheets into tidy DataFrames.
- `load_indicator_selection()` — reads `indicators.yaml` and returns a flat, ordered list of active indicator short names (validated against the catalogue).
- `load_aggregation_exclusions()` — reads `aggregation_exclusions.yaml` and returns a set of indicator short names to exclude from sector-level aggregates.
- `build_indicator_metadata()` — returns a `{short_name: {full_name, sector, direction, sub_category, label}}` dict for all catalogue indicators, used by the v2 endpoint.

### `src/utils.py` — pure formula functions

Ten stateless functions, each mirroring a specific Excel calculation. No file I/O, no global state.

- `get_best_year_for_indicator()` — selects the most appropriate data year for a given country and indicator. It uses the country's most recent year *if* more than 80 countries globally have data in that year; otherwise it falls back to averaging all post-2010 observations (the `">2010"` sentinel).
- `get_global_best_year()` — finds the year with the highest global country coverage for each indicator, used as the reference year for the `bar_chart` output.
- `get_country_value()` — looks up the mean indicator value for a country in a given year (mirrors Excel's `AVERAGEIFS`).
- `percentile_rank_inc()` / `directional_percentile_rank()` — reimplement Excel's `PERCENTRANK.INC`, then flip the result for "lower is better" indicators.
- `compute_world_worst_corrected()` — derives a capped "world worst" value that is guaranteed to sit on the correct side of both the country value and the benchmark best, avoiding a denominator flip in the score.
- `benchmarking_score()` — computes `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`, a min-max normalisation between the worst and best performers in the benchmark group.
- `build_percentile_rank_table()` — constructs the full country × indicator percentile-rank matrix used for group mean calculations.
- `group_mean_percentile()` — averages percentile ranks across all countries sharing the same income group or region (mirrors `AVERAGEIF` over the rank matrix).
- `get_country_classification()` — looks up a country's region and income group from the reference table (mirrors Excel's `INDEX/MATCH` on the *Ref* sheet).

### `src/analysis.py` — v1 orchestration

The main entry point is `preprocess_data()`, which accepts a country code, benchmark type, and optional indicator selection / aggregation exclusions. It delegates to a set of focused internal helpers:

| Function | Role |
|---|---|
| `_validate_and_classify()` | Validates inputs and resolves the country's region, income group, and benchmark column. |
| `_resolve_country_window()` | Resolves the country value and comparison pool for one indicator — handles both single-year and post-2010 averaging. |
| `_build_tables_row()` | Builds one *Tables* output row: country value vs. benchmark group mean. |
| `_build_bar_chart_row()` | Builds one *Bar Chart* output row: country PR and group-mean PRs at the global best year. |
| `_build_graphs_row()` | Builds one *Graphs* output row: benchmarking score and world percentile rank. |
| `_build_sector_means()` | Computes sector-level mean percentile ranks from the per-indicator bar chart rows. |
| `_to_df()` | Converts a list of row dicts to a sorted DataFrame. |

Data discovery helpers are also available: `get_available_countries()`, `get_available_indicators()`, `get_available_regions()`, `get_available_income_groups()`.

### `src/analysis2.py` — v2 orchestration

The v2 entry point is `preprocess_data_v2()`, which takes a country code and computes comparisons against **both** income group and region simultaneously (no benchmark selector needed). Internal helpers:

| Function | Role |
|---|---|
| `_build_sector_means_v2()` | Sub-category-weighted sector means with `income_group` and `country_relative_performance` columns. |
| `_to_df()` | Converts a list of row dicts to a sorted DataFrame. |

### `src/utils2.py` — v2 helper functions

Higher-level pure functions that compose primitives from `utils.py`:

| Function | Role |
|---|---|
| `resolve_country_window()` | Extracts country value and comparison pool for one indicator/year. Handles single-year and post-2010 averaging. |
| `build_global_percentile_rank_table()` | Thin wrapper around `build_percentile_rank_table` that pre-filters None/sentinel years. |
| `compute_all_group_mean_percentiles()` | Mean PRs for all 4 income groups + the focal country's region in a single call. |
| `classify_relative_performance()` | Compares country PR against region and income-group means → returns `"beat_both"`, `"beat_region"`, `"beat_income_group"`, or `"beat_none"`. |
| `compute_benchmark_score()` | Computes benchmarking score from a pool DataFrame (wraps `compute_world_worst_corrected` + `benchmarking_score`). |

## Function call graph

The diagram below shows how the modules and functions connect at request time. Edges labelled **× N** indicate calls that happen once per indicator in the selection.



```mermaid
graph TD
    subgraph "main.py"
        EP1["GET /get_data"]
        EP4["GET /v2/get_data"]
        EP2["GET /indicators"]
        EP3["GET /regions"]
        SER["_serialize()"]
    end

    subgraph "analysis.py (v1)"
        PP["preprocess_data()"]
        VC["_validate_and_classify()"]
        RCW["_resolve_country_window()"]
        BTR["_build_tables_row()"]
        BBR["_build_bar_chart_row()"]
        BGR["_build_graphs_row()"]
        BSM["_build_sector_means()"]
        TDF["_to_df()"]
    end

    subgraph "analysis2.py (v2)"
        PP2["preprocess_data_v2()"]
        BSM2["_build_sector_means_v2()"]
        TDF2["_to_df()"]
    end

    subgraph "utils2.py"
        RCW2["resolve_country_window()"]
        AGMP["compute_all_group_mean_percentiles()"]
        CRP["classify_relative_performance()"]
        CBS["compute_benchmark_score()"]
    end

    subgraph "utils.py"
        GCC["get_country_classification()"]
        GBY["get_best_year_for_indicator()"]
        GGY["get_global_best_year()"]
        BPR["build_percentile_rank_table()"]
        DPR["directional_percentile_rank()"]
        PRI["percentile_rank_inc()"]
        GMP["group_mean_percentile()"]
        CWW["compute_world_worst_corrected()"]
        BS["benchmarking_score()"]
    end

    subgraph "data_inputs.py"
        LIS["load_indicator_selection()"]
        LAE["load_aggregation_exclusions()"]
        BIM["build_indicator_metadata()"]
        LD["load_data()"]
        LRD["load_raw_data()"]
        LCR["load_country_reference()"]
        CAT["INDICATOR_CATALOGUE"]
        RA["REGION_ABBREV"]
    end

    EP1 --> PP
    EP1 --> SER
    EP4 --> PP2
    EP4 --> SER
    EP2 --> CAT
    EP3 --> RA

    PP --> VC
    VC --> GCC
    PP -->|"× N"| GBY
    PP -->|"× N"| GGY
    PP --> BPR
    BPR --> DPR
    DPR --> PRI
    PP -->|"× N"| RCW
    PP -->|"× N"| BTR
    PP -->|"× N"| BBR
    BBR --> GMP
    PP -->|"× N"| BGR
    BGR --> DPR
    BGR --> CWW
    BGR --> BS
    PP --> TDF
    PP --> BSM
    BSM --> TDF

    PP2 --> GCC
    PP2 -->|"× N"| GBY
    PP2 -->|"× N"| RCW2
    PP2 --> BPR
    PP2 -->|"× N"| AGMP
    PP2 --> BSM2
    PP2 -->|"× N"| CBS
    PP2 --> TDF2
    BSM2 --> CRP
    AGMP --> GMP
    CBS --> CWW
    CBS --> BS

    LD --> LRD
    LD --> LCR
```

**Startup loading** (happens once when the server starts):
`main.py` calls `load_data()` → `load_raw_data()` + `load_country_reference()`, plus `load_indicator_selection()`, `load_aggregation_exclusions()`, and `build_indicator_metadata()` to prepare YAML configs and indicator metadata for both v1 and v2 endpoints.

## Worked example

Suppose we request data for **Jordan (JOR)** benchmarked against its **income group** (Upper middle income) on the indicator `water_stress_withdrawal_ratio` (higher = worse, so `direction = "lower_is_better"`).

**Step 1 — Best year selection** (`get_best_year_for_indicator`)

Jordan's most recent data year for this indicator is **2021**. We check how many countries globally have data in 2021: say 110. Since 110 > 80, we use **2021** as Jordan's selected year.

**Step 2 — Country value** (`get_country_value`)

We look up Jordan's value for `water_stress_withdrawal_ratio` in 2021:

```
country_value = 0.72   # 72 % withdrawal ratio
```

**Step 3 — Global best year** (`get_global_best_year`)

Across all countries and all years, 2020 has the highest number of observations for this indicator. The `bar_chart` output will therefore use **2020** as the reference year for group comparisons.

**Step 4 — Percentile rank** (`percentile_rank_inc` + `directional_percentile_rank`)

At 2021, the full distribution of values across all countries is collected. Suppose there are 120 countries with data and 30 of them have a value ≤ 0.72:

```
raw_PR = (30 − 1) / (120 − 1) = 0.244
```

Because `direction = "lower_is_better"`, the rank is inverted:

```
directional_PR = 1 − 0.244 = 0.756   →  75.6th percentile
```

Jordan scores better than ~76 % of the world on this indicator.

**Step 5 — Benchmark best & worst** (`compute_world_worst_corrected`)

Within Upper middle income countries, suppose:
- Best performer (lowest withdrawal ratio): **0.05**
- Raw world worst (highest withdrawal ratio globally): **1.10**

`compute_world_worst_corrected` caps the world worst so it is always worse than both the country value and the benchmark best:

```
world_worst_corrected = max(1.10, 0.72, 0.05) = 1.10   # already on correct side
```

**Step 6 — Benchmarking score** (`benchmarking_score`)

```
score = (world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)
      = (1.10 − 0.72) / (1.10 − 0.05)
      = 0.38 / 1.05
      ≈ 0.36
```

A score of **0.36** means Jordan is about 36 % of the way from the worst to the best performer in its income group — indicating room for improvement.

**Step 7 — Assembly** (`preprocess_data`)

The above values feed into the four output DataFrames:
- `tables` receives `country_value = 0.72` and the income-group mean raw value.
- `bar_chart` receives `country_pr = 75.6` along with mean PRs for each income group and region at 2020.
- `graphs` receives `benchmarking_score = 0.36` and `percentile_rank = 75.6`.
