"""
main.py
=======
FastAPI application exposing the GRID analysis as a REST API.

Start locally:
    uvicorn main:app --reload

Endpoints
---------
GET /themes
GET /get_data?country=<ISO3>[&theme=<id>]
GET /indicators[?theme=<id>]
GET /regions
GET /income_groups
GET /countries[?country_code=<ISO3>]
"""
from __future__ import annotations
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from src import data_inputs
from src.pin_store import ThemeSnapshot, get_board, load_registry
from src.analysis import preprocess_data

# ---------------------------------------------------------------------------
# App & data loading
# ---------------------------------------------------------------------------

app = FastAPI(
    title="CPF data analysis API",
    description="Benchmarking analysis for a given country.",
    version="2.0.0",
)

# Read only in legacy mode (CPF_LEGACY_PINS=1); themes carry their own exclusions.
AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"
DEFAULT_THEME = "planet"

# Loaded once at startup from the pins published by the cpf-data360-sync job.
_registry = load_registry(get_board(), legacy_exclusions_path=AGGREGATION_EXCLUSIONS_PATH)
_ref: pd.DataFrame = _registry.ref
_themes: dict[str, ThemeSnapshot] = _registry.themes

# Populate region/income abbreviation maps from the shared reference table.
data_inputs.configure(ref=_ref)
_theme_records = [
    {"theme_id": t.theme_id, "theme_name": t.theme_name,
     "order": t.order, "generated_at": t.generated_at}
    for t in _themes.values()
]
_region_records = [
    {"region_id": code, "region_name": name}
    for code, name in data_inputs.REGION_ABBREV.items()
]
_income_group_records = [
    {"income_group_id": code, "income_group_name": name}
    for code, name in data_inputs.INCOME_GROUP_ABBREV.items()
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _serialize(obj):
    """Recursively convert numpy/pandas types to JSON-serialisable Python types."""
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize(i) for i in obj]
    if isinstance(obj, pd.DataFrame):
        return _serialize(obj.to_dict(orient="records"))
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return None if np.isnan(obj) else float(obj)
    if isinstance(obj, float) and np.isnan(obj):
        return None
    return obj


def _get_theme(theme: str) -> ThemeSnapshot:
    """Return the theme's snapshot, or raise a 422 that lists the valid theme ids."""
    if theme not in _themes:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown theme '{theme}'. Valid themes: {', '.join(_themes)}",
        )
    return _themes[theme]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/themes", response_class=JSONResponse)
def get_themes():
    """
    Return the themes served, in tab order, as records with ``theme_id``,
    ``theme_name``, ``order`` and ``generated_at``.
    """
    return JSONResponse(content=_theme_records)


@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
    theme: str = Query(DEFAULT_THEME, description="Theme id, as listed by GET /themes"),
):
    """
    Run the full analysis for one country in one theme.

    Returns a JSON object with the theme served and five tables:
    - **theme** – the theme id, echoed
    - **values** – country value + group and world means at country best year
    - **percentile_rank** – global PR + group-mean PRs at country best year
    - **percentile_rank_sector_mean** – sub-category-weighted sector means of PR columns (0-100)
    - **distance** – benchmarking scores (income_group + region)
    - **peer_values** – every country's value and percentile rank at country best year
    """
    snap = _get_theme(theme)
    available = snap.data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data(
            snap.data, _ref, country_code=country, indicators=snap.selection,
            indicator_metadata=snap.indicator_metadata, aggregation_exclusions=snap.exclusions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}") from exc
    return JSONResponse(content={"theme": snap.theme_id, **_serialize(result)})


@app.get("/indicators", response_class=JSONResponse)
def get_indicators(
    theme: str = Query(DEFAULT_THEME, description="Theme id, as listed by GET /themes"),
):
    """
    Return one theme's indicators, in list order, as records with ``short_name``,
    ``full_name``, ``sector``, ``direction``, ``sub_category``, ``label`` and
    ``theme`` columns (ingestible as a DataFrame). Only indicators served by the
    theme's snapshot are included.
    """
    snap = _get_theme(theme)
    return JSONResponse(content=[{**record, "theme": snap.theme_id} for record in snap.records])


@app.get("/regions", response_class=JSONResponse)
def get_regions():
    """
    Return the region abbreviation table as a list of records with
    ``region_id`` and ``region_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_serialize(_region_records))


@app.get("/income_groups", response_class=JSONResponse)
def get_income_groups():
    """
    Return the income group abbreviation table as a list of records with
    ``income_group_id`` and ``income_group_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_serialize(_income_group_records))


@app.get("/countries", response_class=JSONResponse)
def get_countries(
    country_code: str | None = Query(
        None,
        description="Optional ISO-3 country code. If omitted, all countries are returned.",
    ),
):
    """
    Return the country reference table as a list of records (ingestible as a DataFrame).
    If ``country_code`` is provided, only rows for that country are returned.
    """
    df = _ref
    if country_code is not None:
        df = df[df["country_code"] == country_code]
        if df.empty:
            raise HTTPException(
                status_code=404,
                detail=f"Country '{country_code}' not found in reference table.",
            )
    return JSONResponse(content=_serialize(df))
