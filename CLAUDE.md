# CLAUDE.md

## Repository Overview

This repository re-implements the logic of a GRID benchmarking workbook as clean, modular Python functions, then exposes the results through a thin FastAPI layer.

Indicator data comes from the **World Bank Data360 API** (`https://data360api.worldbank.org`), and the list of indicators + their metadata comes from an **enriched indicator-selection YAML** (`WB-DECIS/cpf-indicator-selection`). A standalone **refresh job** — the sibling **cpf-data360-sync** repo — pulls Data360 observations and the FMR country reference, then publishes them as **pins** — two per theme, plus a shared country reference and a themes index; this API reads those pins at startup, reloads them when the index changes, and serves each theme separately. The original Excel-formula logic is documented in `docs/excel-logic.md` and faithfully replicated in `utils.py`/`benchmarking.py`.

## Architecture

The codebase follows a strict 3-layer architecture. Always respect the dependency direction: lower layers must never import from upper layers. Data acquisition (fetching Data360 + FMR and publishing the pins) lives in the separate **cpf-data360-sync** repo; this repo only *reads* the pins.

```
inputs/reference/*.json    # Recorded FMR reference (offline fixture for tests / local_utils)
data/pins/                 # Local pins board (gitignored) — written by cpf-data360-sync, read here

src/
  data_inputs.py      # Layer 1 – FMR parsing, configure() seam, classification
  pin_store.py        # Layer 1 – pins read seam (local board / Posit Connect)
  utils.py            # Layer 2 – Pure functions: shared formula reimplementations
  benchmarking.py     # Layer 2 – Pure functions: benchmarking helpers
  analysis.py         # Layer 3 – Orchestration: runs full analysis for one country

main.py               # FastAPI app: loads the theme registry at startup, reloads it, wraps preprocess_data()
```

### Layer responsibilities

**Data acquisition (separate repo)** – fetching Data360 + FMR and publishing the pins (per theme `cpf_observations_<theme>` + `cpf_metadata_<theme>`, the shared `cpf_country_reference`, and the `cpf_themes` index, written last) is done by the standalone **cpf-data360-sync** job. This repo only reads them; see that repo for the pipeline and the pin contract.

**`src/pin_store.py`** – read seam over the `pins` library. `board_folder` locally, `board_connect` on Posit Connect (env `CPF_PINS_BOARD`). `load_registry` reads the themes index named by `THEMES_PIN` (`CPF_PIN_THEMES`, default `tfujs/cpf_themes`), then the shared reference and one `ThemeSnapshot` per theme, using the pin names the index lists **verbatim**, at the versions it names (`*_version`; the latest when an older index names none). A theme whose pins cannot be read is logged at ERROR and listed in `Registry.failed`: skipped at startup, kept at its previous snapshot on a reload; an unreadable index or reference, or zero themes, fails startup. `reload_registry(board, current)` returns a fresh registry when the index version changed or a theme failed last time, else `None` (always `None` in legacy mode). At load each theme's `region_code` / `income_group_code` are dropped and re-attached from the shared reference, and its sector-mean exclusions come from `sector_mean: false` in its metadata. `CPF_LEGACY_PINS=1` (rollout only) instead serves the single-theme pins `OBS_PIN` / `REF_PIN` / `META_PIN` (`CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`) as theme `planet` through `read_snapshot` (`write_snapshot` is retained only for its round-trip test).

**`src/data_inputs.py`** – FMR reference parsing + classification helpers (no Excel):
- `load_country_reference(payloads)` → country classification reference DataFrame
- `payloads_from_dir(dir)` → the five FMR payloads read from `inputs/reference/` (tests/offline)
- `configure(ref)` → populate `REGION_ABBREV` / `INCOME_GROUP_ABBREV` / `VALID_*` globals in place
- `_attach_classification_codes(data, ref)` → attach region/income codes to observations
- `sector_mean_exclusions(indicator_metadata)` → a theme's sector-aggregate exclusion set (`sector_mean: false`)
- `load_aggregation_exclusions(path, valid_short_names)` → legacy-mode exclusion set from `aggregation_exclusions.yaml`; unknown names are logged at WARNING and dropped

Indicator metadata (`{short_name: {direction, sector, full_name, sub_category, label, sector_mean, most_recent}}`; pins written before `most_recent` lack it, read as `false`), the ordered selection, and the `/indicators` records (in list order) are read from each theme's `cpf_metadata_<theme>` pin (produced by cpf-data360-sync).

**`src/utils.py`** – pure functions with no I/O, each replicating an Excel formula or pattern:
- Best-year selection (`get_best_year_for_indicator`)
- Percentile rank (`percentile_rank_inc`, `directional_percentile_rank`)
- Benchmarking score (`benchmarking_score`, `compute_world_worst_corrected`)
- Group aggregations (`group_mean_percentile`, `build_percentile_rank_table`)
- Reference lookups (`get_country_classification`)

**`src/benchmarking.py`** – pure benchmarking helpers:
- `resolve_country_window` (country best-year resolution)
- `compute_all_group_mean_percentiles` (mean PRs across all income groups + focal region)
- `compute_benchmark_score` (end-to-end score given country + group members)
- `classify_relative_performance`

**`src/analysis.py`** – single orchestration entry point:
- `preprocess_data(data, ref, country_code, indicators, indicator_metadata, aggregation_exclusions)` → dict of 4 DataFrames
  - `"values"` – country value + group means at country best year
  - `"percentile_rank"` – global PR + group-mean PRs at country best year
  - `"percentile_rank_sector_mean"` – sub-category-weighted sector means of PR columns (0-100)
  - `"distance"` – benchmarking scores (income_group + region)

**`main.py`** – FastAPI app:
- Loads the theme registry at startup (`load_registry(get_board())`), calls `data_inputs.configure()`, and keeps what the endpoints serve in one frozen `_state` (`_State`: the registry plus the `/themes`, `/regions`, `/income_groups` records), built by `_build_state()`. A lifespan thread calls `_reload_once()` every `CPF_RELOAD_SECONDS` (default 300, `0` = off) and swaps `_state` as one assignment; endpoints read `_state` once per request. `configure()` reruns only when the reference version changes (it empties the maps for a moment)
- Endpoints: `GET /themes`, `/get_data?country=<ISO3>&theme=<id>`, `/indicators?theme=<id>`, `/regions`, `/income_groups`, `/countries`. `theme` defaults to `planet`; an unknown theme returns 422 (`Unknown theme '<x>'. Valid themes: …`); `/get_data` echoes a top-level `theme`; `/indicators` adds `theme` to each record as it serves it (the stored records are not modified)
- `_serialize()` helper converts numpy/pandas types to JSON-safe Python types

## Development Setup

```bash
# Create and activate virtual environment (uv recommended)
uv venv
source .venv/bin/activate

# Install dependencies
uv pip install -r requirements.txt

# 1. Populate a local pins board by running the cpf-data360-sync job (in that repo):
#    CPF_SELECTION_DIR=../cpf-indicator-selection CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline

# 2. Run the API against that board
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins CPF_PIN_THEMES=cpf_themes uvicorn main:app --reload

# Interim, until the multi-theme sync job ships: cpf_themes does not exist yet, and the
# command above fails at startup with a PinsError for cpf_themes. Run today's sync job's
# folder board (bare pin names) in legacy mode instead:
#    CPF_LEGACY_PINS=1 CPF_PIN_OBSERVATIONS=cpf_observations CPF_PIN_REFERENCE=cpf_country_reference CPF_PIN_METADATA=cpf_metadata CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --reload
```

Swagger UI is available at http://127.0.0.1:8000/docs once the server is running.

Key environment variables: `CPF_PINS_BOARD` (`folder` default / `connect`), `CPF_PINS_FOLDER` (local board dir, default `data/pins`), `CPF_PIN_THEMES` (the themes index pin, default `tfujs/cpf_themes`; `cpf_themes` for a local folder board), `CPF_RELOAD_SECONDS` (how often a running server checks the index and reloads, default 300; `0` = off), and `CPF_LEGACY_PINS=1` (rollout only: serve the single-theme pins named by `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` as theme `planet`, with `aggregation_exclusions.yaml`). All are read in `src/pin_store.py`. On Posit Connect: `CPF_PINS_BOARD=connect` + `CONNECT_SERVER` + `CONNECT_API_KEY` (the latter two read by the `pins` library). Indicator-selection and fetch settings (`CPF_SELECTION_DIR`, `CPF_THEMES`, `CPF_TIME_FROM`) live with the cpf-data360-sync job.

## Key Domain Concepts

**Indicators**: sustainability/development metrics selected via the enriched YAML. They are grouped into **themes** (Planet, Infrastructure, …), each with its own list, pins and snapshot; Planet covers 26 indicators across 4 sectors (Agriculture, Climate change, Environment, Water). An indicator is identified by `(theme, short_name)`: two themes may share a `short_name` or a sector name without mixing. Each has a `direction`: `"higher_is_better"` or `"lower_is_better"`, which flips the percentile rank.

**Best year logic**: For a given country and indicator, the "best year" is the most recent year that country has data, *provided* at least 80 countries globally also have data in that year. If not, the sentinel `">2010"` is used and the analysis averages all post-2010 observations for that country. An indicator flagged `most_recent: true` in its metadata skips both rules and always uses the country's most recent year (peers are compared in that year).

**Benchmark types**: A country is compared against peers in the same `"income_group"` (High income, Low income, Lower middle income, Upper middle income) or the same `"region"` (8 World Bank regions).

**Percentile rank**: Uses the Excel `PERCENTRANK.INC` formula — `(count of values ≤ target − 1) / (n − 1)`. Ranks are inverted for `"lower_is_better"` indicators.

**Benchmarking score**: `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`. The world worst is capped so it always sits on the correct side of both the country value and benchmark best.

## Adding or Modifying Indicators

1. Add the indicator to its theme's file `themes/<id>.yaml` (upstream `WB-DECIS/cpf-indicator-selection`, consumed by cpf-data360-sync) under a sector's `indicators:` with `short_name`, `dataset_id` (Data360 `DATABASE_ID`), `indicator_id`, `full_name`, `group` (→ sub_category), `direction`, and `label`; add `sector_mean: false` to keep it out of its sector's mean, `dimensions` to pick one Data360 series when it returns several, and `most_recent: true` to always use the country's most recent value. A new theme also needs an entry in `themes.yaml`.
2. Resolve `dataset_id` from the Data360 metadata endpoint — it is **not** the code prefix (e.g. `AG_SH_OFFFR` lives in `WB_AFS`). The **cpf-data360-sync** job performs this resolution when it builds the pins.
3. Re-run the **cpf-data360-sync** job to republish the pins. The running API picks them up at its next reload check (`CPF_RELOAD_SECONDS`, default 300); no restart is needed. For a new theme, grant the API viewer access to its two new pins; it appears within one interval of the grant. No changes to `utils.py`, `benchmarking.py`, or `analysis.py` here are needed unless the formula logic differs.

## Deployment

The API is deployed to **Posit Connect** using `rsconnect-python`. Deployment metadata lives in `rsconnect-python/cpf-api.json`. See `README.md` for the deployment command.

The pins the API reads are written by the **cpf-data360-sync** job (a scheduled Connect Quarto job publishing to a Connect pins board); the API reads them via `CPF_PINS_BOARD=connect` and `CPF_PIN_THEMES`, and needs viewer access to the index, the reference and every theme's two pins (Connect creates each pin owner-only). Two git-backed contents run the same code: `dev-cpf-api` tracks `DEV` with `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes` (and reads the `dev_*` pins the index lists), `cpf-api` tracks `main` with `CPF_PIN_THEMES=<sync-owner>/cpf_themes`. Branch workflow: feature branch from `DEV` → PR into `DEV` → check the DEV chain → PR `DEV` → `main`; hotfixes branch from `main` and are merged back into `DEV`. README → "Data pins on Connect" has legacy mode (`CPF_LEGACY_PINS=1`) and the deploy order. See the cpf-data360-sync repo for its deployment and scheduling.

## Claude Skills

Reusable Claude Code skills live in `.claude/skills/`. Each skill has a `skill.md` (trigger conditions + guidance) and optional `references/` files for deeper coverage.

### `quarto-expert`

**Location:** `.claude/skills/quarto-expert/`

**Triggers when:** the user mentions `.qmd`, Quarto, wants to create or convert a Quarto document, configure YAML front matter, set up code chunks (knitr/jupyter), write Revealjs slides, or work with Quarto extensions, Lua filters, cross-references, callout blocks, or project structure.

**Reference files:**
- `references/extensions-and-filters.md` — installing extensions, writing Lua filters, custom shortcodes, `_extension.yml` structure
- `references/theming.md` — custom SCSS themes for HTML and Revealjs, built-in Bootswatch/Revealjs theme lists, key SCSS variables
- `references/projects.md` — `_quarto.yml` project types (website, book), freeze/cache strategy, profile-based config, shared metadata inheritance, listing pages

## Notes and Known Issues

See `QUESTIONS.md` for documented discrepancies between the Python output and the original Excel calculations. The main known issue concerns `best_year_global`: counting empty cells in coverage may produce slightly different year selections than the Excel equivalent.

See `docs/excel-logic.md` for a full reference of the Excel workbook structure, sheet inventory, and formula logic. This is the primary resource for understanding the source calculations without opening the Excel file.

## Unit Testing

### Test Infrastructure

Add test dependencies to a `requirements-dev.txt`:

```
pytest>=8.0
pytest-cov>=5.0
httpx>=0.27
```

`httpx` is required by FastAPI's `TestClient` (Starlette 0.37+ default transport). Install with:

```bash
uv pip install -r requirements-dev.txt
```

### Directory Structure

```
tests/
    conftest.py              # Shared fixtures: sample DataFrames, ref tables
    test_utils.py            # Pure function tests (highest priority)
    test_benchmarking.py     # Benchmarking helper tests
    test_analysis.py         # Orchestration tests with synthetic data
    test_main.py             # API endpoint tests via TestClient
    test_data_inputs.py      # Catalogue validation, YAML loader tests
```

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov=main --cov-report=term-missing

# Run a specific file
pytest tests/test_utils.py

# Run a single test
pytest tests/test_utils.py::test_percentile_rank_inc_basic -v

# Filter by keyword
pytest -k "benchmarking_score"
```

### Fixture Strategy

The Excel file is gitignored and **must never be required by tests**. All test data is constructed programmatically as pandas DataFrames matching the schemas of `load_raw_data()` and `load_country_reference()`.

**Core fixture pattern** (`tests/conftest.py`):

```python
import pandas as pd
import pytest

@pytest.fixture
def sample_data():
    """
    Minimal tidy DataFrame matching load_raw_data() schema.
    3 countries, 2 indicators, 2 years — enough to exercise
    best-year logic, percentile rank, and benchmarking score.
    """
    rows = [
        ("Env", "Full A", "ind_a", "AAA", "Alpha", 2018, 10.0, "Region1", "High income"),
        ("Env", "Full A", "ind_a", "BBB", "Beta",  2018, 20.0, "Region1", "Low income"),
        ("Env", "Full A", "ind_a", "CCC", "Gamma", 2018, 30.0, "Region2", "Low income"),
        ("Env", "Full A", "ind_a", "AAA", "Alpha", 2015, 8.0,  "Region1", "High income"),
        ("Env", "Full A", "ind_a", "BBB", "Beta",  2015, 18.0, "Region1", "Low income"),
        ("Water", "Full B", "ind_b", "AAA", "Alpha", 2019, 5.0,  "Region1", "High income"),
        ("Water", "Full B", "ind_b", "BBB", "Beta",  2019, 15.0, "Region1", "Low income"),
        ("Water", "Full B", "ind_b", "CCC", "Gamma", 2019, 25.0, "Region2", "Low income"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region", "income_group",
    ])

@pytest.fixture
def sample_ref():
    """Minimal reference DataFrame matching load_country_reference() schema."""
    return pd.DataFrame([
        {"country_code": "AAA", "country_name": "Alpha", "region": "Region1", "income_group": "High income"},
        {"country_code": "BBB", "country_name": "Beta",  "region": "Region1", "income_group": "Low income"},
        {"country_code": "CCC", "country_name": "Gamma", "region": "Region2", "income_group": "Low income"},
    ])
```

**Fixture design principles:**

- Keep fixtures small (3–5 countries, 2–3 indicators, 2–3 years). Every value should be hand-chosen so expected output can be computed on paper.
- Always include both a `"higher_is_better"` and a `"lower_is_better"` indicator to cover direction-flip logic.
- Include at least two distinct `region` and `income_group` values so group-mean functions have non-trivial input.
- For the `">2010"` fallback path, create a fixture where the country's max year has ≤80 countries with data (threshold is strict `> 80`).
- For `analysis.py` integration tests, prefer using real indicator short names from `INDICATOR_CATALOGUE` (e.g., `"cereal_yield"`, `"water_stress_withdrawal_ratio"`) so catalogue lookups work without mocking.

### Testing Patterns by Layer

#### 1. `test_utils.py` — Pure Functions (Highest Priority)

Test with exact hand-computed expected values. These are the most valuable tests because every formula must match Excel exactly.

```python
from src.utils import percentile_rank_inc, directional_percentile_rank, benchmarking_score

def test_percentile_rank_inc_basic():
    vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert percentile_rank_inc(vals, 1.0) == 0.0      # min
    assert percentile_rank_inc(vals, 5.0) == 1.0      # max
    assert percentile_rank_inc(vals, 3.0) == 0.5      # median

def test_percentile_rank_inc_single_value():
    assert percentile_rank_inc(pd.Series([42.0]), 42.0) == 0.0

def test_percentile_rank_inc_empty():
    assert np.isnan(percentile_rank_inc(pd.Series([], dtype=float), 1.0))

def test_directional_lower_is_better_inverts():
    vals = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    raw = percentile_rank_inc(vals, 2.0)                    # 0.25
    inv = directional_percentile_rank(vals, 2.0, "lower_is_better")
    assert inv == pytest.approx(1.0 - raw)                  # 0.75

def test_benchmarking_score_midpoint():
    score = benchmarking_score(
        country_value=50.0, benchmark_best=100.0,
        world_worst_corrected=0.0, direction="higher_is_better",
    )
    assert score == pytest.approx(0.5)

def test_benchmarking_score_nan_on_missing():
    assert np.isnan(benchmarking_score(None, 1.0, 0.0, "higher_is_better"))
```

**Edge case coverage table** — every function in `utils.py` must cover these:

| Function | Required edge cases |
|---|---|
| `percentile_rank_inc` | empty series, single element, NaN values in series, target outside range, duplicate values |
| `directional_percentile_rank` | both direction values, NaN propagation from empty input |
| `benchmarking_score` | zero denominator → NaN, None inputs → NaN, score exactly 0 and 1, score outside [0,1] → NaN |
| `compute_world_worst_corrected` | world worst already on correct side, world worst needs capping, both directions |
| `get_best_year_for_indicator` | no data → None, >80 countries → year, ≤80 countries → `">2010"`, `most_recent=True` → year whatever the coverage |
| `get_country_classification` | known country, unknown country → `{region: None, income_group: None}` |
| `group_mean_percentile` | no matching group → None, single-member group, NaN values in series |
| `build_percentile_rank_table` | `">2010"` year skipped, None year skipped, normal year processed |

#### 2. `test_analysis.py` — Orchestration

Test `preprocess_data` end-to-end with synthetic fixtures. Focus on output shape and key invariants rather than exact values (exact values are validated at the `utils.py` / `benchmarking.py` level).

```python
def test_preprocess_data_returns_four_keys(sample_data, sample_ref):
    result = preprocess_data(sample_data, sample_ref, "AAA",
                                indicators=[...], indicator_metadata={...})
    assert set(result.keys()) == {"values", "percentile_rank", "percentile_rank_sector_mean", "distance"}
```

#### 3. `test_main.py` — API Endpoints

Patch module-level `_data` and `_ref` to avoid Excel dependency:

```python
from unittest.mock import patch

@pytest.fixture
def client(sample_data, sample_ref):
    with patch("main._data", sample_data), \
         patch("main._ref", sample_ref), \
         patch("main._indicators", ["cereal_yield"]), \
         patch("main._aggregation_exclusions", set()):
        from fastapi.testclient import TestClient
        from main import app
        yield TestClient(app)

def test_get_data_returns_200(client):
    resp = client.get("/get_data", params={"country": "AAA"})
    assert resp.status_code == 200
```

Test `_serialize()` directly for type conversion edge cases:

```python
def test_serialize_nan():
    from main import _serialize
    assert _serialize(float("nan")) is None

def test_serialize_numpy_int():
    from main import _serialize
    assert _serialize(np.int64(42)) == 42
    assert isinstance(_serialize(np.int64(42)), int)
```

#### 4. `test_data_inputs.py` — Catalogue Validation

Validate structural integrity of constants without the Excel file:

```python
from src.data_inputs import INDICATOR_CATALOGUE, INDICATOR_DIRECTION, ALL_INDICATORS

def test_catalogue_has_36_indicators():
    assert len(INDICATOR_CATALOGUE) == 36

def test_every_indicator_has_valid_direction():
    for ind in INDICATOR_CATALOGUE:
        assert ind["direction"] in {"higher_is_better", "lower_is_better"}

def test_derived_dicts_consistent_with_catalogue():
    for ind in INDICATOR_CATALOGUE:
        assert INDICATOR_DIRECTION[ind["short_name"]] == ind["direction"]
```

Test YAML loaders with `tmp_path`:

```python
def test_load_indicator_selection_rejects_unknown(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("Fake:\n  - nonexistent_indicator\n")
    with pytest.raises(ValueError, match="Unknown indicator"):
        load_indicator_selection(p)
```

### Handling NaN, None, and Sentinel Values

This codebase uses three distinct "missing" representations. Tests must handle each correctly:

| Representation | Where used | Assert with |
|---|---|---|
| `None` | `get_best_year_for_indicator`, `group_mean_percentile` when no data | `assert result is None` |
| `np.nan` | `percentile_rank_inc` on empty input, `benchmarking_score` on missing inputs | `assert np.isnan(result)` |
| `">2010"` (string) | `get_best_year_for_indicator` fallback sentinel | `assert result == ">2010"` |

Always use `pytest.approx` for floating-point comparisons:

```python
assert result == pytest.approx(0.75, abs=1e-9)
```

### Excel Parity Verification

The strongest regression tests encode known Excel cell values. When you have access to the Excel file, extract reference values and hard-code them:

```python
def test_percentile_rank_matches_excel():
    """
    Excel reference: Bar Chart_Global!F12 for cereal_yield, year 2018.
    PERCENTRANK.INC over 147 countries yields 0.589041... for PER.
    """
    vals = pd.Series([...])  # extracted values from Excel
    assert percentile_rank_inc(vals, 4500.0) == pytest.approx(0.589041, abs=1e-4)
```

Even 5–10 such reference-value tests across key functions provides strong regression protection. Store reference values as comments or in `tests/fixtures/` as small CSVs (never the full Excel file).

### Coverage Expectations

| Module | Target | Rationale |
|---|---|---|
| `src/utils.py` | 95%+ | Pure functions, fully testable, highest value |
| `src/benchmarking.py` | 90%+ | Pure benchmarking helpers composed from `utils.py` primitives |
| `src/analysis.py` | 80%+ | Integration-level; focus on happy path + error paths |
| `main.py` | 85%+ | Endpoint responses + `_serialize` edge cases |
| `src/data_inputs.py` | 70%+ | Constants trivially covered; loaders need tmp-file or mock tests |

> Note: the detailed testing patterns below predate the Data360 refactor and use
> the old Excel/`INDICATOR_CATALOGUE` fixtures as examples. The *philosophy*
> (programmatic fixtures, edge-case tables, no external file required) still
> applies; the current tests live in `tests/` and mock all HTTP/pins.

## Guidelines for AI Assistants

- **Preserve Excel parity**: every formula in `utils.py` must match its documented Excel counterpart exactly. When in doubt, consult `docs/excel-logic.md` or `QUESTIONS.md`. The one deliberate exception is the opt-in `most_recent` flag, which skips the 80-country rule and the `">2010"` fallback.
- **Keep layers separate**: `utils.py`/`benchmarking.py` must remain pure (no I/O). `pin_store` is the only storage I/O here (it reads the themes index, the shared reference and each theme's pins); `main.py` loads them at startup and on reload, and must not leak I/O into the pure layers. Data360/FMR fetching lives in the separate cpf-data360-sync repo, not here.
- **Indicator metadata is the enriched YAML**: `short_name` is the stable public identifier — never change it for an existing indicator. Resolve `dataset_id` from Data360 metadata, not the code prefix.
- **Never require the network or Excel in tests**: use a local `pins.board_folder`/`board_temp` for pin round-trips; reference parsing uses `inputs/reference/*.json` via `payloads_from_dir`.
- **JSON serialization**: all numpy/pandas types must pass through `_serialize()` in `main.py` before being returned from the API. Extend that function if new types are introduced.
- **`configure()` before use**: region/income globals (`REGION_ABBREV`, etc.) are empty until `data_inputs.configure(ref)` runs. `main.py` calls it at startup and when a reload brings a new reference version; tests use the autouse conftest fixture.
