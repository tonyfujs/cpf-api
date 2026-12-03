# CPF Data Analysis API

## Where this fits

This API is the **third of four repositories** behind the CPF diagnostics. Upstream,
the [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job publishes the
per-theme pins this service reads at startup, and again whenever a sync run publishes
new ones, built from the theme lists in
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
    pins -->|"read at startup, reloaded when the index changes"| api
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

The diagram still shows the single-theme chain, which runs until rollout step 2: three pins
built from `indicator-selection.yaml`. From step 2 the API reads the themes index, the shared
reference and two pins per theme, built from `themes.yaml`. All four copies of this diagram are
redrawn together at step 6
([design → Rollout](https://github.com/WB-DECIS/cpf-report/blob/claude/vigilant-mayer-k6q1po/specs/2026-09-25-multi-theme-design.md#rollout)).

> **The whole chain — contracts, environment variables, what to re-run when an indicator
> changes, and the known sharp edges — is documented once, in
> [cpf-report → System architecture](https://github.com/WB-DECIS/cpf-report#system-architecture).**
>
> The one most likely to bite you here: a successful sync render reaches a running API only
> at its next reload check, every `CPF_RELOAD_SECONDS` (default 300). Each process checks the
> themes index on its own, so for up to that long two processes can serve different runs.
> `cpf-report` loads its theme and indicator lists once per process: restart it after adding a
> theme or a sector.

## For git-backed deployments on PositConnect
Two git-backed Connect contents run this API, one per branch:

| Content | Tracks | `CPF_PIN_THEMES` |
|---|---|---|
| `dev-cpf-api` (DEV) | `DEV` | `<sync-owner>/dev_cpf_themes` |
| `cpf-api` (PROD) | `main` | `<sync-owner>/cpf_themes` |

The code is the same on both; only `CPF_PIN_THEMES` differs, because every other pin name comes from the index (see [Data pins on Connect](#data-pins-on-connect)).

Branch workflow: feature branch from `DEV` → PR into `DEV` (tests green) → Connect redeploys `dev-cpf-api` → check the DEV chain → PR `DEV` → `main` → `cpf-api` redeploys. Hotfixes: branch from `main`, PR into `main`, then merge `main` back into `DEV`. Both branches are to be protected (repository owner): PRs required, CODEOWNERS review.

`manifest.json` is regenerated on the feature branch and travels with the PRs. Run the following command and commit the output whenever an update changes what is deployed:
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

Indicator data comes from the **Data360 API** and the country reference from the **WB SDMX FMR API**. A standalone scheduled job — **cpf-data360-sync** (a sibling repo) — pulls both and publishes, for each theme listed in `cpf-indicator-selection`'s `themes.yaml`, two **pins**: `cpf_observations_<theme>` and `cpf_metadata_<theme>`. It also publishes the shared `cpf_country_reference` and, last, the themes index `cpf_themes`, which lists every other pin under the name it was written with. This API reads the index at startup and takes every other pin name from it — see [Where the pin names are defined](#where-the-pin-names-are-defined).

For local development, run that job to write a local folder board, then point this API at it (see step 4):

```bash
# in the cpf-data360-sync repo — writes the pins to its ./data/pins/
CPF_SELECTION_DIR=../cpf-indicator-selection CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

| Input (read by this API) | Purpose |
|---|---|
| `aggregation_exclusions.yaml` | Legacy mode only (`CPF_LEGACY_PINS=1`): indicators excluded from sector-level means. Themes carry this as `sector_mean: false` in their metadata pin. |
| `inputs/reference/*.json` | Recorded FMR reference (offline fixture for tests / `local_utils.py`) |

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `CPF_PINS_BOARD` | `folder` | `folder` → local board; `connect` → Posit Connect board |
| `CPF_PINS_FOLDER` | `data/pins` | Local board directory |
| `CPF_PIN_THEMES` | `tfujs/cpf_themes` | Name of the themes index pin. Every other pin name is read from the index. Use `cpf_themes` for a local folder board. |
| `CPF_RELOAD_SECONDS` | `300` | How often a running server checks the themes index and reloads the pins when it changed; `0` turns reloading off |
| `CPF_LEGACY_PINS` | *unset* | `1` → ignore the index and serve the single-theme pins below as theme `planet` (rollout only) |
| `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` | `tfujs/cpf_observations` / `tfujs/cpf_country_reference` / `tfujs/cpf_metadata` | The single-theme pins, read only when `CPF_LEGACY_PINS=1` |

Indicator-selection and fetch settings (`CPF_SELECTION_DIR`, `CPF_THEMES`, `CPF_TIME_FROM`) live with the sync job.

### 4. Run locally

Point the API at the pins board the sync job wrote (a local folder board for dev), then start it:

```bash
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins CPF_PIN_THEMES=cpf_themes uvicorn main:app --reload
```

Interim: until the multi-theme sync job ships, `cpf_themes` does not exist yet, and this command fails at startup with a `PinsError` for `cpf_themes`. Run today's sync job's folder board (bare pin names) in legacy mode instead:

```bash
CPF_LEGACY_PINS=1 CPF_PIN_OBSERVATIONS=cpf_observations CPF_PIN_REFERENCE=cpf_country_reference CPF_PIN_METADATA=cpf_metadata CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --reload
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

The deployed API reads its data from pins. Set `CPF_PINS_BOARD=connect` on both deployed contents so they read from a Connect pins board (the `pins` library reads `CONNECT_SERVER` / `CONNECT_API_KEY` from the environment). The pins are published by the scheduled **cpf-data360-sync** job under its own account — the DEV sync content with the prefix `dev_`, the PROD one without — and Connect creates every new pin visible to its owner only. So:

- on `dev-cpf-api` (tracks `DEV`): set `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes`, and after the first DEV sync render grant it viewer access to `dev_cpf_themes`, `dev_cpf_country_reference`, and each theme's `dev_cpf_observations_<theme>` and `dev_cpf_metadata_<theme>`;
- on `cpf-api` (tracks `main`): set `CPF_PIN_THEMES=<sync-owner>/cpf_themes`, and grant it viewer access to `cpf_themes`, `cpf_country_reference`, and each theme's `cpf_observations_<theme>` and `cpf_metadata_<theme>`.

The grants are manual on both contents. Nothing else differs between the two contents: every other pin name comes from the index.

Startup fails if the API cannot read the index or the reference. A theme whose pins it cannot read — typically because access has not been granted yet — is logged at ERROR and left out of `/themes`; startup fails only when no theme loads.

**Reloading.** While it runs, each API process checks the version of the themes index every `CPF_RELOAD_SECONDS` (default 300) and reloads every pin when the version changed, so a sync render needs no restart. It also reloads while a listed theme failed to load last time, so a theme appears within one interval of its grant. A theme whose new pins cannot be read keeps the pins loaded before; if the index or the reference cannot be read, the whole reload is skipped and retried at the next check. Each pin is read at the version the index names (`*_version`), so a theme's observations and metadata always come from the same sync run. An index without versions, written before the sync recorded them, is read at the latest version of each pin. Successful reloads are logged at WARNING, with each theme's `generated_at`.

**Legacy mode.** With `CPF_LEGACY_PINS=1` the API ignores the index and serves the single-theme pins named by `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` as theme `planet`, with the sector-mean exclusions from `aggregation_exclusions.yaml` (names not in the selection are logged at WARNING and ignored). It exists only so this API can ship before the multi-theme sync job. Without the flag a missing index fails startup; legacy mode is never inferred.

**Deploy order** ([design → Rollout](https://github.com/WB-DECIS/cpf-report/blob/claude/vigilant-mayer-k6q1po/specs/2026-09-25-multi-theme-design.md#rollout)):

Each step runs on `dev-cpf-api` first, is checked in the DEV app, then is promoted: PR `DEV` → `main` for code, the same variables and grants on `cpf-api` for configuration.

1. Set `CPF_LEGACY_PINS=1` on the content, keeping today's `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`, then merge the theme-aware API into its branch (`DEV` for `dev-cpf-api`, `main` for `cpf-api`). Set the variable before the merge: the redeploy it triggers fails to start without an index otherwise. Calls without `theme` behave as before.
2. After the multi-theme sync job has rendered on the same chain: grant the content viewer access to the new pins — on DEV, `dev_cpf_themes`, `dev_cpf_country_reference`, `dev_cpf_observations_planet`, `dev_cpf_metadata_planet`; on PROD, `cpf_themes`, `cpf_observations_planet`, `cpf_metadata_planet` — the existing `cpf_country_reference` grant carries over only if the PROD index's `reference_pin` names the pin `cpf-api` already reads, otherwise grant that too. Set `CPF_PIN_THEMES` (`<sync-owner>/dev_cpf_themes` on DEV, `<sync-owner>/cpf_themes` on PROD); remove `CPF_LEGACY_PINS`; restart. If startup fails after the switch, set `CPF_LEGACY_PINS=1` again and restart — the legacy pins and the legacy `CPF_PIN_*` variables stay in place until the step-6 cleanup.
3. For each theme added later: it is listed on `DEV` first. After the DEV sync render, grant `dev-cpf-api` viewer access to its two new `dev_*` pins, wait for it to reload (up to `CPF_RELOAD_SECONDS`), restart the DEV app and check; after promotion and the PROD render, do the same for `cpf-api` with the unprefixed pins.

# What is this API about

## Overview and outputs

This API implements a **country-level benchmarking framework** for sets of development indicators grouped into **themes** (Planet today, Infrastructure next), each with its own list in `cpf-indicator-selection`. Planet covers 26 indicators across four sectors: Agriculture, Climate change, Environment, and Water. Every request is computed on one theme's data only.

Given a target country, the API answers the question: *how does this country perform on each indicator relative to its peers?* — comparing against **both** its income group and its region in a single call.

### Endpoints

| Endpoint | Description |
|---|---|
| `GET /themes` | Returns the themes served, in tab order (`theme_id`, `theme_name`, `order`, `generated_at`). A theme whose pins have never been readable is absent. |
| `GET /get_data?country=<ISO3>[&theme=<id>]` | Full analysis for one country in one theme (default `planet`). Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below) and a top-level `theme` echo. 404 if the country has no data in the theme. |
| `GET /indicators[?theme=<id>]` | Returns one theme's indicators (default `planet`) in list order (`short_name`, `full_name`, `sector`, `direction`, `sub_category`, `label`, `theme`). |
| `GET /regions` | Returns the region abbreviation table (`region_id`, `region_name`). |
| `GET /income_groups` | Returns the income group abbreviation table (`income_group_id`, `income_group_name`). |
| `GET /countries[?country_code=<ISO3>]` | Returns the country reference table. Optionally filtered to a single ISO-3 country. |

An unknown `theme` on `/get_data` or `/indicators` returns **422** with `{"detail": "Unknown theme '<x>'. Valid themes: <ids, comma-separated, in order>"}`, for example `Valid themes: planet, infrastructure`.

### `/get_data` output

The endpoint takes a country code and an optional theme, and computes comparisons against **both** income group and region in one response. It returns a JSON object with a `theme` key (the theme served) and four tables:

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

Fetching Data360 observations and the FMR reference, and publishing the pins, is done by the standalone **cpf-data360-sync** repo (a scheduled Posit Connect Quarto job), decoupled from this API. This repo only *reads* the pins. See that repo for the pipeline (`cpf_sync/`), the pin contract, and deployment/scheduling.

- **`src/pin_store.py`** — the `pins`-backed read seam here: `load_registry(get_board())` loads the themes index, the shared reference and each theme's pins (`board_folder` locally, `board_connect` on Posit Connect, chosen by `CPF_PINS_BOARD`). At load, each theme's `region_code` / `income_group_code` are replaced by the shared reference's, so every theme uses the same peer groups.

### Where the pin names are defined

The API takes **one** pin name from its configuration — the themes index, `THEMES_PIN` in [`src/pin_store.py`](src/pin_store.py):

```python
THEMES_PIN = os.getenv("CPF_PIN_THEMES", "tfujs/cpf_themes")
```

Every other name — the shared reference and each theme's observations and metadata — is read from inside the index and used **verbatim**, at the version the index names next to it. The [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job writes the index with the names exactly as it wrote the pins: `<owner>/cpf_…` on Connect, bare `cpf_…` on a folder board (pins rejects bare names on Connect and qualified names on a folder board). The default is owner-qualified for Connect; for a local folder board set `CPF_PIN_THEMES=cpf_themes`.

The legacy constants `OBS_PIN` / `REF_PIN` / `META_PIN` (`CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`, owner-qualified `tfujs/…` defaults) are read only in legacy mode (`CPF_LEGACY_PINS=1`).

### `main.py` — FastAPI application

Builds the theme registry from pins at startup (`load_registry(get_board())`), calls `data_inputs.configure()` to populate the region/income lookups, and keeps everything the endpoints serve in one `_State` object, `_state`: the registry (the shared country reference and `{theme_id: ThemeSnapshot}`, in tab order) and the `/themes`, `/regions` and `/income_groups` records. While the server runs, a thread started by the app's lifespan calls `_reload_once()` every `CPF_RELOAD_SECONDS`; when `reload_registry()` returns new pins, it builds a new `_State` and swaps it in as one assignment. Each request reads `_state` once, so it never mixes two loads. Each `/get_data` and `/indicators` request runs on one theme's snapshot, so themes that share a sector name or a `short_name` never mix. Exposes the six endpoints above and uses `_serialize()` to recursively convert numpy/pandas types to JSON-safe Python types.

### `src/data_inputs.py` — reference parsing & classification

FMR reference parsing plus classification helpers (no Excel, no static catalogue):

- `load_country_reference(payloads)` — merges the five FMR structures into the country reference DataFrame (`country_code`, `country_name`, `region_code`, `region`, `income_group_code`, `income_group`). `payloads_from_dir()` reads the recorded `inputs/reference/*.json` for tests/offline use.
- `configure(ref)` — populates `REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `VALID_REGIONS`, `VALID_INCOME_GROUPS` **in place** from the reference (so `from ... import` bindings stay live).
- `_attach_classification_codes(data, ref)` — attaches `region_code` / `income_group_code` to observations by `country_code`.
- `sector_mean_exclusions(indicator_metadata)` — a theme's indicators excluded from sector-level aggregates: those with `sector_mean: false` in its metadata pin.
- `load_aggregation_exclusions(path, valid_short_names)` — legacy mode only: reads `aggregation_exclusions.yaml`; names outside the selection are logged at WARNING and dropped.

### `src/utils.py` — pure formula functions

Ten stateless functions, each mirroring a specific Excel calculation. No file I/O, no global state.

- `get_best_year_for_indicator()` — selects the most appropriate data year for a given country and indicator. It uses the country's most recent year *if* more than 80 countries globally have data in that year; otherwise it falls back to averaging all post-2010 observations (the `">2010"` sentinel). An indicator flagged `most_recent: true` in its metadata pin always gets the country's most recent year.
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
        EP0["GET /themes"]
        EP1["GET /get_data?theme="]
        EP2["GET /indicators?theme="]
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

    subgraph "startup and reloads — pins + configure() into _state"
        RS["load_registry() / reload_registry() (pins)"]
        CFG["configure()"]
        TR["_state.theme_records"]
        IR["_state.registry.themes[theme].records"]
        RR["_state.region_records"]
        IGR["_state.income_group_records"]
        REFDF["_state.registry.ref"]
    end

    EP0 --> TR
    EP1 --> PP2
    EP1 --> SER
    EP2 --> IR
    EP3 --> RR
    EP4 --> IGR
    EP5 --> REFDF
    EP5 --> SER

    RS --> CFG
    RS --> TR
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
`main.py` calls `load_registry(get_board())` to load the themes index, the shared reference and each theme's observations, indicator metadata and selection from the pins, and builds the `/themes` record table directly from the returned themes; it then calls `data_inputs.configure(_ref)` to build the region/income lookups used by `/regions` and `/income_groups`. The pins themselves are produced by the standalone **cpf-data360-sync** job (see that repo), not by this API.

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
