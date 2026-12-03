"""Round-trip tests for src/pin_store.py against a local pins board (no Connect)."""

import copy
import logging
from datetime import datetime
from types import SimpleNamespace

import pandas as pd
import pins
import pytest

import src.pin_store
from src.pin_store import (
    Snapshot,
    load_registry,
    read_snapshot,
    reload_registry,
    write_snapshot,
)


@pytest.fixture(autouse=True)
def _bare_pin_names(monkeypatch):
    """A folder board accepts only bare pin names; the defaults are owner-qualified for Connect."""
    monkeypatch.setattr(src.pin_store, "OBS_PIN", "cpf_observations")
    monkeypatch.setattr(src.pin_store, "REF_PIN", "cpf_country_reference")
    monkeypatch.setattr(src.pin_store, "META_PIN", "cpf_metadata")
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "cpf_themes")
    monkeypatch.delenv("CPF_LEGACY_PINS", raising=False)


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


# ===================================================================
# Theme registry (load_registry)
# ===================================================================

class FakeBoard:
    """Dict-backed stand-in for a pins board that records every name it is asked for.

    Unlike a folder board it accepts owner-qualified names, as a Connect board does.
    It keeps one version per pin (``v1``); ``write`` replaces a pin under the next one.
    """

    def __init__(self, pins_by_name):
        self.pins = pins_by_name
        self.versions = {name: 1 for name in pins_by_name}
        self.reads = []   # names passed to pin_read, in order
        self.metas = []   # names passed to pin_meta, in order

    def write(self, name, value):
        self.pins[name] = value
        self.versions[name] = self.versions.get(name, 0) + 1

    def _check(self, name, version=None):
        if name not in self.pins:
            raise pins.errors.PinsError(f"Cannot check version, since pin {name} does not exist")
        if version is not None and version != f"v{self.versions[name]}":
            raise pins.errors.PinsError(f"Pin {name} has no version {version}")

    def pin_meta(self, name):
        self.metas.append(name)
        self._check(name)
        return SimpleNamespace(version=SimpleNamespace(version=f"v{self.versions[name]}"))

    def pin_read(self, name, version=None):
        self.reads.append(name)
        self._check(name, version)
        value = self.pins[name]
        return value.copy() if isinstance(value, pd.DataFrame) else copy.deepcopy(value)


# The shared Infrastructure fixture (three indicators, three sectors).
_INFRA_INDICATORS = [
    ("Energy", "access_to_electricity", "Access to electricity (% of population)",
     "Access", "Access to electricity"),
    ("Water", "safely_managed_drinking_water",
     "People using safely managed drinking water services (% of population)",
     "WASH", "Safe drinking water"),
    ("ICT and digital", "internet_users", "Individuals using the Internet (% of population)",
     "Access", "Internet users"),
]


def _planet_metadata():
    meta = {k: v for k, v in _make_metadata().items() if k != "pillar"}
    meta["theme"] = "planet"
    meta["indicator_metadata"]["cereal_yield"]["sector_mean"] = True
    return meta


def _infra_metadata():
    indicator_metadata = {
        short: {"direction": "higher_is_better", "sector": sector, "full_name": full,
                "sub_category": group, "label": label, "sector_mean": True}
        for sector, short, full, group, label in _INFRA_INDICATORS
    }
    return {
        "indicator_metadata": indicator_metadata,
        "selection": [short for _, short, *_ in _INFRA_INDICATORS],
        "records": [
            {"short_name": short, "full_name": m["full_name"], "sector": m["sector"],
             "direction": m["direction"], "sub_category": m["sub_category"], "label": m["label"]}
            for short, m in indicator_metadata.items()
        ],
        "generated_at": "2026-09-22T06:00:00+00:00",
        "theme": "infrastructure",
    }


def _infra_data():
    return pd.DataFrame([
        {"sector": sector, "indicator": full, "indicator_short": short,
         "country_code": "PER", "country": "Peru", "year": 2020, "value": 90.0,
         "region_code": "LCN", "income_group_code": "UMC"}
        for sector, short, full, _, _ in _INFRA_INDICATORS
    ])


def _entry(theme_id, theme_name, order, owner=""):
    return {"theme_id": theme_id, "theme_name": theme_name, "order": order,
            "observations_pin": f"{owner}cpf_observations_{theme_id}",
            "metadata_pin": f"{owner}cpf_metadata_{theme_id}",
            "generated_at": f"2026-09-2{order}T06:00:00+00:00"}


def _theme_board(owner=""):
    """Index, shared reference and two themes, as cpf-data360-sync publishes them.

    The index lists Infrastructure (order 2) before Planet (order 1).
    """
    return FakeBoard({
        f"{owner}cpf_themes": {
            "schema_version": 1, "generated_at": "2026-09-25T06:00:00+00:00",
            "reference_pin": f"{owner}cpf_country_reference",
            "themes": [_entry("infrastructure", "Infrastructure", 2, owner),
                       _entry("planet", "Planet", 1, owner)],
        },
        f"{owner}cpf_country_reference": _make_ref(),
        f"{owner}cpf_observations_planet": _make_data(),
        f"{owner}cpf_metadata_planet": _planet_metadata(),
        f"{owner}cpf_observations_infrastructure": _infra_data(),
        f"{owner}cpf_metadata_infrastructure": _infra_metadata(),
    })


def _legacy_board():
    return FakeBoard({"cpf_observations": _make_data(), "cpf_country_reference": _make_ref(),
                      "cpf_metadata": _make_metadata()})


def test_registry_orders_themes_and_keeps_the_index_fields():
    registry = load_registry(_theme_board())

    assert list(registry.themes) == ["planet", "infrastructure"]
    infra = registry.themes["infrastructure"]
    assert (infra.theme_id, infra.theme_name, infra.order, infra.generated_at) == (
        "infrastructure", "Infrastructure", 2, "2026-09-22T06:00:00+00:00")
    assert infra.selection == ["access_to_electricity", "safely_managed_drinking_water", "internet_users"]
    assert infra.records == _infra_metadata()["records"]
    assert list(registry.ref["country_code"]) == ["PER"]
    # The index's own generated_at ("2026-09-21…", from _entry), not the metadata
    # pin's ("2026-07-15…", from _planet_metadata) — proves the index value wins.
    assert registry.themes["planet"].generated_at == "2026-09-21T06:00:00+00:00"


def test_registry_uses_the_index_pin_names_verbatim(monkeypatch):
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "sync-owner/cpf_themes")
    board = _theme_board(owner="sync-owner/")

    load_registry(board)

    assert board.reads == [
        "sync-owner/cpf_themes", "sync-owner/cpf_country_reference",
        "sync-owner/cpf_metadata_planet", "sync-owner/cpf_observations_planet",
        "sync-owner/cpf_metadata_infrastructure", "sync-owner/cpf_observations_infrastructure",
    ]


def test_registry_reads_the_dev_pin_names_verbatim(monkeypatch):
    """The DEV sync writes dev_-prefixed pins; only CPF_PIN_THEMES differs on the API."""
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "sync-owner/dev_cpf_themes")
    board = _theme_board(owner="sync-owner/dev_")

    registry = load_registry(board)

    assert list(registry.themes) == ["planet", "infrastructure"]
    assert board.reads == [
        "sync-owner/dev_cpf_themes", "sync-owner/dev_cpf_country_reference",
        "sync-owner/dev_cpf_metadata_planet", "sync-owner/dev_cpf_observations_planet",
        "sync-owner/dev_cpf_metadata_infrastructure", "sync-owner/dev_cpf_observations_infrastructure",
    ]


def test_registry_reads_a_folder_board(tmp_path):
    board = pins.board_folder(str(tmp_path))
    for name, value in _theme_board().pins.items():
        board.pin_write(value, name, type="parquet" if isinstance(value, pd.DataFrame) else "json")

    registry = load_registry(board)

    assert list(registry.themes) == ["planet", "infrastructure"]
    assert registry.themes["planet"].records == _planet_metadata()["records"]


def test_theme_whose_pins_cannot_be_read_is_skipped(caplog):
    board = _theme_board()
    del board.pins["cpf_metadata_infrastructure"]

    with caplog.at_level(logging.ERROR, logger="src.pin_store"):
        registry = load_registry(board)

    assert list(registry.themes) == ["planet"]
    assert [r.levelname for r in caplog.records] == ["ERROR"]
    assert "infrastructure" in caplog.text


def test_no_readable_theme_fails_startup():
    board = _theme_board()
    del board.pins["cpf_metadata_planet"], board.pins["cpf_metadata_infrastructure"]

    with pytest.raises(RuntimeError, match="No theme"):
        load_registry(board)


@pytest.mark.parametrize("missing", ["cpf_themes", "cpf_country_reference"])
def test_missing_index_or_reference_fails_startup(missing):
    board = _theme_board()
    del board.pins[missing]

    with pytest.raises(pins.errors.PinsError):
        load_registry(board)


def test_observations_are_reclassified_from_the_shared_reference():
    board = _theme_board()
    stale = _make_data().assign(region_code="SSF", income_group_code="LIC")
    board.pins["cpf_observations_planet"] = pd.concat(
        [stale, stale.assign(country_code="ZZZ", country="Nowhere")], ignore_index=True)

    data = load_registry(board).themes["planet"].data

    assert {"region_code", "income_group_code"} <= set(data.columns)
    assert not {"region_code_x", "region_code_y"} & set(data.columns)
    per = data[data["country_code"] == "PER"].iloc[0]
    assert (per["region_code"], per["income_group_code"]) == ("LCN", "UMC")
    assert data.loc[data["country_code"] == "ZZZ", "region_code"].isna().all()


def test_legacy_pins_are_ignored_without_the_flag():
    board = _legacy_board()

    with pytest.raises(pins.errors.PinsError):
        load_registry(board)
    assert (board.metas, board.reads) == (["cpf_themes"], [])


def test_legacy_mode_serves_the_legacy_pins_as_planet(monkeypatch):
    monkeypatch.setenv("CPF_LEGACY_PINS", "1")
    board = _legacy_board()
    # Stale codes, unlike the shared reference's ("LCN"/"UMC" for PER) — so the
    # assertions below can only pass if load_registry() reclassifies from the reference.
    board.pins["cpf_observations"] = _make_data().assign(region_code="SSF", income_group_code="LIC")

    registry = load_registry(board)

    assert "cpf_themes" not in board.reads
    assert list(registry.themes) == ["planet"]
    planet = registry.themes["planet"]
    assert (planet.theme_name, planet.order, planet.generated_at) == (
        "Planet", 1, "2026-07-15T00:00:00+00:00")
    assert planet.selection == ["cereal_yield"]
    assert planet.data.loc[0, "region_code"] == "LCN"
    assert planet.data.loc[0, "income_group_code"] == "UMC"


def test_theme_exclusions_come_from_sector_mean():
    board = _theme_board()
    board.pins["cpf_metadata_infrastructure"]["indicator_metadata"]["internet_users"]["sector_mean"] = False

    registry = load_registry(board)

    assert registry.themes["infrastructure"].exclusions == {"internet_users"}
    assert registry.themes["planet"].exclusions == set()


def test_legacy_exclusions_come_from_the_yaml_file(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("CPF_LEGACY_PINS", "1")
    path = tmp_path / "aggregation_exclusions.yaml"
    path.write_text("Agriculture:\n  - cereal_yield\nClimate change:\n  - total_ghg_emissions\n")

    with caplog.at_level(logging.WARNING, logger="src.data_inputs"):
        registry = load_registry(_legacy_board(), legacy_exclusions_path=path)

    assert registry.themes["planet"].exclusions == {"cereal_yield"}
    assert "total_ghg_emissions" in caplog.text


# ===================================================================
# Pin versions named by the index
# ===================================================================

def _write(board, value, name, day):
    """Write ``value`` as ``name`` dated 2026-01-<day>; returns the version written.

    An explicit date orders the versions: two writes within one second would
    otherwise sort by their random suffix.
    """
    kind = "parquet" if isinstance(value, pd.DataFrame) else "json"
    return board.pin_write(value, name, type=kind, created=datetime(2026, 1, day)).version.version


def _versioned_board(tmp_path, *, with_versions=True):
    """A folder board whose index names version 1 of each pin, then a newer observations pin."""
    board = pins.board_folder(str(tmp_path))
    ref_v = _write(board, _make_ref(), "cpf_country_reference", 1)
    obs_v1 = _write(board, _make_data(), "cpf_observations_planet", 1)
    meta_v = _write(board, _planet_metadata(), "cpf_metadata_planet", 1)
    entry = _entry("planet", "Planet", 1)
    index = {"schema_version": 1, "reference_pin": "cpf_country_reference", "themes": [entry]}
    if with_versions:
        index["reference_version"] = ref_v
        entry.update(observations_version=obs_v1, metadata_version=meta_v)
    _write(board, index, "cpf_themes", 1)
    # A later run wrote new observations but failed before its metadata and index.
    _write(board, _make_data().assign(value=-1.0), "cpf_observations_planet", 2)
    return board, obs_v1


def test_registry_reads_the_versions_the_index_names(tmp_path):
    board, obs_v1 = _versioned_board(tmp_path)

    registry = load_registry(board)

    assert board.pin_meta("cpf_observations_planet").version.version != obs_v1
    assert registry.themes["planet"].data["value"].tolist() == _make_data()["value"].tolist()
    assert registry.index_version == board.pin_meta("cpf_themes").version.version
    assert registry.reference_version == board.pin_meta("cpf_country_reference").version.version
    assert registry.failed == ()


def test_index_without_versions_reads_the_latest_pins(tmp_path):
    board, _ = _versioned_board(tmp_path, with_versions=False)

    registry = load_registry(board)

    assert (registry.themes["planet"].data["value"] == -1.0).all()
    assert registry.reference_version is None


# ===================================================================
# Reloading (reload_registry)
# ===================================================================

def _new_index(board, **planet_changes):
    """Publish a new version of the index, with ``planet_changes`` applied to Planet's entry."""
    index = copy.deepcopy(board.pins["cpf_themes"])
    planet = next(t for t in index["themes"] if t["theme_id"] == "planet")
    planet.update(planet_changes)
    board.write("cpf_themes", index)


def test_reload_is_none_while_the_index_is_unchanged():
    board = _theme_board()
    registry = load_registry(board)
    reads = list(board.reads)

    assert reload_registry(board, registry) is None
    assert board.reads == reads          # only the index version was checked
    assert board.metas == ["cpf_themes", "cpf_themes"]


def test_reload_serves_the_new_pins_once_the_index_changes():
    board = _theme_board()
    registry = load_registry(board)
    metadata = _planet_metadata()
    metadata["records"].append({**metadata["records"][0], "short_name": "new_indicator"})
    board.write("cpf_metadata_planet", metadata)
    _new_index(board, generated_at="2026-10-01T06:00:00+00:00", metadata_version="v2")

    reloaded = reload_registry(board, registry)

    planet = reloaded.themes["planet"]
    assert [r["short_name"] for r in planet.records][-1] == "new_indicator"
    assert planet.generated_at == "2026-10-01T06:00:00+00:00"
    assert reloaded.index_version == "v2"
    assert list(reloaded.themes) == ["planet", "infrastructure"]


def test_reload_keeps_a_theme_whose_new_pins_cannot_be_read(caplog):
    board = _theme_board()
    registry = load_registry(board)
    _new_index(board, generated_at="2026-10-01T06:00:00+00:00", metadata_version="v9")

    with caplog.at_level(logging.ERROR, logger="src.pin_store"):
        reloaded = reload_registry(board, registry)

    planet = reloaded.themes["planet"]
    assert planet.records == registry.themes["planet"].records
    assert planet.generated_at == registry.themes["planet"].generated_at
    assert reloaded.failed == ("planet",)
    assert "serving the ones loaded before" in caplog.text


def test_reload_retries_a_theme_that_failed_without_an_index_change():
    """A new theme is unreadable until the API is granted its pins: no new sync run follows."""
    board = _theme_board()
    infra_metadata = board.pins.pop("cpf_metadata_infrastructure")
    registry = load_registry(board)
    assert (list(registry.themes), registry.failed) == (["planet"], ("infrastructure",))

    still_failing = reload_registry(board, registry)
    assert still_failing is not None and still_failing.failed == ("infrastructure",)

    board.pins["cpf_metadata_infrastructure"] = infra_metadata   # access granted
    granted = reload_registry(board, still_failing)

    assert list(granted.themes) == ["planet", "infrastructure"]
    assert granted.failed == ()
    assert reload_registry(board, granted) is None


def test_reload_fails_when_the_new_index_cannot_be_read():
    board = _theme_board()
    registry = load_registry(board)
    _new_index(board)
    del board.pins["cpf_country_reference"]

    with pytest.raises(pins.errors.PinsError):
        reload_registry(board, registry)


def test_reload_does_nothing_in_legacy_mode(monkeypatch):
    monkeypatch.setenv("CPF_LEGACY_PINS", "1")
    board = _legacy_board()
    registry = load_registry(board)

    assert registry.index_version is None
    assert reload_registry(board, registry) is None
    assert board.metas == []
