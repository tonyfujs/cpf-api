"""
Unit tests for main.py — FastAPI endpoints and _serialize helper.

The startup registry load is patched, so no pins board, Data360, or Excel is needed.
The region/income abbreviation maps come from the autouse configure() fixture
(real reference) — configure() is patched to a no-op during main import so those
7-region / 5-income maps survive.
"""

import dataclasses
import importlib
import logging
import sys
import threading

import numpy as np
import pandas as pd
import pytest

import src.data_inputs
import src.pin_store
import src.utils
from src.analysis import preprocess_data
from src.pin_store import Registry, ThemeSnapshot

PLANET_METADATA = {
    "cereal_yield": {
        "direction": "higher_is_better", "sector": "Agriculture",
        "full_name": "Cereal yield (kg per hectare)",
        "sub_category": "Production", "label": "Cereal yield",
    },
    "water_stress_withdrawal_ratio": {
        "direction": "lower_is_better", "sector": "Water",
        "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
        "sub_category": "Water resources", "label": "Level of water stress",
    },
}

# The shared Infrastructure fixture (three indicators, three sectors), in list order.
INFRA_INDICATORS = [
    ("Energy", "access_to_electricity", "Access to electricity (% of population)",
     "Access", "Access to electricity"),
    ("Water", "safely_managed_drinking_water",
     "People using safely managed drinking water services (% of population)",
     "WASH", "Safe drinking water"),
    ("ICT and digital", "internet_users", "Individuals using the Internet (% of population)",
     "Access", "Internet users"),
]
# TZA is in the reference but has no Infrastructure data.
INFRA_VALUES = {"PER": 90.0, "KEN": 40.0, "COL": 95.0}


def _records(indicator_metadata):
    return [
        {"short_name": k, "full_name": v["full_name"], "sector": v["sector"],
         "direction": v["direction"], "sub_category": v["sub_category"], "label": v["label"]}
        for k, v in indicator_metadata.items()
    ]


def _planet(data):
    return ThemeSnapshot(
        theme_id="planet", theme_name="Planet", order=1,
        generated_at="2026-07-15T00:00:00+00:00", data=data,
        indicator_metadata=PLANET_METADATA, selection=list(PLANET_METADATA),
        records=_records(PLANET_METADATA),
    )


def _infrastructure(ref):
    indicator_metadata = {
        short: {"direction": "higher_is_better", "sector": sector, "full_name": full,
                "sub_category": group, "label": label, "sector_mean": True}
        for sector, short, full, group, label in INFRA_INDICATORS
    }
    data = pd.DataFrame([
        {"sector": sector, "indicator": full, "indicator_short": short,
         "country_code": row.country_code, "country": row.country_name, "year": 2020,
         "value": INFRA_VALUES[row.country_code],
         "region_code": row.region_code, "income_group_code": row.income_group_code}
        for sector, short, full, _, _ in INFRA_INDICATORS
        for row in ref.itertuples() if row.country_code in INFRA_VALUES
    ])
    return ThemeSnapshot(
        theme_id="infrastructure", theme_name="Infrastructure", order=2,
        generated_at="2026-09-25T06:00:00+00:00", data=data,
        indicator_metadata=indicator_metadata, selection=list(indicator_metadata),
        records=_records(indicator_metadata),
    )


@pytest.fixture(scope="module")
def main_module(analysis_data, analysis_ref):
    registry = Registry(ref=analysis_ref, themes={
        "planet": _planet(analysis_data),
        "infrastructure": _infrastructure(analysis_ref),
    })

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(src.pin_store, "get_board", lambda: None)
        mp.setattr(src.pin_store, "load_registry", lambda board, **kwargs: registry)
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        yield mod

    sys.modules.pop("main", None)


@pytest.fixture
def client(main_module):
    from fastapi.testclient import TestClient
    return TestClient(main_module.app)


# ===================================================================
# _serialize helper
# ===================================================================

@pytest.fixture(scope="module")
def _serialize(main_module):
    return main_module._serialize


class TestSerialize:

    def test_nan_float(self, _serialize):
        assert _serialize(float("nan")) is None

    def test_normal_float(self, _serialize):
        assert _serialize(3.14) == 3.14

    def test_numpy_int(self, _serialize):
        result = _serialize(np.int64(42))
        assert result == 42 and isinstance(result, int)

    def test_numpy_float(self, _serialize):
        result = _serialize(np.float64(2.5))
        assert result == 2.5 and isinstance(result, float)

    def test_numpy_float_nan(self, _serialize):
        assert _serialize(np.float64("nan")) is None

    def test_dict_recursive(self, _serialize):
        assert _serialize({"a": np.int64(1), "b": float("nan")}) == {"a": 1, "b": None}

    def test_list_recursive(self, _serialize):
        assert _serialize([np.int64(1), float("nan"), "hello"]) == [1, None, "hello"]

    def test_dataframe_conversion(self, _serialize):
        df = pd.DataFrame([{"x": np.int64(1), "y": 2.0}])
        assert _serialize(df) == [{"x": 1, "y": 2.0}]

    def test_none_passthrough(self, _serialize):
        assert _serialize(None) is None


# ===================================================================
# API endpoints
# ===================================================================

class TestThemesEndpoint:

    def test_lists_the_themes_in_order(self, client):
        assert client.get("/themes").json() == [
            {"theme_id": "planet", "theme_name": "Planet", "order": 1,
             "generated_at": "2026-07-15T00:00:00+00:00"},
            {"theme_id": "infrastructure", "theme_name": "Infrastructure", "order": 2,
             "generated_at": "2026-09-25T06:00:00+00:00"},
        ]


class TestIndicatorsEndpoint:

    def test_returns_200(self, client):
        assert client.get("/indicators").status_code == 200

    def test_returns_records_with_expected_keys(self, client):
        data = client.get("/indicators").json()
        assert isinstance(data, list) and data
        assert {"short_name", "full_name", "sub_category", "theme"} <= set(data[0])

    def test_defaults_to_planet(self, client):
        data = client.get("/indicators").json()
        assert [r["short_name"] for r in data] == ["cereal_yield", "water_stress_withdrawal_ratio"]
        assert {r["theme"] for r in data} == {"planet"}

    def test_keeps_list_order_for_a_theme(self, client):
        data = client.get("/indicators", params={"theme": "infrastructure"}).json()
        assert [r["short_name"] for r in data] == [
            "access_to_electricity", "safely_managed_drinking_water", "internet_users",
        ]
        assert {r["theme"] for r in data} == {"infrastructure"}

    def test_stored_records_are_not_modified(self, client, main_module):
        client.get("/indicators")
        assert "theme" not in main_module._state.registry.themes["planet"].records[0]

    def test_unknown_theme_returns_422(self, client):
        resp = client.get("/indicators", params={"theme": "people"})
        assert resp.status_code == 422
        assert resp.json() == {"detail": "Unknown theme 'people'. Valid themes: planet, infrastructure"}


class TestGetDataEndpoint:

    def test_returns_200(self, client):
        assert client.get("/get_data", params={"country": "PER"}).status_code == 200

    def test_response_has_four_tables_and_the_theme_echo(self, client):
        resp = client.get("/get_data", params={"country": "PER"})
        assert set(resp.json()) == {
            "theme", "values", "percentile_rank", "percentile_rank_sector_mean", "distance",
        }

    def test_without_theme_returns_todays_planet_response_plus_echo(
        self, client, main_module, analysis_data, analysis_ref,
    ):
        body = client.get("/get_data", params={"country": "PER"}).json()
        expected = main_module._serialize(preprocess_data(
            analysis_data, analysis_ref, country_code="PER",
            indicators=list(PLANET_METADATA), indicator_metadata=PLANET_METADATA,
            aggregation_exclusions=set(),
        ))
        assert body.pop("theme") == "planet"
        assert body == expected

    def test_theme_selects_its_own_data(self, client):
        body = client.get("/get_data", params={"country": "PER", "theme": "infrastructure"}).json()
        assert body["theme"] == "infrastructure"
        assert {r["indicator_short"] for r in body["values"]} == {
            "access_to_electricity", "safely_managed_drinking_water", "internet_users",
        }
        assert {r["sector"] for r in body["percentile_rank_sector_mean"]} == {
            "Energy", "Water", "ICT and digital",
        }

    def test_unknown_theme_returns_422(self, client):
        resp = client.get("/get_data", params={"country": "PER", "theme": "people"})
        assert resp.status_code == 422
        assert resp.json() == {"detail": "Unknown theme 'people'. Valid themes: planet, infrastructure"}

    def test_unknown_theme_with_unknown_country_returns_422_not_404(self, client):
        """Theme validation runs before the country lookup, so an unknown theme wins."""
        resp = client.get("/get_data", params={"country": "ZZZ", "theme": "people"})
        assert resp.status_code == 422
        assert resp.json() == {"detail": "Unknown theme 'people'. Valid themes: planet, infrastructure"}

    def test_country_without_data_in_the_theme_returns_404(self, client):
        assert client.get("/get_data", params={"country": "TZA"}).status_code == 200
        resp = client.get("/get_data", params={"country": "TZA", "theme": "infrastructure"})
        assert resp.status_code == 404

    def test_unknown_country_returns_404(self, client):
        assert client.get("/get_data", params={"country": "ZZZ"}).status_code == 404

    def test_missing_country_param_returns_422(self, client):
        assert client.get("/get_data").status_code == 422

    def test_no_nan_in_json(self, client):
        text = client.get("/get_data", params={"country": "PER"}).text
        assert "NaN" not in text and "Infinity" not in text

    def test_distance_has_both_benchmark_types(self, client):
        distance = client.get("/get_data", params={"country": "PER"}).json()["distance"]
        assert {r["benchmark_type"] for r in distance} == {"income_group", "region"}


class TestReferenceEndpoints:

    def test_regions_returns_seven(self, client):
        data = client.get("/regions").json()
        assert len(data) == 7
        assert {"region_id", "region_name"} <= set(data[0])

    def test_income_groups_returns_five(self, client):
        data = client.get("/income_groups").json()
        assert len(data) == 5
        assert {"income_group_id", "income_group_name"} <= set(data[0])

    def test_regions_missing_name_is_null(self, client, main_module, monkeypatch):
        monkeypatch.setattr(main_module, "_state", dataclasses.replace(
            main_module._state, region_records=[{"region_id": "SSF", "region_name": float("nan")}]))
        resp = client.get("/regions")
        assert resp.status_code == 200
        assert resp.json() == [{"region_id": "SSF", "region_name": None}]

    def test_income_groups_missing_name_is_null(self, client, main_module, monkeypatch):
        monkeypatch.setattr(main_module, "_state", dataclasses.replace(
            main_module._state,
            income_group_records=[{"income_group_id": "INX", "income_group_name": float("nan")}]))
        resp = client.get("/income_groups")
        assert resp.status_code == 200
        assert resp.json() == [{"income_group_id": "INX", "income_group_name": None}]

    def test_countries_single_lookup(self, client):
        data = client.get("/countries", params={"country_code": "PER"}).json()
        assert len(data) == 1 and data[0]["country_code"] == "PER"


# ===================================================================
# Reloading the pins
# ===================================================================

def _with_registry(state, **changes):
    """``state`` with its registry's fields replaced by ``changes``."""
    return dataclasses.replace(state, registry=dataclasses.replace(state.registry, **changes))


class TestReload:

    @pytest.fixture(autouse=True)
    def _restore_state(self, main_module, monkeypatch):
        monkeypatch.setattr(main_module, "_state", main_module._state)

    def test_reload_swaps_what_every_endpoint_serves(self, client, main_module, monkeypatch):
        current = main_module._state.registry
        planet = dataclasses.replace(current.themes["planet"],
                                     generated_at="2026-10-01T06:00:00+00:00",
                                     records=current.themes["planet"].records[:1])
        new = dataclasses.replace(current, themes={"planet": planet}, index_version="v2")
        monkeypatch.setattr(main_module, "reload_registry", lambda board, registry: new)

        assert main_module._reload_once(None) is True

        assert client.get("/themes").json() == [{
            "theme_id": "planet", "theme_name": "Planet", "order": 1,
            "generated_at": "2026-10-01T06:00:00+00:00",
        }]
        assert len(client.get("/indicators").json()) == 1
        assert client.get("/indicators", params={"theme": "infrastructure"}).status_code == 422

    def test_nothing_to_reload_keeps_the_state(self, main_module, monkeypatch):
        before = main_module._state
        monkeypatch.setattr(main_module, "reload_registry", lambda board, registry: None)

        assert main_module._reload_once(None) is False
        assert main_module._state is before

    def test_a_failed_reload_keeps_serving_the_pins_loaded_before(
            self, client, main_module, monkeypatch, caplog):
        before = main_module._state

        def unreachable(board, registry):
            raise RuntimeError("Connect is down")

        monkeypatch.setattr(main_module, "reload_registry", unreachable)
        with caplog.at_level(logging.ERROR, logger="main"):
            assert main_module._reload_once(None) is False

        assert main_module._state is before
        assert "Pin reload failed" in caplog.text
        assert len(client.get("/themes").json()) == 2

    def test_region_maps_are_refilled_only_when_the_reference_changes(
            self, main_module, monkeypatch):
        configured = []
        monkeypatch.setattr(src.data_inputs, "configure", lambda ref: configured.append(ref))
        current = dataclasses.replace(main_module._state.registry, reference_version="r1")

        main_module._build_state(dataclasses.replace(current, index_version="v2"), previous=current)
        assert configured == []
        main_module._build_state(dataclasses.replace(current, reference_version="r2"),
                                 previous=current)
        assert len(configured) == 1

    def test_the_server_runs_the_reload_thread(self, main_module, monkeypatch):
        from fastapi.testclient import TestClient
        checked = threading.Event()
        monkeypatch.setattr(main_module, "RELOAD_SECONDS", 0.01)
        monkeypatch.setattr(main_module, "_state",
                            _with_registry(main_module._state, index_version="v1"))
        monkeypatch.setattr(main_module, "_reload_once", lambda board: checked.set())

        with TestClient(main_module.app):
            assert checked.wait(5)
            thread = next(t for t in threading.enumerate() if t.name == "pin-reload")
        thread.join(5)

        assert not thread.is_alive()

    @pytest.mark.parametrize("seconds,index_version", [(0, "v1"), (0.01, None)])
    def test_no_reload_thread_when_turned_off_or_in_legacy_mode(
            self, main_module, monkeypatch, seconds, index_version):
        from fastapi.testclient import TestClient
        monkeypatch.setattr(main_module, "RELOAD_SECONDS", seconds)
        monkeypatch.setattr(main_module, "_state",
                            _with_registry(main_module._state, index_version=index_version))

        with TestClient(main_module.app):
            assert "pin-reload" not in [t.name for t in threading.enumerate()]
