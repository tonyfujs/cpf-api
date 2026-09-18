"""
main.py
=======
FastAPI application exposing the GRID analysis as a REST API.

Start locally:
    uvicorn main:app --reload

Endpoints
---------
GET /get_data?country=<ISO3>
GET /indicators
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
from src.data_inputs import load_aggregation_exclusions
from src.pin_store import get_board, read_snapshot
from src.analysis import preprocess_data

# ---------------------------------------------------------------------------
# App & data loading
# ---------------------------------------------------------------------------

app = FastAPI(
    title="CPF data analysis API",
    description="Benchmarking analysis for a given country.",
    version="2.0.0",
)

AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"

# Loaded once at startup from the pins published by the cpf-data360-sync job.
_snapshot = read_snapshot(get_board())
_data: pd.DataFrame = _snapshot.data
_ref: pd.DataFrame = _snapshot.ref
_indicators = _snapshot.selection
_indicator_metadata = _snapshot.indicator_metadata
_indicator_records = _snapshot.records

# Populate region/income abbreviation maps from the reference table.
data_inputs.configure(ref=_ref)
_aggregation_exclusions = load_aggregation_exclusions(
    AGGREGATION_EXCLUSIONS_PATH, valid_short_names=set(_indicators)
)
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


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
):
    """
    Run the full analysis for one country.

    Returns a JSON object with four keys:
    - **values** – country value + group means at country best year
    - **percentile_rank** – global PR + group-mean PRs at country best year
    - **percentile_rank_sector_mean** – sub-category-weighted sector means of PR columns (0-100)
    - **distance** – benchmarking scores (income_group + region)
    """
    available = _data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data(
            _data, _ref, country_code=country, indicators=_indicators,
            indicator_metadata=_indicator_metadata, aggregation_exclusions=_aggregation_exclusions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Internal error: {exc}") from exc
    return JSONResponse(content=_serialize(result))


@app.get("/indicators", response_class=JSONResponse)
def get_indicators():
    """
    Return the selected indicators as a list of records with ``short_name``,
    ``indicator_id``, ``full_name``, ``sector``, ``direction``, ``sub_category``
    and ``label`` columns (ingestible as a DataFrame). Only indicators served by
    the current snapshot are included.

    ``indicator_id`` is the Data360 indicator code (e.g.
    ``WB_WDI_AG_YLD_CREL_KG``). It is absent from records published by
    cpf-data360-sync before that field was added, so treat it as optional.
    """
    return JSONResponse(content=_indicator_records)


@app.get("/regions", response_class=JSONResponse)
def get_regions():
    """
    Return the region abbreviation table as a list of records with
    ``region_id`` and ``region_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_region_records)


@app.get("/income_groups", response_class=JSONResponse)
def get_income_groups():
    """
    Return the income group abbreviation table as a list of records with
    ``income_group_id`` and ``income_group_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_income_group_records)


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
