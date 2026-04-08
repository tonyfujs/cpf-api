"""
Unit tests for src/data_inputs.py — catalogue constants and YAML loaders.

Tests validate structural integrity of constants without the Excel file,
and test YAML loaders with tmp_path fixtures.
"""

import pandas as pd
import pytest

from src.data_inputs import (
    ALL_INDICATORS,
    INCOME_GROUP_ABBREV,
    INDICATOR_CATALOGUE,
    INDICATOR_DIRECTION,
    INDICATOR_FULLNAME,
    INDICATOR_LABEL,
    INDICATOR_SECTOR,
    INDICATOR_SUBCATEGORY,
    REGION_ABBREV,
    REGION_FULL_TO_ABBREV,
    VALID_INCOME_GROUPS,
    VALID_REGIONS,
    _INDICATOR_SHORT_CANONICAL,
    build_indicator_metadata,
    load_aggregation_exclusions,
    load_indicator_catalogue,
    load_indicator_selection,
)


# ===================================================================
# Catalogue structural integrity
# ===================================================================

class TestIndicatorCatalogue:

    def test_catalogue_is_nonempty(self):
        # Structural guard: catalogue must contain at least one indicator.
        # For an exact count, see test_all_indicators_consistent_with_catalogue.
        assert len(INDICATOR_CATALOGUE) > 0

    def test_every_indicator_has_required_keys(self):
        required = {"short_name", "full_name", "sector", "direction", "label"}
        for ind in INDICATOR_CATALOGUE:
            assert required.issubset(set(ind.keys())), f"Missing keys in {ind}"

    def test_every_indicator_has_valid_direction(self):
        for ind in INDICATOR_CATALOGUE:
            assert ind["direction"] in {"higher_is_better", "lower_is_better"}, (
                f"Invalid direction for {ind['short_name']}: {ind['direction']}"
            )

    def test_every_indicator_has_nonempty_names(self):
        for ind in INDICATOR_CATALOGUE:
            assert ind["short_name"].strip(), "Empty short_name"
            assert ind["full_name"].strip(), "Empty full_name"

    def test_short_names_are_unique(self):
        names = [ind["short_name"] for ind in INDICATOR_CATALOGUE]
        assert len(names) == len(set(names)), "Duplicate short_names in catalogue"

    def test_valid_sectors(self):
        expected_sectors = {
            "Agriculture", "Climate change", "Environment",
            "Social Development", "Water",
        }
        actual_sectors = {ind["sector"] for ind in INDICATOR_CATALOGUE}
        assert actual_sectors == expected_sectors

    def test_every_indicator_has_sub_category_key(self):
        for ind in INDICATOR_CATALOGUE:
            assert "sub_category" in ind, f"Missing sub_category key in {ind['short_name']}"

    def test_sub_category_is_string_or_none(self):
        for ind in INDICATOR_CATALOGUE:
            val = ind["sub_category"]
            assert val is None or isinstance(val, str), (
                f"sub_category for {ind['short_name']} must be str or None, got {type(val)}"
            )

    def test_label_is_string_or_none(self):
        for ind in INDICATOR_CATALOGUE:
            val = ind["label"]
            assert val is None or isinstance(val, str), (
                f"label for {ind['short_name']} must be str or None, got {type(val)}"
            )


# ===================================================================
# Derived lookup dicts
# ===================================================================

class TestDerivedDicts:

    def test_indicator_direction_consistent(self):
        for ind in INDICATOR_CATALOGUE:
            assert INDICATOR_DIRECTION[ind["short_name"]] == ind["direction"]

    def test_indicator_sector_consistent(self):
        for ind in INDICATOR_CATALOGUE:
            assert INDICATOR_SECTOR[ind["short_name"]] == ind["sector"]

    def test_indicator_fullname_consistent(self):
        for ind in INDICATOR_CATALOGUE:
            assert INDICATOR_FULLNAME[ind["short_name"]] == ind["full_name"]

    def test_all_indicators_consistent_with_catalogue(self):
        # ALL_INDICATORS must mirror the catalogue exactly (same count).
        assert len(ALL_INDICATORS) == len(INDICATOR_CATALOGUE)

    def test_all_indicators_order_matches_catalogue(self):
        expected = [ind["short_name"] for ind in INDICATOR_CATALOGUE]
        assert ALL_INDICATORS == expected

    def test_indicator_subcategory_consistent(self):
        for ind in INDICATOR_CATALOGUE:
            assert INDICATOR_SUBCATEGORY[ind["short_name"]] == ind["sub_category"]

    def test_indicator_label_consistent(self):
        for ind in INDICATOR_CATALOGUE:
            assert INDICATOR_LABEL[ind["short_name"]] == ind.get("label")


# ===================================================================
# Classification reference constants
# ===================================================================

class TestClassificationConstants:

    def test_valid_regions_count(self):
        assert len(VALID_REGIONS) == 7

    def test_valid_income_groups_count(self):
        assert len(VALID_INCOME_GROUPS) == 5

    def test_income_group_abbrev_values_match(self):
        for abbrev, full in INCOME_GROUP_ABBREV.items():
            assert full in VALID_INCOME_GROUPS, (
                f"Abbrev '{abbrev}' maps to '{full}' not in VALID_INCOME_GROUPS"
            )

    def test_region_abbrev_values_match(self):
        for abbrev, full in REGION_ABBREV.items():
            assert full in VALID_REGIONS, (
                f"Abbrev '{abbrev}' maps to '{full}' not in VALID_REGIONS"
            )

    def test_region_full_to_abbrev_is_reverse(self):
        for abbrev, full in REGION_ABBREV.items():
            assert REGION_FULL_TO_ABBREV[full] == abbrev


# ===================================================================
# YAML loaders
# ===================================================================

class TestLoadIndicatorSelection:

    def test_valid_yaml(self, tmp_path):
        p = tmp_path / "good.yaml"
        p.write_text("Agriculture:\n  - cereal_yield\nWater:\n  - SDG_Water\n")
        result = load_indicator_selection(p)
        # Returns in catalogue order
        assert "cereal_yield" in result
        assert "SDG_Water" in result
        # cereal_yield comes before SDG_Water in catalogue
        assert result.index("cereal_yield") < result.index("SDG_Water")

    def test_rejects_unknown_indicator(self, tmp_path):
        p = tmp_path / "bad.yaml"
        p.write_text("Fake:\n  - nonexistent_indicator\n")
        with pytest.raises(ValueError, match="Unknown indicator"):
            load_indicator_selection(p)

    def test_preserves_catalogue_order(self, tmp_path):
        # Provide indicators in reverse order — result should follow catalogue order
        p = tmp_path / "reverse.yaml"
        p.write_text(
            "Water:\n  - wetlands_loss_score\n"
            "Agriculture:\n  - food_price_inflation\n"
        )
        result = load_indicator_selection(p)
        assert result == ["food_price_inflation", "wetlands_loss_score"]

    def test_single_indicator(self, tmp_path):
        p = tmp_path / "single.yaml"
        p.write_text("Water:\n  - SDG_Water\n")
        result = load_indicator_selection(p)
        assert result == ["SDG_Water"]


class TestLoadAggregationExclusions:

    def test_valid_yaml(self, tmp_path):
        p = tmp_path / "excl.yaml"
        p.write_text("Climate change:\n  - total_ghg_emissions\n")
        result = load_aggregation_exclusions(p)
        assert result == {"total_ghg_emissions"}

    def test_rejects_unknown_indicator(self, tmp_path):
        p = tmp_path / "bad.yaml"
        p.write_text("Fake:\n  - nonexistent_indicator\n")
        with pytest.raises(ValueError, match="Unknown indicator"):
            load_aggregation_exclusions(p)

    def test_empty_yaml_returns_empty_set(self, tmp_path):
        p = tmp_path / "empty.yaml"
        p.write_text("")
        result = load_aggregation_exclusions(p)
        assert result == set()

    def test_multiple_sectors(self, tmp_path):
        p = tmp_path / "multi.yaml"
        p.write_text(
            "Climate change:\n  - total_ghg_emissions\n"
            "Agriculture:\n  - food_price_inflation\n"
        )
        result = load_aggregation_exclusions(p)
        assert result == {"total_ghg_emissions", "food_price_inflation"}


# ===================================================================
# CSV catalogue loader
# ===================================================================

class TestLoadIndicatorCatalogue:

    def test_loads_csv_and_returns_list_of_dicts(self, tmp_path):
        csv = tmp_path / "catalogue.csv"
        csv.write_text(
            "short_name,full_name,sector,direction,sub_category,label\n"
            "ind_a,Full A,Env,higher_is_better,,\n"
            "ind_b,Full B,Water,lower_is_better,Blue,Short B\n"
        )
        result = load_indicator_catalogue(csv)
        assert len(result) == 2
        assert result[0]["short_name"] == "ind_a"
        assert result[0]["direction"] == "higher_is_better"
        assert result[0]["sub_category"] is None  # empty → None
        assert result[0]["label"] is None  # empty → None
        assert result[1]["sub_category"] == "Blue"
        assert result[1]["label"] == "Short B"

    def test_preserves_all_fields(self, tmp_path):
        csv = tmp_path / "catalogue.csv"
        csv.write_text(
            "short_name,full_name,sector,direction,sub_category,label\n"
            "cereal_yield,Cereal yield (kg per hectare),Agriculture,higher_is_better,Production,Cereal yield\n"
        )
        result = load_indicator_catalogue(csv)
        row = result[0]
        assert set(row.keys()) == {"short_name", "full_name", "sector", "direction", "sub_category", "label"}


# ===================================================================
# build_indicator_metadata
# ===================================================================

class TestBuildIndicatorMetadata:

    def test_returns_dict_keyed_by_short_name(self):
        result = build_indicator_metadata()
        assert isinstance(result, dict)
        assert "cereal_yield" in result
        assert set(result["cereal_yield"].keys()) == {"direction", "sector", "full_name", "sub_category", "label"}

    def test_consistent_with_catalogue(self):
        meta = build_indicator_metadata()
        assert len(meta) == len(INDICATOR_CATALOGUE)
        for ind in INDICATOR_CATALOGUE:
            assert meta[ind["short_name"]]["direction"] == ind["direction"]


# ===================================================================
# Indicator short name normalisation
# ===================================================================

class TestIndicatorShortCanonical:

    def test_every_catalogue_indicator_has_canonical_entry(self):
        for name in ALL_INDICATORS:
            assert name.lower() in _INDICATOR_SHORT_CANONICAL

    def test_canonical_maps_to_catalogue_name(self):
        for name in ALL_INDICATORS:
            assert _INDICATOR_SHORT_CANONICAL[name.lower()] == name

    def test_mixed_case_forest_area(self):
        assert _INDICATOR_SHORT_CANONICAL["forest_area"] == "forest_area"

    def test_mixed_case_deforestation(self):
        assert _INDICATOR_SHORT_CANONICAL["deforestation_our_world_data"] == "deforestation_our_world_data"

    def test_unknown_key_not_present(self):
        assert "nonexistent_indicator" not in _INDICATOR_SHORT_CANONICAL


# ===================================================================
# JSON reference loaders
# ===================================================================

from pathlib import Path
from src.data_inputs import _parse_codelist_items

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "reference"


def test_load_json_reads_fixture(monkeypatch):
    from src import data_inputs
    monkeypatch.setattr(data_inputs, "REFERENCE_DIR", FIXTURE_DIR)
    payload = data_inputs._load_json("fmr-economies.json")
    assert payload["Codelist"][0]["id"] == "CL_REF_ECONOMY"


def test_parse_codelist_items_extracts_id_and_english_name():
    payload = {
        "Codelist": [
            {
                "items": [
                    {"id": "X", "names": [{"locale": "en", "value": "X-name"}]},
                    {"id": "Y", "names": [
                        {"locale": "fr", "value": "Y-fr"},
                        {"locale": "en", "value": "Y-name"},
                    ]},
                ]
            }
        ]
    }
    df = _parse_codelist_items(payload)
    assert list(df.columns) == ["id", "name"]
    assert len(df) == 2
    assert df.iloc[0].to_dict() == {"id": "X", "name": "X-name"}
    assert df.iloc[1].to_dict() == {"id": "Y", "name": "Y-name"}


from src.data_inputs import _parse_hierarchy_pairs


def test_parse_hierarchy_pairs_with_root():
    """Region hierarchy: WLD root → regions → countries (two levels deep)."""
    payload = {
        "Hierarchy": [
            {
                "codes": [
                    {
                        "id": "WLD",
                        "codes": [
                            {"id": "R1", "codes": [{"id": "AAA"}, {"id": "BBB"}]},
                            {"id": "R2", "codes": [{"id": "CCC"}]},
                        ],
                    }
                ]
            }
        ]
    }
    df = _parse_hierarchy_pairs(payload, root="WLD")
    assert list(df.columns) == ["parent_code", "child_code"]
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("R1", "AAA"), ("R1", "BBB"), ("R2", "CCC"),
    ]


def test_parse_hierarchy_pairs_without_root():
    """Income hierarchy: top-level codes → countries (one level deep)."""
    payload = {
        "Hierarchy": [
            {
                "codes": [
                    {"id": "G1", "codes": [{"id": "AAA"}]},
                    {"id": "G2", "codes": [{"id": "BBB"}, {"id": "CCC"}]},
                ]
            }
        ]
    }
    df = _parse_hierarchy_pairs(payload)
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("G1", "AAA"), ("G2", "BBB"), ("G2", "CCC"),
    ]


from src.data_inputs import _derive_top_level_region_codes


def test_derive_top_level_region_codes_strict_subset_excluded():
    """R2 is a strict subset of R1, so only R1 (and disjoint R3) are top-level."""
    pairs = pd.DataFrame([
        {"region_code": "R1", "country_code": "AAA"},
        {"region_code": "R1", "country_code": "BBB"},
        {"region_code": "R1", "country_code": "CCC"},
        {"region_code": "R2", "country_code": "BBB"},  # ⊂ R1
        {"region_code": "R3", "country_code": "DDD"},  # disjoint
    ])
    assert _derive_top_level_region_codes(pairs) == {"R1", "R3"}


def test_derive_top_level_region_codes_no_overlap():
    """All regions disjoint → all are top-level."""
    pairs = pd.DataFrame([
        {"region_code": "R1", "country_code": "AAA"},
        {"region_code": "R2", "country_code": "BBB"},
    ])
    assert _derive_top_level_region_codes(pairs) == {"R1", "R2"}


# ===================================================================
# Per-file parser wrappers
# ===================================================================

import pytest
from src.data_inputs import (
    _parse_economies,
    _parse_regions,
    _parse_region_classification,
    _parse_income_groups,
    _parse_income_classification,
)


@pytest.fixture
def use_fixture_reference_dir(monkeypatch):
    from src import data_inputs
    monkeypatch.setattr(data_inputs, "REFERENCE_DIR", FIXTURE_DIR)


def test_parse_economies(use_fixture_reference_dir):
    df = _parse_economies()
    assert list(df.columns) == ["country_code", "country_name"]
    assert set(df["country_code"]) == {"AAA", "BBB", "CCC"}
    assert df.set_index("country_code").loc["AAA", "country_name"] == "Alphaland"


def test_parse_regions(use_fixture_reference_dir):
    df = _parse_regions()
    assert list(df.columns) == ["region_code", "region"]
    assert df.set_index("region_code").loc["R1", "region"] == "Region One"


def test_parse_region_classification_filters_to_top_level(use_fixture_reference_dir):
    """R2 is a sub-region of R1 in the fixture and must be excluded."""
    df = _parse_region_classification()
    assert list(df.columns) == ["country_code", "region_code"]
    assert set(df["region_code"].unique()) == {"R1"}
    assert sorted(df["country_code"]) == ["AAA", "BBB", "CCC"]


def test_parse_income_groups(use_fixture_reference_dir):
    df = _parse_income_groups()
    assert list(df.columns) == ["income_group_code", "income_group"]
    assert set(df["income_group_code"]) == {"G1", "G2"}


def test_parse_income_classification(use_fixture_reference_dir):
    df = _parse_income_classification()
    assert list(df.columns) == ["country_code", "income_group_code"]
    assert df.set_index("country_code").loc["AAA", "income_group_code"] == "G1"
    assert "CCC" not in set(df["country_code"])  # absent in fixture


from src.data_inputs import load_country_reference


def test_load_country_reference_returns_expected_columns_and_inner_join(use_fixture_reference_dir):
    df = load_country_reference()

    # Schema
    assert list(df.columns) == [
        "country_code", "country_name",
        "region_code", "region",
        "income_group_code", "income_group",
    ]

    # CCC has no income classification → dropped by inner join.
    assert set(df["country_code"]) == {"AAA", "BBB"}

    aaa = df.set_index("country_code").loc["AAA"]
    assert aaa["country_name"]      == "Alphaland"
    assert aaa["region_code"]       == "R1"
    assert aaa["region"]            == "Region One"
    assert aaa["income_group_code"] == "G1"
    assert aaa["income_group"]      == "Group One"


# ===================================================================
# _attach_classification_codes
# ===================================================================

from src.data_inputs import _attach_classification_codes


def _make_ref():
    return pd.DataFrame([
        {"country_code": "PER", "country_name": "Peru",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "EGY", "country_name": "Egypt",
         "region_code": "MEA", "region": "Middle East, North Africa, Afghanistan & Pakistan",
         "income_group_code": "LMC", "income_group": "Lower middle income"},
    ])


def test_attach_codes_merges_known_countries():
    ref = _make_ref()
    data = pd.DataFrame([
        {"country_code": "PER", "indicator_short": "ind_a", "year": 2020, "value": 1.0},
        {"country_code": "EGY", "indicator_short": "ind_a", "year": 2020, "value": 2.0},
    ])
    out = _attach_classification_codes(data, ref)
    assert list(out["region_code"]) == ["LCN", "MEA"]
    assert list(out["income_group_code"]) == ["UMC", "LMC"]


def test_attach_codes_nan_for_unknown_country():
    ref = _make_ref()
    data = pd.DataFrame([
        {"country_code": "ZZZ", "indicator_short": "ind_a", "year": 2020, "value": 1.0},
    ])
    out = _attach_classification_codes(data, ref)
    assert len(out) == 1
    assert pd.isna(out.iloc[0]["region_code"])
    assert pd.isna(out.iloc[0]["income_group_code"])


def test_attach_codes_drops_legacy_name_columns():
    ref = _make_ref()
    data = pd.DataFrame([
        {"country_code": "PER", "indicator_short": "ind_a", "year": 2020, "value": 1.0,
         "region": "Some Old Excel Label", "income_group": "Some Old Label"},
    ])
    out = _attach_classification_codes(data, ref)
    assert "region" not in out.columns
    assert "income_group" not in out.columns
    assert out.iloc[0]["region_code"] == "LCN"
    assert out.iloc[0]["income_group_code"] == "UMC"


def test_attach_codes_preserves_row_count_and_other_columns():
    ref = _make_ref()
    data = pd.DataFrame([
        {"country_code": "PER", "sector": "X", "indicator_short": "ind_a",
         "year": 2020, "value": 1.0, "country": "Peru"},
        {"country_code": "EGY", "sector": "Y", "indicator_short": "ind_a",
         "year": 2020, "value": 2.0, "country": "Egypt"},
    ])
    out = _attach_classification_codes(data, ref)
    assert len(out) == 2
    for col in ["sector", "indicator_short", "year", "value", "country"]:
        assert col in out.columns
