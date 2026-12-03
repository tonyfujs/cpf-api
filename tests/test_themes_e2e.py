"""
End-to-end theme isolation: pins on a local folder board → load_registry() → endpoints.

Two themes share the sector name "Water" and the short_name
"water_stress_withdrawal_ratio", with different observations. Each request must
see only its own theme's data.
"""

import importlib
import sys
from datetime import datetime, timedelta

import pins
import pytest

import src.data_inputs
import src.pin_store
import src.utils

WATER_STRESS = "water_stress_withdrawal_ratio"
# Mirror's water-stress values. PER has the second-lowest stress of four in Planet
# (percentile rank 2/3) and the highest in Mirror (percentile rank 0).
MIRROR_VALUES = {"PER": 7.0, "KEN": 1.0, "COL": 2.0, "TZA": 3.0}


def _metadata(theme_id, indicator_metadata):
    return {
        "indicator_metadata": indicator_metadata,
        "selection": list(indicator_metadata),
        "records": [
            {"short_name": k, "full_name": v["full_name"], "sector": v["sector"],
             "direction": v["direction"], "sub_category": v["sub_category"], "label": v["label"]}
            for k, v in indicator_metadata.items()
        ],
        "generated_at": "2026-09-25T06:00:00+00:00",
        "theme": theme_id,
    }


def _entry(theme_id, theme_name, order):
    return {"theme_id": theme_id, "theme_name": theme_name, "order": order,
            "observations_pin": f"cpf_observations_{theme_id}",
            "metadata_pin": f"cpf_metadata_{theme_id}",
            "generated_at": "2026-09-25T06:00:00+00:00"}


@pytest.fixture(scope="module")
def client(tmp_path_factory, analysis_data, analysis_ref):
    water_stress = {
        "direction": "lower_is_better", "sector": "Water",
        "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
        "sub_category": "Water resources", "label": "Level of water stress", "sector_mean": True,
    }
    planet_metadata = {
        "cereal_yield": {
            "direction": "higher_is_better", "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production", "label": "Cereal yield", "sector_mean": False,
        },
        WATER_STRESS: water_stress,
    }
    mirror_data = analysis_data[analysis_data["indicator_short"] == WATER_STRESS].assign(
        value=lambda d: d["country_code"].map(MIRROR_VALUES))

    folder = tmp_path_factory.mktemp("pins")
    board = pins.board_folder(str(folder))
    board.pin_write(analysis_ref, "cpf_country_reference", type="parquet")
    board.pin_write(analysis_data, "cpf_observations_planet", type="parquet")
    board.pin_write(_metadata("planet", planet_metadata), "cpf_metadata_planet", type="json")
    board.pin_write(mirror_data, "cpf_observations_mirror", type="parquet")
    board.pin_write(_metadata("mirror", {WATER_STRESS: water_stress}), "cpf_metadata_mirror", type="json")
    board.pin_write({
        "schema_version": 1, "generated_at": "2026-09-25T06:00:00+00:00",
        "reference_pin": "cpf_country_reference",
        "themes": [_entry("planet", "Planet", 1), _entry("mirror", "Mirror", 2)],
    }, "cpf_themes", type="json")

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CPF_PINS_BOARD", "folder")
        mp.setenv("CPF_PINS_FOLDER", str(folder))
        mp.delenv("CPF_LEGACY_PINS", raising=False)
        mp.setattr(src.pin_store, "THEMES_PIN", "cpf_themes")
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        sys.modules.pop("main", None)
        main = importlib.import_module("main")
        from fastapi.testclient import TestClient
        yield TestClient(main.app)

    sys.modules.pop("main", None)


def _water_stress_row(body, table):
    return next(r for r in body[table] if r["indicator_short"] == WATER_STRESS)


def test_themes_listed_from_the_index(client):
    assert [t["theme_id"] for t in client.get("/themes").json()] == ["planet", "mirror"]


def test_shared_short_name_uses_each_themes_own_observations(client):
    planet = client.get("/get_data", params={"country": "PER"}).json()
    mirror = client.get("/get_data", params={"country": "PER", "theme": "mirror"}).json()

    assert _water_stress_row(planet, "values")["country_value"] == 1.5
    assert _water_stress_row(mirror, "values")["country_value"] == 7.0
    assert _water_stress_row(planet, "percentile_rank")["country_pr"] == pytest.approx(2 / 3, abs=1e-6)
    assert _water_stress_row(mirror, "percentile_rank")["country_pr"] == 0.0


def test_shared_sector_name_holds_only_the_themes_indicators(client):
    mirror = client.get("/get_data", params={"country": "PER", "theme": "mirror"}).json()

    assert {r["indicator_short"] for r in mirror["values"]} == {WATER_STRESS}
    assert [r["sector"] for r in mirror["percentile_rank_sector_mean"]] == ["Water"]
    assert [(r["short_name"], r["theme"]) for r in client.get(
        "/indicators", params={"theme": "mirror"}).json()] == [(WATER_STRESS, "mirror")]


def test_sector_mean_false_leaves_the_indicator_out_of_its_sector_mean(client):
    planet = client.get("/get_data", params={"country": "PER"}).json()

    assert "cereal_yield" in {r["indicator_short"] for r in planet["percentile_rank"]}
    assert [r["sector"] for r in planet["percentile_rank_sector_mean"]] == ["Water"]


def test_a_new_sync_run_is_served_without_a_restart(client, monkeypatch):
    """Last in the file: it publishes new pin versions to the module's board."""
    main = sys.modules["main"]
    monkeypatch.setattr(main, "_state", main._state)   # restored afterwards
    board = main._board
    later = datetime.now() + timedelta(days=1)         # sorts after the fixture's versions
    metadata = board.pin_read("cpf_metadata_mirror")
    metadata["records"][0]["label"] = "Water stress (relabelled)"
    written = board.pin_write(metadata, "cpf_metadata_mirror", type="json", created=later)
    index = board.pin_read("cpf_themes")
    index["themes"][1].update(metadata_version=written.version.version,
                              generated_at="2026-10-01T06:00:00+00:00")
    board.pin_write(index, "cpf_themes", type="json", created=later)

    assert main._reload_once(board) is True

    mirror = client.get("/indicators", params={"theme": "mirror"}).json()
    assert mirror[0]["label"] == "Water stress (relabelled)"
    generated = {t["theme_id"]: t["generated_at"] for t in client.get("/themes").json()}
    assert generated == {"planet": "2026-09-25T06:00:00+00:00",
                         "mirror": "2026-10-01T06:00:00+00:00"}
    assert main._reload_once(board) is False   # nothing new since
