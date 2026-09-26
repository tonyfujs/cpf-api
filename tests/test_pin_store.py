"""Round-trip tests for src/pin_store.py against a local pins board (no Connect)."""

import pandas as pd
import pins
import pytest

import src.pin_store
from src.pin_store import Snapshot, read_snapshot, write_snapshot


@pytest.fixture(autouse=True)
def _bare_pin_names(monkeypatch):
    """A folder board accepts only bare pin names; the defaults are owner-qualified for Connect."""
    monkeypatch.setattr(src.pin_store, "OBS_PIN", "cpf_observations")
    monkeypatch.setattr(src.pin_store, "REF_PIN", "cpf_country_reference")
    monkeypatch.setattr(src.pin_store, "META_PIN", "cpf_metadata")


def _make_data():
    return pd.DataFrame({
        "sector": ["Agriculture"],
        "indicator": ["Cereal yield (kg per hectare)"],
        "indicator_short": ["cereal_yield"],
        "country_code": ["PER"],
        "country": ["Peru"],
        "year": [2020],
        "value": [4000.0],
        "region_code": ["LCN"],
        "income_group_code": ["UMC"],
    })


def _make_ref():
    return pd.DataFrame([{
        "country_code": "PER", "country_name": "Peru",
        "region_code": "LCN", "region": "Latin America & Caribbean",
        "income_group_code": "UMC", "income_group": "Upper middle income",
    }])


def _make_metadata():
    return {
        "indicator_metadata": {"cereal_yield": {
            "direction": "higher_is_better", "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production", "label": "Cereal yield",
        }},
        "selection": ["cereal_yield"],
        "records": [{"short_name": "cereal_yield", "full_name": "Cereal yield (kg per hectare)",
                     "sector": "Agriculture", "direction": "higher_is_better",
                     "sub_category": "Production", "label": "Cereal yield"}],
        "generated_at": "2026-07-15T00:00:00+00:00",
        "pillar": "planet",
        "fetch_report": [{"short_name": "cereal_yield", "status": "ok", "n_rows": 1, "n_countries": 1}],
    }


def test_snapshot_roundtrip(tmp_path):
    board = pins.board_folder(str(tmp_path))
    data, ref, meta = _make_data(), _make_ref(), _make_metadata()

    write_snapshot(board, data, ref, meta)
    snap = read_snapshot(board)

    assert isinstance(snap, Snapshot)
    pd.testing.assert_frame_equal(
        snap.data.reset_index(drop=True), data.reset_index(drop=True), check_dtype=False
    )
    pd.testing.assert_frame_equal(
        snap.ref.reset_index(drop=True), ref.reset_index(drop=True), check_dtype=False
    )
    assert snap.selection == ["cereal_yield"]
    assert snap.indicator_metadata == meta["indicator_metadata"]
    assert snap.records == meta["records"]
    assert snap.generated_at == "2026-07-15T00:00:00+00:00"
    # Non-named metadata keys land in `extra`.
    assert snap.extra["pillar"] == "planet"
    assert snap.extra["fetch_report"][0]["status"] == "ok"


def test_roundtrip_preserves_numeric_dtypes(tmp_path):
    board = pins.board_folder(str(tmp_path))
    write_snapshot(board, _make_data(), _make_ref(), _make_metadata())
    snap = read_snapshot(board)
    assert pd.api.types.is_numeric_dtype(snap.data["year"])
    assert pd.api.types.is_numeric_dtype(snap.data["value"])
