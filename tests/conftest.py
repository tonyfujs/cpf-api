"""
Shared test fixtures for the CPF API test suite.

All test data is constructed programmatically — the Excel file is never required.
"""

import pandas as pd
import pytest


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
        ("Agriculture", "Cereal yield", "cereal_yield", "AAA", "Alpha", 2018, 10.0, "Region1", "High income"),
        ("Agriculture", "Cereal yield", "cereal_yield", "BBB", "Beta",  2018, 20.0, "Region1", "Low income"),
        ("Agriculture", "Cereal yield", "cereal_yield", "CCC", "Gamma", 2018, 30.0, "Region2", "Low income"),
        ("Agriculture", "Cereal yield", "cereal_yield", "AAA", "Alpha", 2015, 8.0,  "Region1", "High income"),
        ("Agriculture", "Cereal yield", "cereal_yield", "BBB", "Beta",  2015, 18.0, "Region1", "Low income"),
        # water_stress: 3 countries in 2019
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "AAA", "Alpha", 2019, 5.0,  "Region1", "High income"),
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "BBB", "Beta",  2019, 15.0, "Region1", "Low income"),
        ("Water", "Water stress", "water_stress_withdrawal_ratio", "CCC", "Gamma", 2019, 25.0, "Region2", "Low income"),
    ]
    return pd.DataFrame(rows, columns=[
        "sector", "indicator", "indicator_short", "country_code",
        "country", "year", "value", "region", "income_group",
    ])


@pytest.fixture
def sample_ref():
    """Minimal reference DataFrame matching load_country_reference() schema."""
    return pd.DataFrame([
        {"country_code": "AAA", "country_name": "Alpha", "region": "Region1", "income_group": "High income"},
        {"country_code": "BBB", "country_name": "Beta",  "region": "Region1", "income_group": "Low income"},
        {"country_code": "CCC", "country_name": "Gamma", "region": "Region2", "income_group": "Low income"},
    ])
