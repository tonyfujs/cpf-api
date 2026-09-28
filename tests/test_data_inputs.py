"""
Unit tests for src/data_inputs.py — FMR reference parsing, the configure()
seam, classification-code attachment, and the aggregation-exclusion loader.

No Excel file and no live network are required: reference parsing uses the
recorded JSON fixtures under tests/fixtures/reference/.
"""

import logging
from pathlib import Path

import pandas as pd
import pytest

from src.data_inputs import (
    INCOME_GROUP_ABBREV,
    REGION_ABBREV,
    VALID_INCOME_GROUPS,
    VALID_REGIONS,
    _attach_classification_codes,
    _derive_top_level_region_codes,
    _parse_codelist_items,
    _parse_economies,
    _parse_hierarchy_pairs,
    _parse_income_classification,
    _parse_income_groups,
    _parse_region_classification,
    _parse_regions,
    configure,
    load_aggregation_exclusions,
    load_country_reference,
    payloads_from_dir,
    sector_mean_exclusions,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "reference"


@pytest.fixture
def fixture_payloads():
    return payloads_from_dir(FIXTURE_DIR)


# ===================================================================
# Classification constants (populated by the autouse configure() fixture
# in conftest, from the real inputs/reference — 7 regions, 5 income groups)
# ===================================================================

class TestClassificationConstants:

    def test_valid_regions_count(self):
        assert len(VALID_REGIONS) == 7

    def test_valid_income_groups_count(self):
        assert len(VALID_INCOME_GROUPS) == 5

    def test_income_group_abbrev_values_match(self):
        for abbrev, full in INCOME_GROUP_ABBREV.items():
            assert full in VALID_INCOME_GROUPS

    def test_region_abbrev_values_match(self):
        for abbrev, full in REGION_ABBREV.items():
            assert full in VALID_REGIONS

    def test_top_level_region_codes(self):
        assert set(REGION_ABBREV) == {"EAS", "ECS", "LCN", "MEA", "NAC", "SAS", "SSF"}

    def test_income_groups_include_inx(self):
        assert "INX" in INCOME_GROUP_ABBREV


# ===================================================================
# configure() seam
# ===================================================================

class TestConfigure:

    def test_configure_populates_maps_in_place(self):
        ref = pd.DataFrame([
            {"country_code": "AAA", "country_name": "Alpha",
             "region_code": "R2", "region": "Region Two",
             "income_group_code": "G1", "income_group": "Group One"},
            {"country_code": "BBB", "country_name": "Beta",
             "region_code": "R1", "region": "Region One",
             "income_group_code": "G2", "income_group": "Group Two"},
        ])
        # Same object identity is preserved (in-place mutation).
        region_obj, income_obj = REGION_ABBREV, INCOME_GROUP_ABBREV
        configure(ref)
        assert REGION_ABBREV is region_obj and INCOME_GROUP_ABBREV is income_obj
        assert REGION_ABBREV == {"R1": "Region One", "R2": "Region Two"}   # sorted by code
        assert INCOME_GROUP_ABBREV == {"G1": "Group One", "G2": "Group Two"}
        assert VALID_REGIONS == ["Region One", "Region Two"]
        assert set(VALID_INCOME_GROUPS) == {"Group One", "Group Two"}
        # Restore the real reference for subsequent tests.
        configure(load_country_reference(payloads_from_dir()))


# ===================================================================
# Generic SDMX parsers
# ===================================================================

def test_parse_codelist_items_extracts_id_and_english_name():
    payload = {
        "Codelist": [
            {"items": [
                {"id": "X", "names": [{"locale": "en", "value": "X-name"}]},
                {"id": "Y", "names": [
                    {"locale": "fr", "value": "Y-fr"},
                    {"locale": "en", "value": "Y-name"},
                ]},
            ]}
        ]
    }
    df = _parse_codelist_items(payload)
    assert list(df.columns) == ["id", "name"]
    assert df.iloc[1].to_dict() == {"id": "Y", "name": "Y-name"}


def test_parse_hierarchy_pairs_with_root():
    payload = {"Hierarchy": [{"codes": [
        {"id": "WLD", "codes": [
            {"id": "R1", "codes": [{"id": "AAA"}, {"id": "BBB"}]},
            {"id": "R2", "codes": [{"id": "CCC"}]},
        ]}
    ]}]}
    df = _parse_hierarchy_pairs(payload, root="WLD")
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("R1", "AAA"), ("R1", "BBB"), ("R2", "CCC"),
    ]


def test_parse_hierarchy_pairs_without_root():
    payload = {"Hierarchy": [{"codes": [
        {"id": "G1", "codes": [{"id": "AAA"}]},
        {"id": "G2", "codes": [{"id": "BBB"}, {"id": "CCC"}]},
    ]}]}
    df = _parse_hierarchy_pairs(payload)
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("G1", "AAA"), ("G2", "BBB"), ("G2", "CCC"),
    ]


def test_derive_top_level_region_codes_strict_subset_excluded():
    pairs = pd.DataFrame([
        {"region_code": "R1", "country_code": "AAA"},
        {"region_code": "R1", "country_code": "BBB"},
        {"region_code": "R1", "country_code": "CCC"},
        {"region_code": "R2", "country_code": "BBB"},   # ⊂ R1
        {"region_code": "R3", "country_code": "DDD"},   # disjoint
    ])
    assert _derive_top_level_region_codes(pairs) == {"R1", "R3"}


# ===================================================================
# Per-structure parser wrappers (now take a payload)
# ===================================================================

def test_payloads_from_dir_returns_five_structures(fixture_payloads):
    assert set(fixture_payloads) == {
        "economies", "regions", "income_groups",
        "region_classification", "income_classification",
    }


def test_parse_economies(fixture_payloads):
    df = _parse_economies(fixture_payloads["economies"])
    assert list(df.columns) == ["country_code", "country_name"]
    assert df.set_index("country_code").loc["AAA", "country_name"] == "Alphaland"


def test_parse_regions(fixture_payloads):
    df = _parse_regions(fixture_payloads["regions"])
    assert list(df.columns) == ["region_code", "region"]
    assert df.set_index("region_code").loc["R1", "region"] == "Region One"


def test_parse_region_classification_filters_to_top_level(fixture_payloads):
    df = _parse_region_classification(fixture_payloads["region_classification"])
    assert set(df["region_code"].unique()) == {"R1"}
    assert sorted(df["country_code"]) == ["AAA", "BBB", "CCC"]


def test_parse_income_groups(fixture_payloads):
    df = _parse_income_groups(fixture_payloads["income_groups"])
    assert set(df["income_group_code"]) == {"G1", "G2"}


def test_parse_income_classification(fixture_payloads):
    df = _parse_income_classification(fixture_payloads["income_classification"])
    assert df.set_index("country_code").loc["AAA", "income_group_code"] == "G1"


def test_load_country_reference_columns_and_inner_join(fixture_payloads):
    df = load_country_reference(fixture_payloads)
    assert list(df.columns) == [
        "country_code", "country_name",
        "region_code", "region",
        "income_group_code", "income_group",
    ]
    # CCC has no income classification → dropped by inner join.
    assert set(df["country_code"]) == {"AAA", "BBB"}
    aaa = df.set_index("country_code").loc["AAA"]
    assert aaa["region"] == "Region One"
    assert aaa["income_group"] == "Group One"


def test_load_country_reference_real_payloads_from_dir():
    df = load_country_reference(payloads_from_dir())
    assert set(df.columns) >= {"country_code", "region_code", "income_group_code"}
    assert "PER" in set(df["country_code"])
    assert set(df["region_code"].unique()) == {"EAS", "ECS", "LCN", "MEA", "NAC", "SAS", "SSF"}


# ===================================================================
# _attach_classification_codes
# ===================================================================

def _make_ref():
    return pd.DataFrame([
        {"country_code": "PER", "country_name": "Peru",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "EGY", "country_name": "Egypt",
         "region_code": "MEA", "region": "MENA",
         "income_group_code": "LMC", "income_group": "Lower middle income"},
    ])


def test_attach_codes_merges_known_countries():
    out = _attach_classification_codes(
        pd.DataFrame([
            {"country_code": "PER", "indicator_short": "ind_a", "year": 2020, "value": 1.0},
            {"country_code": "EGY", "indicator_short": "ind_a", "year": 2020, "value": 2.0},
        ]),
        _make_ref(),
    )
    assert list(out["region_code"]) == ["LCN", "MEA"]
    assert list(out["income_group_code"]) == ["UMC", "LMC"]


def test_attach_codes_nan_for_unknown_country():
    out = _attach_classification_codes(
        pd.DataFrame([{"country_code": "ZZZ", "indicator_short": "ind_a", "year": 2020, "value": 1.0}]),
        _make_ref(),
    )
    assert pd.isna(out.iloc[0]["region_code"])


def test_attach_codes_drops_legacy_name_columns():
    out = _attach_classification_codes(
        pd.DataFrame([{"country_code": "PER", "indicator_short": "ind_a", "year": 2020,
                       "value": 1.0, "region": "Old", "income_group": "Old"}]),
        _make_ref(),
    )
    assert "region" not in out.columns and "income_group" not in out.columns
    assert out.iloc[0]["region_code"] == "LCN"


# ===================================================================
# load_aggregation_exclusions
# ===================================================================

class TestLoadAggregationExclusions:

    def test_valid_yaml(self, tmp_path):
        p = tmp_path / "excl.yaml"
        p.write_text("Climate change:\n  - total_ghg_emissions\n")
        assert load_aggregation_exclusions(p) == {"total_ghg_emissions"}

    def test_unknown_names_are_dropped_with_a_warning(self, tmp_path, caplog):
        p = tmp_path / "bad.yaml"
        p.write_text("Climate change:\n  - total_ghg_emissions\nFake:\n  - nonexistent_indicator\n")
        with caplog.at_level(logging.WARNING, logger="src.data_inputs"):
            result = load_aggregation_exclusions(p, valid_short_names={"total_ghg_emissions"})
        assert result == {"total_ghg_emissions"}
        assert "nonexistent_indicator" in caplog.text

    def test_no_validation_without_valid_set(self, tmp_path):
        p = tmp_path / "any.yaml"
        p.write_text("Fake:\n  - whatever\n")
        assert load_aggregation_exclusions(p) == {"whatever"}

    def test_empty_yaml_returns_empty_set(self, tmp_path):
        p = tmp_path / "empty.yaml"
        p.write_text("")
        assert load_aggregation_exclusions(p) == set()

    def test_multiple_sectors(self, tmp_path):
        p = tmp_path / "multi.yaml"
        p.write_text("Climate change:\n  - total_ghg_emissions\nAgriculture:\n  - cereal_yield\n")
        assert load_aggregation_exclusions(p) == {"total_ghg_emissions", "cereal_yield"}


# ===================================================================
# sector_mean_exclusions
# ===================================================================

def test_sector_mean_exclusions_keeps_only_explicit_false():
    metadata = {
        "total_ghg_emissions": {"sector": "Climate change", "sector_mean": False},
        "cereal_yield": {"sector": "Agriculture", "sector_mean": True},
        "forest_area": {"sector": "Environment"},
    }
    assert sector_mean_exclusions(metadata) == {"total_ghg_emissions"}
