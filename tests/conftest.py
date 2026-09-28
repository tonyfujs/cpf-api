"""
Shared test fixtures for the CPF API test suite.

All test data is constructed programmatically — the Excel file is never required.
"""

import pandas as pd
import pytest


@pytest.fixture(scope="session", autouse=True)
def _configure_reference():
    """
    Populate data_inputs' region/income abbreviation globals from the recorded
    FMR reference (inputs/reference/*.json), reproducing the former import-time
    configuration (7 real regions, 5 income groups incl. INX). Required because
    benchmarking/analysis read INCOME_GROUP_ABBREV.keys() at call time.
    """
    from src import data_inputs

    ref = data_inputs.load_country_reference(data_inputs.payloads_from_dir())
    data_inputs.configure(ref)
    yield


# ---------------------------------------------------------------------------
# Generic fixtures (used by test_utils.py — simple region/income_group labels)
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_data():
    """
    Minimal tidy DataFrame matching load_raw_data() schema.

    3 countries (AAA, BBB, CCC), 2 indicators, 2–3 years.
    Every value is hand-chosen so expected outputs are paper-computable.

    Indicators:
      - cereal_yield        → higher_is_better (Agriculture)
      - water_stress_withdrawal_ratio → lower_is_better  (Water)
    """
    rows = [
        # cereal_yield: 3 countries in 2018, 2 in 2015
        ("Agriculture", "Cereal yield", "cereal_yield", "AAA", "Alpha", 2018, 10.0, "R01", "HIC"),
        ("Agriculture", "Cereal yield", "cereal_yield", "BBB", "Beta",  2018, 20.0, "R01", "LIC"),
        ("Agriculture", "Cereal yield", "cereal_yield", "CCC", "Gamma", 2018, 30.0, "R02", "LIC"),
        ("Agriculture", "Cereal yield", "cereal_yield", "AAA", "Alpha", 2015, 8.0,  "R01", "HIC"),
        ("Agriculture", "Cereal yield", "cereal_yield", "BBB", "Beta",  2015, 18.0, "R01", "LIC"),
        # water_stress: 3 countries in 2019
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "AAA", "Alpha", 2019, 5.0,  "R01", "HIC"),
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "BBB", "Beta",  2019, 15.0, "R01", "LIC"),
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "CCC", "Gamma", 2019, 25.0, "R02", "LIC"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region_code", "income_group_code",
    ])


@pytest.fixture
def sample_ref():
    """Minimal reference DataFrame matching load_country_reference() schema."""
    return pd.DataFrame([
        {"country_code": "AAA", "country_name": "Alpha",
         "region_code": "R01", "region": "Region1",
         "income_group_code": "HIC", "income_group": "High income"},
        {"country_code": "BBB", "country_name": "Beta",
         "region_code": "R01", "region": "Region1",
         "income_group_code": "LIC", "income_group": "Low income"},
        {"country_code": "CCC", "country_name": "Gamma",
         "region_code": "R02", "region": "Region2",
         "income_group_code": "LIC", "income_group": "Low income"},
    ])


# ---------------------------------------------------------------------------
# Analysis fixtures (use real WB region / income-group CODES matching
# data_inputs.py constants — INCOME_GROUP_ABBREV.keys() membership checks
# inside compute_all_group_mean_percentiles depend on real codes.)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def analysis_data():
    """
    Tidy DataFrame with real catalogue region/income_group codes.

    4 countries across 2 real regions and 2 real income groups.
    2 indicators from different sectors and directions.
    All years are post-2010.  With only 4 countries the >80 threshold
    will not be met, so get_best_year_for_indicator returns ">2010"
    and the post-2010 averaging path is exercised.
    """
    rows = [
        # cereal_yield (Agriculture, higher_is_better) — 4 countries, 2 years
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "PER", "Peru", 2018, 4000.0, "LCN", "UMC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "KEN", "Kenya", 2018, 1500.0, "SSF", "LIC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "COL", "Colombia", 2018, 4500.0, "LCN", "UMC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "TZA", "Tanzania", 2018, 1200.0, "SSF", "LIC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "PER", "Peru", 2015, 3800.0, "LCN", "UMC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "KEN", "Kenya", 2015, 1400.0, "SSF", "LIC"),
        # water_stress_withdrawal_ratio (Water, lower_is_better) — 4 countries, 1 year
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "PER", "Peru", 2019, 1.5, "LCN", "UMC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "KEN", "Kenya", 2019, 8.0, "SSF", "LIC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "COL", "Colombia", 2019, 1.0, "LCN", "UMC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "TZA", "Tanzania", 2019, 6.0, "SSF", "LIC"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region_code", "income_group_code",
    ])


@pytest.fixture(scope="module")
def analysis_ref():
    """Reference table with real region/income_group codes for 4 countries."""
    return pd.DataFrame([
        {"country_code": "PER", "country_name": "Peru",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "KEN", "country_name": "Kenya",
         "region_code": "SSF", "region": "Sub-Saharan Africa",
         "income_group_code": "LIC", "income_group": "Low income"},
        {"country_code": "COL", "country_name": "Colombia",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "TZA", "country_name": "Tanzania",
         "region_code": "SSF", "region": "Sub-Saharan Africa",
         "income_group_code": "LIC", "income_group": "Low income"},
    ])


@pytest.fixture(scope="module")
def analysis_data_with_inx():
    """
    Same shape as analysis_data but includes Ethiopia (ETH), which is classified
    as 'Not classified' (INX). Used to verify that INX is excluded from peer-group
    aggregations and that INX focal countries get None for income-group outputs.
    """
    rows = [
        # cereal_yield (Agriculture, higher_is_better)
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "PER", "Peru", 2018, 4000.0, "LCN", "UMC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "KEN", "Kenya", 2018, 1500.0, "SSF", "LIC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "COL", "Colombia", 2018, 4500.0, "LCN", "UMC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "TZA", "Tanzania", 2018, 1200.0, "SSF", "LIC"),
        ("Agriculture", "Cereal yield (kg per hectare)", "cereal_yield",
         "ETH", "Ethiopia", 2018, 2500.0, "SSF", "INX"),
        # water_stress_withdrawal_ratio (Water, lower_is_better)
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "PER", "Peru", 2019, 1.5, "LCN", "UMC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "KEN", "Kenya", 2019, 8.0, "SSF", "LIC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "COL", "Colombia", 2019, 1.0, "LCN", "UMC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "TZA", "Tanzania", 2019, 6.0, "SSF", "LIC"),
        ("Water", "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
         "water_stress_withdrawal_ratio",
         "ETH", "Ethiopia", 2019, 4.0, "SSF", "INX"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region_code", "income_group_code",
    ])


@pytest.fixture(scope="module")
def analysis_ref_with_inx():
    """Reference table including ETH (Ethiopia) as an INX-classified country."""
    return pd.DataFrame([
        {"country_code": "PER", "country_name": "Peru",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "KEN", "country_name": "Kenya",
         "region_code": "SSF", "region": "Sub-Saharan Africa",
         "income_group_code": "LIC", "income_group": "Low income"},
        {"country_code": "COL", "country_name": "Colombia",
         "region_code": "LCN", "region": "Latin America & Caribbean",
         "income_group_code": "UMC", "income_group": "Upper middle income"},
        {"country_code": "TZA", "country_name": "Tanzania",
         "region_code": "SSF", "region": "Sub-Saharan Africa",
         "income_group_code": "LIC", "income_group": "Low income"},
        {"country_code": "ETH", "country_name": "Ethiopia",
         "region_code": "SSF", "region": "Sub-Saharan Africa",
         "income_group_code": "INX", "income_group": "Not classified"},
    ])


@pytest.fixture
def indicator_metadata():
    """
    Indicator metadata dict for the two test indicators.
    Matches the structure returned by build_indicator_metadata().
    """
    return {
        "cereal_yield": {
            "direction": "higher_is_better",
            "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production",
        },
        "water_stress_withdrawal_ratio": {
            "direction": "lower_is_better",
            "sector": "Water",
            "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
            "sub_category": "Water resources",
        },
    }
