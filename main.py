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

The pins published by the cpf-data360-sync job are loaded at startup. While the
server runs, a background thread checks the themes index every
``CPF_RELOAD_SECONDS`` (default 300; 0 turns it off) and swaps in the new pins
when the index changes, so a sync run needs no restart.
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from src import data_inputs
from src.pin_store import (
    RELOAD_SECONDS,
    Registry,
    ThemeSnapshot,
    get_board,
    load_registry,
    reload_registry,
)
from src.analysis import preprocess_data

logger = logging.getLogger(__name__)

# Read only in legacy mode (CPF_LEGACY_PINS=1); themes carry their own exclusions.
AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"
DEFAULT_THEME = "planet"


# ---------------------------------------------------------------------------
# Data loading and reloading
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _State:
    """Everything the endpoints serve. A reload replaces it as one object."""

    registry: Registry
    theme_records: list
    region_records: list
    income_group_records: list


def _build_state(registry: Registry, previous: Registry | None = None) -> _State:
    """
    The endpoints' view of ``registry``. First refills the region/income maps
    from its reference (``data_inputs.configure``), unless that reference is the
    version ``previous`` was built from: configure() empties the maps for a moment.
    """
    if (previous is None or registry.reference_version is None
            or registry.reference_version != previous.reference_version):
        data_inputs.configure(ref=registry.ref)
    return _State(
        registry=registry,
        theme_records=[
            {"theme_id": t.theme_id, "theme_name": t.theme_name,
             "order": t.order, "generated_at": t.generated_at}
            for t in registry.themes.values()
        ],
        region_records=[
            {"region_id": code, "region_name": name}
            for code, name in data_inputs.REGION_ABBREV.items()
        ],
        income_group_records=[
            {"income_group_id": code, "income_group_name": name}
            for code, name in data_inputs.INCOME_GROUP_ABBREV.items()
        ],
    )


_board = get_board()
_state = _build_state(load_registry(_board, legacy_exclusions_path=AGGREGATION_EXCLUSIONS_PATH))


def _reload_once(board) -> bool:
    """Swap in the new pins if the themes index changed; True if it swapped. Never raises."""
    global _state
    current = _state.registry
    try:
        registry = reload_registry(board, current)
        if registry is None:
            return False
        state = _build_state(registry, previous=current)
    except Exception:
        logger.exception("Pin reload failed; still serving the pins loaded before")
        return False
    _state = state
    # WARNING, like the module's other operator notes: nothing configures INFO logging.
    logger.warning("Pins reloaded (themes index version %s): %s", registry.index_version,
                   ", ".join(f"{t.theme_id} generated {t.generated_at}"
                             for t in registry.themes.values()))
    return True


def _reload_loop(board, interval: int, stop: threading.Event) -> None:
    """Check the themes index every ``interval`` seconds until ``stop`` is set."""
    while not stop.wait(interval):
        _reload_once(board)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Run the reload thread while the server runs (legacy mode has no index to watch)."""
    stop = threading.Event()
    if RELOAD_SECONDS > 0 and _state.registry.index_version is not None:
        threading.Thread(target=_reload_loop, args=(_board, RELOAD_SECONDS, stop),
                         name="pin-reload", daemon=True).start()
    yield
    stop.set()


app = FastAPI(
    title="CPF data analysis API",
    description="Benchmarking analysis for a given country.",
    version="2.0.0",
    lifespan=_lifespan,
)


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


def _get_theme(state: _State, theme: str) -> ThemeSnapshot:
    """Return the theme's snapshot, or raise a 422 that lists the valid theme ids."""
    themes = state.registry.themes
    if theme not in themes:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown theme '{theme}'. Valid themes: {', '.join(themes)}",
        )
    return themes[theme]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/themes", response_class=JSONResponse)
def get_themes():
    """
    Return the themes served, in tab order, as records with ``theme_id``,
    ``theme_name``, ``order`` and ``generated_at``.
    """
    return JSONResponse(content=_state.theme_records)


@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
    theme: str = Query(DEFAULT_THEME, description="Theme id, as listed by GET /themes"),
):
    """
    Run the full analysis for one country in one theme.

    Returns a JSON object with the theme served and four tables:
    - **theme** – the theme id, echoed
    - **values** – country value + group means at country best year
    - **percentile_rank** – global PR + group-mean PRs at country best year
    - **percentile_rank_sector_mean** – sub-category-weighted sector means of PR columns (0-100)
    - **distance** – benchmarking scores (income_group + region)
    """
    state = _state  # one snapshot for the whole request, even if a reload swaps it
    snap = _get_theme(state, theme)
    available = snap.data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data(
            snap.data, state.registry.ref, country_code=country, indicators=snap.selection,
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
    snap = _get_theme(_state, theme)
    return JSONResponse(content=[{**record, "theme": snap.theme_id} for record in snap.records])


@app.get("/regions", response_class=JSONResponse)
def get_regions():
    """
    Return the region abbreviation table as a list of records with
    ``region_id`` and ``region_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_serialize(_state.region_records))


@app.get("/income_groups", response_class=JSONResponse)
def get_income_groups():
    """
    Return the income group abbreviation table as a list of records with
    ``income_group_id`` and ``income_group_name`` columns (ingestible as a DataFrame).
    """
    return JSONResponse(content=_serialize(_state.income_group_records))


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
    df = _state.registry.ref
    if country_code is not None:
        df = df[df["country_code"] == country_code]
        if df.empty:
            raise HTTPException(
                status_code=404,
                detail=f"Country '{country_code}' not found in reference table.",
            )
    return JSONResponse(content=_serialize(df))
