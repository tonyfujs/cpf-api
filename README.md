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

Given a target country, the API answers the question: *how does this country perform on each indicator relative to its peers?* — comparing against **both** its income group and its region in a single call.

### Endpoints

| Endpoint | Description |
|---|---|
| `GET /get_data?country=<ISO3>` | Full analysis for one country. Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below). |
| `GET /indicators` | Returns the active indicator catalogue (`short_name`, `full_name`, `sub_category`), filtered by `indicators.yaml`. |
| `GET /regions` | Returns the region abbreviation table (`region_id`, `region_name`). |
| `GET /income_groups` | Returns the income group abbreviation table (`income_group_id`, `income_group_name`). |
| `GET /countries[?country_code=<ISO3>]` | Returns the country reference table. Optionally filtered to a single ISO-3 country. |

### `/get_data` output

The endpoint takes only a country code and computes comparisons against **both** income group and region in one response. It returns a JSON object with four keys:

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

- **Constants** — `INDICATOR_CATALOGUE` (list of 36 indicator definitions with `label` and `sub_category` fields), plus derived lookup dicts: `INDICATOR_DIRECTION`, `INDICATOR_SECTOR`, `INDICATOR_FULLNAME`, `INDICATOR_SUBCATEGORY`, `INDICATOR_LABEL`, `ALL_INDICATORS`. Region and income-group mappings (`REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `REGION_FULL_TO_ABBREV`, `INCOME_GROUP_FULL_TO_ABBREV`, `VALID_REGIONS`, `VALID_INCOME_GROUPS`) are derived at import time from the WB SDMX JSON files in `inputs/reference/`.
- `load_raw_data()` / `load_country_reference()` / `load_data()` — load the Excel workbook's *Data* and *Ref* sheets into tidy DataFrames.
- `load_indicator_selection()` — reads `indicators.yaml` and returns a flat, ordered list of active indicator short names (validated against the catalogue).
- `load_aggregation_exclusions()` — reads `aggregation_exclusions.yaml` and returns a set of indicator short names to exclude from sector-level aggregates.
- `build_indicator_metadata()` — returns a `{short_name: {full_name, sector, direction, sub_category, label}}` dict for all catalogue indicators, used by the v2 endpoint.

### `src/utils.py` — pure formula functions

Ten stateless functions, each mirroring a specific Excel calculation. No file I/O, no global state.

- `get_best_year_for_indicator()` — selects the most appropriate data year for a given country and indicator. It uses the country's most recent year *if* more than 80 countries globally have data in that year; otherwise it falls back to averaging all post-2010 observations (the `">2010"` sentinel).
- `percentile_rank_inc()` / `directional_percentile_rank()` — reimplement Excel's `PERCENTRANK.INC`, then flip the result for "lower is better" indicators.
- `compute_world_worst_corrected()` — derives a capped "world worst" value that is guaranteed to sit on the correct side of both the country value and the benchmark best, avoiding a denominator flip in the score.
- `benchmarking_score()` — computes `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`, a min-max normalisation between the worst and best performers in the benchmark group.
- `build_percentile_rank_table()` — constructs the full country × indicator percentile-rank matrix used for group mean calculations.
- `group_mean_percentile()` — averages percentile ranks across all countries sharing the same income group or region (mirrors `AVERAGEIF` over the rank matrix).
- `get_country_classification()` — looks up a country's region and income group from the reference table (mirrors Excel's `INDEX/MATCH` on the *Ref* sheet).

### `src/analysis2.py` — orchestration

The entry point is `preprocess_data_v2()`, which takes a country code and computes comparisons against **both** income group and region simultaneously. Internal helpers:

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
        EP2["GET /indicators"]
        EP3["GET /regions"]
        EP4["GET /income_groups"]
        EP5["GET /countries"]
        SER["_serialize()"]
    end

    subgraph "analysis2.py"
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
        IGA["INCOME_GROUP_ABBREV"]
    end

    EP1 --> PP2
    EP1 --> SER
    EP2 --> CAT
    EP3 --> RA
    EP4 --> IGA
    EP5 --> SER

    PP2 --> GCC
    PP2 -->|"× N"| GBY
    PP2 -->|"× N"| RCW2
    PP2 --> BPR
    BPR --> DPR
    DPR --> PRI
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
`main.py` calls `load_data()` → `load_raw_data()` + `load_country_reference()`, plus `load_indicator_selection()`, `load_aggregation_exclusions()`, and `build_indicator_metadata()` to prepare YAML configs and indicator metadata.

## Worked example

Suppose we call `GET /get_data?country=JOR` for **Jordan (JOR)**, classified as **Upper middle income** in the **Middle East & North Africa** region. We focus on one indicator: `water_stress_withdrawal_ratio` (higher = worse, so `direction = "lower_is_better"`). The same logic runs in parallel for every indicator in `indicators.yaml`.

**Step 1 — Country classification** (`get_country_classification`)

Resolves Jordan's reference row → `region_code = "MEA"`, `income_group_code = "UMC"`. These determine which peer pools are used downstream.

**Step 2 — Best year selection** (`get_best_year_for_indicator`)

Jordan's most recent data year for this indicator is **2021**. We check how many countries globally have data in 2021: say 110. Since 110 > 80, we use **2021** as Jordan's selected year. (If coverage were ≤ 80, we'd fall back to the `">2010"` sentinel and average all post-2010 observations.)

**Step 3 — Country value & comparison pool** (`resolve_country_window`)

Extracts Jordan's 2021 value and the pool of all other countries with 2021 data:

```
country_value = 0.72   # 72 % withdrawal ratio
```

**Step 4 — Global percentile rank** (`build_percentile_rank_table` → `directional_percentile_rank` → `percentile_rank_inc`)

Across the 120 countries with 2021 data, suppose 30 have a value ≤ 0.72:

```
raw_PR        = (30 − 1) / (120 − 1) = 0.244
directional_PR = 1 − 0.244 = 0.756     # inverted (lower_is_better)
                                       # → 75.6th percentile
```

Jordan scores better than ~76 % of the world on this indicator.

**Step 5 — Group-mean percentile ranks** (`compute_all_group_mean_percentiles` → `group_mean_percentile`)

For each of the four income groups and Jordan's region (MEA), we average the raw values of countries in that group at the same best year, then rank that mean against the global distribution. This produces columns like `mean_pr_UMC`, `mean_pr_LMC`, `mean_pr_MEA`, etc., feeding the `percentile_rank` table.

**Step 6 — Benchmarking scores** (`compute_benchmark_score` → `compute_world_worst_corrected` + `benchmarking_score`)

Computed twice — once against income group (UMC), once against region (MEA). Suppose for income group:
- Best performer in UMC (lowest withdrawal ratio): **0.05**
- Raw world worst (highest withdrawal ratio globally): **1.10**

`compute_world_worst_corrected` caps the world worst so it stays on the correct side of both `country_value` and `benchmark_best`:

```
world_worst_corrected = max(1.10, 0.72, 0.05) = 1.10   # already on the correct side
score = (1.10 − 0.72) / (1.10 − 0.05) = 0.38 / 1.05 ≈ 0.36
```

A score of **0.36** means Jordan is about 36 % of the way from the worst to the best performer in its income group. The same calculation runs again with the MEA peer pool to produce a region-benchmarked score.

**Step 7 — Sector-mean assembly** (`_build_sector_means_v2` → `classify_relative_performance`)

Sub-category-weighted sector means are computed across percentile ranks (averaged within each sub-category first, then across sub-categories) and `classify_relative_performance` tags Jordan as `beat_both` / `beat_region` / `beat_income_group` / `beat_none` per sector.

**Step 8 — Final response** (`preprocess_data_v2`)

The above values feed into the four output keys:
- `values` — Jordan's `country_value = 0.72` plus mean raw values for both UMC and MEA peer groups.
- `percentile_rank` — Jordan's `country_pr = 75.6` plus group-mean PRs for all four income groups and MEA.
- `percentile_rank_sector_mean` — sub-category-weighted sector PRs (0–100), plus the `country_relative_performance` tag.
- `distance` — two rows for `water_stress_withdrawal_ratio`: one with `benchmark_type = "income_group"` and `benchmarking_score ≈ 0.36`, one with `benchmark_type = "region"`.
