# CPF Data Analysis API

## Where this fits

This API is the **third of four repositories** behind the CPF Planet diagnostics. Upstream,
the [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job publishes the three
pins this service reads at startup, built from the indicator list in
[`cpf-indicator-selection`](https://github.com/WB-DECIS/cpf-indicator-selection). Downstream,
the [`cpf-report`](https://github.com/WB-DECIS/cpf-report) Shiny app is the only consumer of
these endpoints.

<!-- Diagram mirrored from cpf-report/README.md — update all four repos together. -->

```mermaid
flowchart LR
    subgraph ext["External sources"]
        direction TB
        d360[("Data360 API")]
        fmr[("WB SDMX FMR")]
    end

    sel["cpf-indicator-selection<br/>indicator-selection.yaml"]
    sync["cpf-data360-sync<br/>scheduled Quarto job"]
    pins[("Connect pins board<br/>3 pins")]
    api["cpf-api<br/>FastAPI"]
    rep["cpf-report<br/>R / Shiny app"]
    user(["Browser"])

    sel -->|"raw.githubusercontent, main branch"| sync
    d360 -->|"observations"| sync
    fmr -->|"country reference"| sync
    sync -->|"writes on every render"| pins
    pins -->|"read ONCE at API startup"| api
    api -->|"HTTPS + Authorization: Key"| rep
    rep --> user

    classDef repo fill:#5DA5DA,stroke:#2d6a9f,color:#fff
    classDef store fill:#BFBD3B,stroke:#8a881f,color:#000
    classDef extsrc fill:#eeeeee,stroke:#999999,color:#000
    classDef here fill:#a32c1f,stroke:#5c180f,color:#fff,stroke-width:3px
    class sel,sync,api,rep repo
    class pins store
    class d360,fmr extsrc
    class api here
```

> **The whole chain — contracts, environment variables, what to re-run when an indicator
> changes, and the known sharp edges — is documented once, in
> [cpf-report → System architecture](https://github.com/WB-DECIS/cpf-report#system-architecture).**
>
> The one most likely to bite you here: **this service reads the pins once, at process
> start** (`main.py:43`). A successful sync render does not reach a running API until the
> Connect content is restarted.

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

### 3. Populate the data pins

Indicator data comes from the **Data360 API** and the country reference from the **WB SDMX FMR API**. A standalone scheduled job — **cpf-data360-sync** (a sibling repo) — pulls both and publishes them as three **pins** this API reads at startup: `cpf_observations`, `cpf_country_reference`, `cpf_metadata`. (These names are defined in the code at `src/pin_store.py` — see [Where the pin names are defined](#where-the-pin-names-are-defined).)

For local development, run that job to write a local folder board, then point this API at it (see step 4):

```bash
# in the cpf-data360-sync repo — writes the three pins to its ./data/pins/
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

| Input (read by this API) | Purpose |
|---|---|
| `aggregation_exclusions.yaml` | Indicators excluded from sector-level mean calculations |
| `inputs/reference/*.json` | Recorded FMR reference (offline fixture for tests / `local_utils.py`) |

Key environment variables: `CPF_PINS_BOARD` (`folder` default / `connect`), `CPF_PINS_FOLDER` (local board dir, default `data/pins`), and the pin-name overrides `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` (set to the qualified `<owner>/<pin>` names when reading a Connect board). Indicator-selection and fetch settings (`CPF_INDICATOR_YAML`, `CPF_PILLAR`, `CPF_TIME_FROM`) now live with the sync job.

### 4. Run locally

Point the API at the pins board the sync job wrote (a local folder board for dev), then start it:

```bash
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --reload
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

### Data pins on Connect

The deployed API reads its data from pins. Set `CPF_PINS_BOARD=connect` on the deployed content so it reads from a Connect pins board (the `pins` library reads `CONNECT_SERVER` / `CONNECT_API_KEY` from the environment). The pins are published by the scheduled **cpf-data360-sync** job. Because that job owns the pins under its own content identity, grant this API viewer access to the three pins and set `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` to the qualified `<sync-owner>/<pin>` names.

# What is this API about

## Overview and outputs

This API implements a **country-level benchmarking framework** for a set of development indicators (configurable via the enriched `indicator-selection.yaml`). The current iteration covers the 26 "planet"-pillar indicators across four thematic sectors: Agriculture, Climate change, Environment, and Water. (Social Development is planned for a later iteration.)

Given a target country, the API answers the question: *how does this country perform on each indicator relative to its peers?* — comparing against **both** its income group and its region in a single call.

### Endpoints

| Endpoint | Description |
|---|---|
| `GET /get_data?country=<ISO3>` | Full analysis for one country. Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below). |
| `GET /indicators` | Returns the active indicators (`short_name`, `full_name`, `sector`, `direction`, `sub_category`, `label`), as selected by the enriched `indicator-selection.yaml`. |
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

Indicator data is pulled from the **Data360 API** by the standalone **cpf-data360-sync** job and stored as **pins**; this API reads those pins and applies the benchmarking calculations — a faithful Python re-implementation of the original GRID Excel formula logic (documented in `docs/excel-logic.md`).

### Data acquisition — the cpf-data360-sync job

Fetching Data360 observations and the FMR reference, and publishing the three pins, is done by the standalone **cpf-data360-sync** repo (a scheduled Posit Connect Quarto job), decoupled from this API. This repo only *reads* the pins. See that repo for the pipeline (`cpf_sync/`), the pin contract, and deployment/scheduling.

- **`src/pin_store.py`** — the `pins`-backed read seam here: `read_snapshot(get_board())` loads the three pins (`board_folder` locally, `board_connect` on Posit Connect, chosen by `CPF_PINS_BOARD`).

### Where the pin names are defined

The three pin names live in **exactly one place** — [`src/pin_store.py`](src/pin_store.py) (lines 32–34) — as module-level constants, each overridable by an environment variable:

```python
OBS_PIN  = os.getenv("CPF_PIN_OBSERVATIONS", "tfujs/cpf_observations")
REF_PIN  = os.getenv("CPF_PIN_REFERENCE",    "tfujs/cpf_country_reference")
META_PIN = os.getenv("CPF_PIN_METADATA",     "tfujs/cpf_metadata")
```

These constants are the **single source of truth** for the pin names: `read_snapshot()` / `write_snapshot()` reference them, and no other file hard-codes the strings. `main.py` reads the pins via `read_snapshot(get_board())` at startup and never touches the names directly. To read differently-named pins — e.g. the qualified `<owner>/<pin>` names a Connect board uses — set the `CPF_PIN_*` env vars; no code change is needed.

The defaults are **owner-qualified** (`tfujs/…`), because that is how a Posit Connect board addresses a pin. The [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job that *writes* these pins defaults to the **unqualified** names (`cpf_observations`, …) — correct for its side, since Connect qualifies a pin by its publishing account. Reading a local folder board written by that job therefore needs the `CPF_PIN_*` overrides; see [cpf-report → Verifying the chain locally](https://github.com/WB-DECIS/cpf-report#verifying-the-chain-locally).

### `main.py` — FastAPI application

Reads the snapshot from pins once at startup (`read_snapshot(get_board())`) into `_data` / `_ref` / `_indicators` / `_indicator_metadata`, then calls `data_inputs.configure(_ref)` to populate the region/income lookups. Exposes the five endpoints above and uses `_serialize()` to recursively convert numpy/pandas types to JSON-safe Python types.

### `src/data_inputs.py` — reference parsing & classification

FMR reference parsing plus classification helpers (no Excel, no static catalogue):

- `load_country_reference(payloads)` — merges the five FMR structures into the country reference DataFrame (`country_code`, `country_name`, `region_code`, `region`, `income_group_code`, `income_group`). `payloads_from_dir()` reads the recorded `inputs/reference/*.json` for tests/offline use.
- `configure(ref)` — populates `REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `VALID_REGIONS`, `VALID_INCOME_GROUPS` **in place** from the reference (so `from ... import` bindings stay live).
- `_attach_classification_codes(data, ref)` — attaches `region_code` / `income_group_code` to observations by `country_code`.
- `load_aggregation_exclusions(path, valid_short_names)` — reads `aggregation_exclusions.yaml` → a set of indicators excluded from sector-level aggregates, validated against the active selection.

### `src/utils.py` — pure formula functions

Ten stateless functions, each mirroring a specific Excel calculation. No file I/O, no global state.

- `get_best_year_for_indicator()` — selects the most appropriate data year for a given country and indicator. It uses the country's most recent year *if* more than 80 countries globally have data in that year; otherwise it falls back to averaging all post-2010 observations (the `">2010"` sentinel).
- `percentile_rank_inc()` / `directional_percentile_rank()` — reimplement Excel's `PERCENTRANK.INC`, then flip the result for "lower is better" indicators.
- `compute_world_worst_corrected()` — derives a capped "world worst" value that is guaranteed to sit on the correct side of both the country value and the benchmark best, avoiding a denominator flip in the score.
- `benchmarking_score()` — computes `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`, a min-max normalisation between the worst and best performers in the benchmark group.
- `build_percentile_rank_table()` — constructs the full country × indicator percentile-rank matrix used for group mean calculations.
- `group_mean_percentile()` — averages percentile ranks across all countries sharing the same income group or region (mirrors `AVERAGEIF` over the rank matrix).
- `get_country_classification()` — looks up a country's region and income group from the reference table (mirrors Excel's `INDEX/MATCH` on the *Ref* sheet).

### `src/analysis.py` — orchestration

The entry point is `preprocess_data()`, which takes a country code and computes comparisons against **both** income group and region simultaneously. Internal helpers:

| Function | Role |
|---|---|
| `_build_sector_means()` | Sub-category-weighted sector means with `income_group` and `country_relative_performance` columns. |
| `_to_df()` | Converts a list of row dicts to a sorted DataFrame. |

### `src/benchmarking.py` — benchmarking helper functions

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

    subgraph "analysis.py"
        PP2["preprocess_data()"]
        BSM2["_build_sector_means()"]
        TDF2["_to_df()"]
    end

    subgraph "benchmarking.py"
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

    subgraph "startup — pins + configure()"
        RS["read_snapshot() (pins)"]
        CFG["configure()"]
        IR["_indicator_records"]
        RR["_region_records"]
        IGR["_income_group_records"]
        REFDF["_ref"]
    end

    EP1 --> PP2
    EP1 --> SER
    EP2 --> IR
    EP3 --> RR
    EP4 --> IGR
    EP5 --> REFDF
    EP5 --> SER

    RS --> CFG
    RS --> IR
    RS --> REFDF
    CFG --> RR
    CFG --> IGR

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
```

**Startup loading** (happens once when the server starts):
`main.py` calls `read_snapshot(get_board())` to load the observations, reference, indicator metadata and selection from the pins, then `data_inputs.configure(_ref)` to build the region/income lookups and the `/indicators`, `/regions`, `/income_groups` record tables. The pins themselves are produced by the standalone **cpf-data360-sync** job (see that repo), not by this API.

## Worked example

Suppose we call `GET /get_data?country=JOR` for **Jordan (JOR)**, classified as **Upper middle income** in the **Middle East & North Africa** region. We focus on one indicator: `water_stress_withdrawal_ratio` (higher = worse, so `direction = "lower_is_better"`). The same logic runs in parallel for every indicator in the selection.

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

**Step 7 — Sector-mean assembly** (`_build_sector_means` → `classify_relative_performance`)

Sub-category-weighted sector means are computed across percentile ranks (averaged within each sub-category first, then across sub-categories) and `classify_relative_performance` tags Jordan as `beat_both` / `beat_region` / `beat_income_group` / `beat_none` per sector.

**Step 8 — Final response** (`preprocess_data`)

The above values feed into the four output keys:
- `values` — Jordan's `country_value = 0.72` plus mean raw values for both UMC and MEA peer groups.
- `percentile_rank` — Jordan's `country_pr = 75.6` plus group-mean PRs for all four income groups and MEA.
- `percentile_rank_sector_mean` — sub-category-weighted sector PRs (0–100), plus the `country_relative_performance` tag.
- `distance` — two rows for `water_stress_withdrawal_ratio`: one with `benchmark_type = "income_group"` and `benchmarking_score ≈ 0.36`, one with `benchmark_type = "region"`.
