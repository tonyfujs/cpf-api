# CLAUDE.md

## Repository Overview

This repository re-implements the logic of Excel formulas from a GRID benchmarking workbook as clean, modular Python functions, then exposes the results through a thin FastAPI layer.

The Excel source file (`inputs/GRID_Master_mock_data.xlsx`) contains raw indicator data and complex formulas across multiple sheets. The Python codebase replicates that logic faithfully so it can be served via REST API.

## Architecture

The codebase follows a strict 3-layer architecture. Always respect the dependency direction: lower layers must never import from upper layers.

```
inputs/
  GRID_Master_mock_data.xlsx   # Source data (gitignored)

src/
  data_inputs.py   # Layer 1 – I/O: load Excel sheets into DataFrames
  utils.py         # Layer 2 – Pure functions: formula reimplementations
  analysis.py      # Layer 3 – Orchestration: runs full analysis for one country

main.py            # FastAPI app: thin HTTP wrapper around analysis.preprocess_data()
```

### Layer responsibilities

**`src/data_inputs.py`** – all Excel I/O and static catalogue definitions:
- `INDICATOR_CATALOGUE`: dict defining all 36 indicators (sector, direction, names)
- `load_raw_data(filepath)` → tidy DataFrame of observations
- `load_country_reference(filepath)` → country classification reference
- `load_data(filepath)` → convenience dict `{"data": ..., "ref": ...}`

**`src/utils.py`** – pure functions with no I/O, each replicating an Excel formula or pattern:
- Best-year selection (`get_best_year_for_indicator`, `get_global_best_year`)
- Percentile rank (`percentile_rank_inc`, `directional_percentile_rank`)
- Benchmarking score (`benchmarking_score`, `compute_world_worst_corrected`)
- Group aggregations (`group_mean_percentile`, `build_percentile_rank_table`)
- Reference lookups (`get_country_classification`)

**`src/analysis.py`** – single orchestration entry point:
- `preprocess_data(data, ref, country_code, benchmark)` → dict of 4 DataFrames
  - `"tables"` – raw country value vs benchmark group mean (replicates *Tables* tab)
  - `"bar_chart"` – global percentile ranks at global best year (replicates *Bar Chart_Global* tab)
  - `"bar_chart_sector_means"` – sector-level mean percentile ranks
  - `"graphs"` – benchmarking score + world percentile rank (replicates *Data for Graphs (R)* tab)

**`main.py`** – FastAPI app:
- Loads Excel once at startup into module-level `_data` / `_ref`
- Single endpoint: `GET /get_data?country=<ISO3>&benchmark=<income_group|region>`
- `_serialize()` helper converts numpy/pandas types to JSON-safe Python types

## Development Setup

```bash
# Create and activate virtual environment (uv recommended)
uv venv
source .venv/bin/activate

# Install dependencies
uv pip install -r requirements.txt

# Run the API locally
uvicorn main:app --reload
```

Swagger UI is available at http://127.0.0.1:8000/docs once the server is running.

## Key Domain Concepts

**Indicators**: 36 sustainability/development metrics across 5 sectors (Agriculture, Climate Change, Environment, Social Development, Water). Each has a `direction`: `"higher_is_better"` or `"lower_is_better"`, which flips the percentile rank.

**Best year logic**: For a given country and indicator, the "best year" is the most recent year that country has data, *provided* at least 80 countries globally also have data in that year. If not, the sentinel `">2010"` is used and the analysis averages all post-2010 observations for that country.

**Benchmark types**: A country is compared against peers in the same `"income_group"` (High income, Low income, Lower middle income, Upper middle income) or the same `"region"` (8 World Bank regions).

**Percentile rank**: Uses the Excel `PERCENTRANK.INC` formula — `(count of values ≤ target − 1) / (n − 1)`. Ranks are inverted for `"lower_is_better"` indicators.

**Benchmarking score**: `(world_worst_corrected − country_value) / (world_worst_corrected − benchmark_best)`. The world worst is capped so it always sits on the correct side of both the country value and benchmark best.

## Adding or Modifying Indicators

1. Update `INDICATOR_CATALOGUE` in `src/data_inputs.py` with the new indicator's `short_name`, `full_name`, `sector`, and `direction`.
2. Ensure the Excel data sheet includes a matching row for the indicator.
3. No changes to `utils.py` or `analysis.py` are needed unless the formula logic differs from existing indicators.

## Deployment

The API is deployed to **Posit Connect** using `rsconnect-python`. Deployment metadata lives in `rsconnect-python/cpf-api.json`. See `README.md` for the deployment command.

## Notes and Known Issues

See `QUESTIONS.md` for documented discrepancies between the Python output and the original Excel calculations. The main known issue concerns `best_year_global`: counting empty cells in coverage may produce slightly different year selections than the Excel equivalent.

See `docs/excel-logic.md` for a full reference of the Excel workbook structure, sheet inventory, and formula logic. This is the primary resource for understanding the source calculations without opening the Excel file.

## Guidelines for AI Assistants

- **Preserve Excel parity**: every formula in `utils.py` must match its Excel counterpart exactly. When in doubt, consult the Notes sheet of the Excel file or `QUESTIONS.md`.
- **Keep layers separate**: `utils.py` must remain pure (no pandas I/O, no file paths). `data_inputs.py` must not perform analysis logic.
- **No tests exist yet**: `src/example_usage.py` is the only informal validation. When adding new logic, verify output against the corresponding Excel sheet before committing.
- **JSON serialization**: all numpy/pandas types must pass through `_serialize()` in `main.py` before being returned from the API. Extend that function if new types are introduced.
- **The inputs folder is gitignored**: never commit the Excel file. It must be present locally for the app to start.
