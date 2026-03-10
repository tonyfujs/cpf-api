# Set up API and run locally
## 1. Create and activate the uv venv
`uv venv .venv`
`.venv\Scripts\activate`

## 2. Install dependencies
`uv pip install -r requirements.txt`

## 3. Run locally
`uvicorn main:app --reload`  

→ [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)  (interactive Swagger UI)

# Deploy to PositConnect
```
uv pip install rsconnect-python

rsconnect deploy fastapi \
  --server https://<your-connect-url> \
  --api-key <your-api-key> \
  --entrypoint main:app \
  .
```

# What is this API about

## Overview and outputs

This API implements a **country-level benchmarking framework** for ~30 development indicators spanning five thematic sectors: Agriculture, Climate Change, Environment, Social Development, and Water.

Given a target country and a benchmark type (`income_group` or `region`), the API answers the question: *how does this country perform on each indicator relative to its peers?*

The main endpoint (`GET /get_data`) returns four result sets:

| Key | Description |
|---|---|
| `tables` | The country's raw indicator value alongside the mean raw value of its benchmark peer group, at the most relevant data year. |
| `bar_chart` | The country's world percentile rank for each indicator, plus mean percentile ranks broken down by income group and by region, all computed at the year with the highest global data coverage. |
| `bar_chart_sector_means` | Sector-level averages of the percentile ranks above, giving a bird's-eye view of relative performance by theme. |
| `graphs` | A normalised **benchmarking score** (0–1) and a world **percentile rank** for each indicator, intended as the primary inputs for charting. |

Scores and ranks always account for indicator polarity: for "lower is better" indicators (e.g. GHG emissions), rankings are inverted so that a high score still means good performance.

## What happens under the hood

The calculations are a faithful Python re-implementation of the formula logic in the original GRID Excel workbook, spread across three source layers:

**`src/data_inputs.py`** — loads the raw Excel data into tidy DataFrames and provides static catalogues (indicator metadata, region/income-group mappings).

**`src/utils.py`** — pure formula functions, each mirroring a specific Excel calculation:

- `get_best_year_for_indicator()` — selects the most appropriate data year for a given country and indicator. It uses the country's most recent year *if* more than 80 countries globally have data in that year; otherwise it falls back to averaging all post-2010 observations (the `">2010"` sentinel).
- `get_global_best_year()` — finds the year with the highest global country coverage for each indicator, used as the reference year for the `bar_chart` output.
- `percentile_rank_inc()` / `directional_percentile_rank()` — reimplement Excel's `PERCENTRANK.INC`, then flip the result for "lower is better" indicators.
- `compute_world_worst_corrected()` — derives a capped "world worst" value that is guaranteed to sit on the correct side of both the country value and the benchmark best, avoiding a denominator flip in the score.
- `benchmarking_score()` — computes `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`, a min-max normalisation between the worst and best performers in the benchmark group.
- `build_percentile_rank_table()` — constructs the full country × indicator percentile-rank matrix used for group mean calculations.
- `group_mean_percentile()` — averages percentile ranks across all countries sharing the same income group or region (mirrors `AVERAGEIF` over the rank matrix).

**`src/analysis.py`** — single orchestration entry point (`preprocess_data()`) that calls the above utilities in the correct order for every indicator in the selection, assembles the four output DataFrames, and returns them as a dict.

### Worked example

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