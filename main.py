"""
main.py
=======
FastAPI application exposing the GRID analysis as a REST API.

Start locally:
    uvicorn main:app --reload

Endpoints
---------
GET /get_data?country=<ISO3>&benchmark=<income_group|region>
"""
from __future__ import annotations
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from src.data_inputs import (
    VALID_BENCHMARK_TYPES,
    INDICATOR_CATALOGUE,
    INCOME_GROUP_ABBREV,
    REGION_ABBREV,
    build_indicator_metadata,
    load_aggregation_exclusions,
    load_data,
    load_indicator_selection,
)
from src.analysis import preprocess_data
from src.analysis2 import preprocess_data_v2

# ---------------------------------------------------------------------------
# App & data loading
# ---------------------------------------------------------------------------

app = FastAPI(
    title="CPF data analysis API",
    description="Benchmarking analysis for a given country and benchmark type.",
    version="1.0.0",
)

EXCEL_PATH = (
    Path(__file__).parent
    / "inputs"
    / "GRID_Master_Planet.xlsx"
)

INDICATOR_SELECTION_PATH = Path(__file__).parent / "indicators.yaml"
AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"

# Loaded once at startup – shared across all requests
_indicators = load_indicator_selection(INDICATOR_SELECTION_PATH)
_aggregation_exclusions = load_aggregation_exclusions(AGGREGATION_EXCLUSIONS_PATH)
_datasets = load_data(EXCEL_PATH)
_data: pd.DataFrame = _datasets["data"]
_ref: pd.DataFrame = _datasets["ref"]
_indicator_metadata = build_indicator_metadata()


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


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
    benchmark: str = Query(
        "income_group",
        description="Benchmark type: 'income_group' or 'region'",
    ),
):
    """
    Run the full analysis for one country.

    Returns a JSON object with four keys:
    - **tables** – raw indicator values vs. benchmark group mean
    - **bar_chart** – percentile ranks at global best year
    - **bar_chart_sector_means** – sector-level mean percentile ranks
    - **graphs** – benchmarking score and world percentile rank
    """
    if benchmark not in VALID_BENCHMARK_TYPES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"'benchmark' must be one of {VALID_BENCHMARK_TYPES}, "
                f"got '{benchmark}'."
            ),
        )

    available = _data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(
            status_code=404,
            detail=f"Country '{country}' not found in dataset.",
        )

    try:
        result = preprocess_data(
            _data, _ref, country_code=country, benchmark=benchmark,
            indicators=_indicators, aggregation_exclusions=_aggregation_exclusions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Internal error: {exc}"
        ) from exc

    return JSONResponse(content=_serialize(result))


@app.get("/indicators", response_class=JSONResponse)
def get_indicators():
    """
    Return the indicator catalogue as a list of records with
    ``short_name``, ``full_name``, and ``sub_category`` columns (ingestible as a DataFrame).
    Only indicators present in indicators.yaml are included.
    """
    selected = set(_indicators)
    records = [
        ind
        for ind in INDICATOR_CATALOGUE
        if ind["short_name"] in selected
    ]
    return JSONResponse(content=records)


@app.get("/regions", response_class=JSONResponse)
def get_regions():
    """
    Return the region abbreviation table as a list of records with
    ``region_id`` and ``region_name`` columns (ingestible as a DataFrame).
    """
    records = [
        {"region_id": abbrev, "region_name": name}
        for abbrev, name in REGION_ABBREV.items()
    ]
    return JSONResponse(content=records)


@app.get("/income_groups", response_class=JSONResponse)
def get_income_groups():
    """
    Return the income group abbreviation table as a list of records with
    ``income_group_id`` and ``income_group_name`` columns (ingestible as a DataFrame).
    """
    records = [
        {"income_group_id": abbrev, "income_group_name": name}
        for abbrev, name in INCOME_GROUP_ABBREV.items()
    ]
    return JSONResponse(content=records)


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


@app.get("/v2/get_data", response_class=JSONResponse)
def get_data_v2(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
):
    available = _data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data_v2(
            _data, _ref, country_code=country, indicators=_indicators,
            indicator_metadata=_indicator_metadata, aggregation_exclusions=_aggregation_exclusions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}") from exc
    return JSONResponse(content=_serialize(result))
