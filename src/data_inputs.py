"""
data_inputs.py
==============
Layer 1 – Static catalogue and data loaders.

Only the 'Data' and 'Ref' sheets are used as inputs.
Everything else is computed from those two sheets in analysis.py.

Exports
-------
INDICATOR_CATALOGUE  : list of dicts with keys
                           short_name, full_name, sector, direction, sub_category
INDICATOR_DIRECTION  : {short_name: "lower_is_better" | "higher_is_better"}
INDICATOR_SECTOR     : {short_name: sector}
INDICATOR_FULLNAME   : {short_name: full_name}
INDICATOR_SUBCATEGORY: {short_name: sub_category | None}
ALL_INDICATORS       : list of short names in catalogue order

VALID_REGIONS        : list of valid region strings
VALID_INCOME_GROUPS  : list of valid income-group strings
VALID_BENCHMARK_TYPES: ["region", "income_group"]

INCOME_GROUP_ABBREV  : {abbrev: full_name}  e.g. {"UMI": "Upper middle income"}
REGION_ABBREV        : {abbrev: full_name}  e.g. {"LCN": "Latin America & Caribbean"}

load_raw_data(filepath)         → tidy DataFrame from 'Data' sheet
load_country_reference(filepath)→ country lookup DataFrame from 'Ref' sheet
load_data(filepath)             → dict{"data": ..., "ref": ...}
"""

import pandas as pd
from pathlib import Path
import yaml

# ---------------------------------------------------------------------------
# Indicator catalogue
# ---------------------------------------------------------------------------
# direction = "lower_is_better"  → high raw value = worse outcome
#                                  → percentile rank is inverted: 1 − PERCENTRANK.INC
# direction = "higher_is_better" → standard PERCENTRANK.INC

INDICATOR_CATALOGUE = [
    # ── Agriculture ──────────────────────────────────────────────────────────
    {"short_name": "food_price_inflation",                     "full_name": "Food price inflation",                                                    "sector": "Agriculture",        "direction": "lower_is_better",  "sub_category": "Food and Nutrition"},
    {"short_name": "ipc_phase3_plus_population",               "full_name": "Population in Phase 3 food insecurity or above",                          "sector": "Agriculture",        "direction": "lower_is_better",  "sub_category": "Food and Nutrition"},
    {"short_name": "agrifood_ghg_emissions_co2e",              "full_name": "Greenhouse gas (GHG) emissions (CO2eq) (AR5) generated from agrifood systems", "sector": "Agriculture", "direction": "lower_is_better",  "sub_category": None},
    {"short_name": "stunting_height_for_age_pct",              "full_name": "Height-for-age <-2 SD (stunting)",                                        "sector": "Agriculture",        "direction": "lower_is_better",  "sub_category": "Food and Nutrition"},
    {"short_name": "crops_and_livestock_products_rice",        "full_name": "Crops and livestock products (Rice)",                                     "sector": "Agriculture",        "direction": "higher_is_better", "sub_category": None},
    {"short_name": "crops_and_livestock_products_cereals",     "full_name": "Crops and livestock products (Cereals n.e.c.)",                           "sector": "Agriculture",        "direction": "higher_is_better", "sub_category": None},
    {"short_name": "cereal_yield",                             "full_name": "Cereal yield (kg per hectare)",                                           "sector": "Agriculture",        "direction": "higher_is_better", "sub_category": "Production"},
    {"short_name": "irrig_agri_water_use_eff_usd_m3",          "full_name": "SDG 6.4.1. Irrigated Agriculture Water Use Efficiency (US$/m3)",          "sector": "Agriculture",        "direction": "higher_is_better", "sub_category": None},
    {"short_name": "wasted_overweight_stunted",                "full_name": "Wasted, Overweight or Stunted",                                           "sector": "Agriculture",        "direction": "lower_is_better",  "sub_category": None},
    {"short_name": "population%_unable_to_afford_health_ diet","full_name": "Percentage of the population unable to afford a healthy diet (percent)",  "sector": "Agriculture",        "direction": "lower_is_better",  "sub_category": "Food and Nutrition"},
    {"short_name": "jobs_indicators",                          "full_name": "Jobs indicator",                                                          "sector": "Agriculture",        "direction": "higher_is_better", "sub_category": "Jobs"},
    # ── Climate Change ────────────────────────────────────────────────────────
    {"short_name": "consecutive_dry_days",                     "full_name": "Number of Consecutive Dry Days",                                          "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Adaptation"},
    {"short_name": "days_heat_index_gt35c",                    "full_name": "Number of Days with Heat Index >35C",                                     "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Adaptation"},
    {"short_name": "total_ghg_emissions",                      "full_name": "Total greenhouse gas emissions",                                          "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Mitigation"},
    {"short_name": "ghg_excl_lulucf_per_capita_tco2e",         "full_name": "Total greenhouse gas emissions excluding LULUCF per capita (t CO2e/capita)", "sector": "Climate change", "direction": "lower_is_better",  "sub_category": None},
    {"short_name": "exposure_to_droughts",                     "full_name": "Exposure to Droughts",                                                    "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Adaptation"},
    {"short_name": "flood_occurrence",                         "full_name": "Flood occurrence (WRI)",                                                  "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Adaptation"},
    {"short_name": "carbon_intensity_ghg_gdp",                 "full_name": "Carbon intensity (GHG per unit of GDP)",                                  "sector": "Climate change",     "direction": "lower_is_better",  "sub_category": "Mitigation"},
    # ── Environment ───────────────────────────────────────────────────────────
    {"short_name": "ocean_health_index",                       "full_name": "Ocean Health Global Index Scores",                                        "sector": "Environment",        "direction": "higher_is_better", "sub_category": "Blue"},
    {"short_name": "hazardous_air_exposure_pct",               "full_name": "Percentage of people exposed to hazardous air quality",                   "sector": "Environment",        "direction": "lower_is_better",  "sub_category": "Brown"},
    {"short_name": "tree_cover_loss",                          "full_name": "Tree cover loss",                                                         "sector": "Environment",        "direction": "lower_is_better",  "sub_category": None},
    {"short_name": "protected_land_water_area_share",          "full_name": "Percentage of terrestrial and aquatic areas that are protected",          "sector": "Environment",        "direction": "higher_is_better", "sub_category": "Green"},
    {"short_name": "key_ecosystems_hectares",                  "full_name": "Hectares of key ecosystems (globally)",                                   "sector": "Environment",        "direction": "higher_is_better", "sub_category": "Green"},
    {"short_name": "marine_protected_areas",                   "full_name": "Marine protected areas (% of territorial waters)",                        "sector": "Environment",        "direction": "higher_is_better", "sub_category": "Blue"},
    {"short_name": "deforestation_our_world_data",             "full_name": "Deforestation",                                                           "sector": "Environment",        "direction": "lower_is_better",  "sub_category": "Green"},
    {"short_name": "forest_area",                              "full_name": "Forest area (% of land area)",                                            "sector": "Environment",        "direction": "higher_is_better", "sub_category": "Green"},
    # ── Social Development ────────────────────────────────────────────────────
    {"short_name": "civic_space_index",                        "full_name": "Civic Space Index",                                                       "sector": "Social Development", "direction": "higher_is_better", "sub_category": None},
    {"short_name": "insecure_in_neighborhood_pct",             "full_name": "Percentage of population who feels insecure living in their neighborhood", "sector": "Social Development", "direction": "lower_is_better",  "sub_category": None},
    {"short_name": "trust_most_people_pct",                    "full_name": "Percentage of population who think most people can be trusted",           "sector": "Social Development", "direction": "higher_is_better", "sub_category": None},
    {"short_name": "confidence_in_elections_pct",              "full_name": "Percentage of population with confidence in elections",                   "sector": "Social Development", "direction": "higher_is_better", "sub_category": None},
    {"short_name": "women_in_parliament_pct",                  "full_name": "Percentage of women in the parliament",                                   "sector": "Social Development", "direction": "higher_is_better", "sub_category": None},
    # ── Water ─────────────────────────────────────────────────────────────────
    {"short_name": "hydropower_gen_excl_pumped",               "full_name": "Electricity generation from hydropower (excl. pumped storage)",           "sector": "Water",              "direction": "higher_is_better", "sub_category": None},
    {"short_name": "water_stress_withdrawal_ratio",            "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources", "sector": "Water", "direction": "lower_is_better",  "sub_category": "Water resources"},
    {"short_name": "safely_managed_drinking_water_pct",        "full_name": "People using safely managed drinking water services (% of population)",   "sector": "Water",              "direction": "higher_is_better", "sub_category": "WASH"},
    {"short_name": "safely_managed_sanitation_pct",            "full_name": "People using safely managed sanitation services (% of population)",       "sector": "Water",              "direction": "higher_is_better", "sub_category": "WASH"},
    {"short_name": "SDG_Water",                                "full_name": "SDG 6.4.1. Water Use Efficiency (US$/m3)",                                "sector": "Water",              "direction": "higher_is_better", "sub_category": "Water resources"},
    {"short_name": "water_availability_per_capita",            "full_name": "Availability of water resources per capita (m3 per capita per year)",     "sector": "Water",              "direction": "higher_is_better", "sub_category": "Water resources"},
    {"short_name": "freshwater_resources%",                    "full_name": "Percentage of freshwater resources",                                      "sector": "Water",              "direction": "higher_is_better", "sub_category": None},
    {"short_name": "wetlands_loss_score",                      "full_name": "Wetlands loss score",                                                     "sector": "Water",              "direction": "lower_is_better",  "sub_category": "Water resources"},
]

# Derived lookup structures
_df = pd.DataFrame(INDICATOR_CATALOGUE)
INDICATOR_DIRECTION   = dict(zip(_df["short_name"], _df["direction"]))
INDICATOR_SECTOR      = dict(zip(_df["short_name"], _df["sector"]))
INDICATOR_FULLNAME    = dict(zip(_df["short_name"], _df["full_name"]))
INDICATOR_SUBCATEGORY = {ind["short_name"]: ind["sub_category"] for ind in INDICATOR_CATALOGUE}
ALL_INDICATORS        = _df["short_name"].tolist()

# ---------------------------------------------------------------------------
# Classification reference values
# ---------------------------------------------------------------------------

VALID_REGIONS = [
    "East Asia & Pacific",
    "Europe & Central Asia",
    "Latin America & Caribbean",
    "Middle East, North Africa, Afghanistan & Pakistan (excluding high income)",
    "North America",
    "South Asia",
    "Sub-Saharan Africa",
    "Sub-Saharan Africa (excluding high income)",
]

VALID_INCOME_GROUPS = [
    "High income",
    "Low income",
    "Lower middle income",
    "Upper middle income",
]

VALID_BENCHMARK_TYPES = ["region", "income_group"]

# Abbreviations used as column headers in Bar Chart_Global sheet
INCOME_GROUP_ABBREV = {
    "HIC": "High income",
    "LMI": "Lower middle income",
    "UMI": "Upper middle income",
    "LIC": "Low income",
}

# World Bank region abbreviations used as column headers in Bar Chart_Global sheet
REGION_ABBREV = {
    "EAS": "East Asia & Pacific",
    "ECS": "Europe & Central Asia",
    "LCN": "Latin America & Caribbean",
    "MEA": "Middle East, North Africa, Afghanistan & Pakistan (excluding high income)",
    "NAC": "North America",
    "SAS": "South Asia",
    "SSF": "Sub-Saharan Africa",
    "SSA": "Sub-Saharan Africa (excluding high income)",
}

# Reverse lookup: full region name → abbreviation
REGION_FULL_TO_ABBREV = {v: k for k, v in REGION_ABBREV.items()}


# Data sheet loader
def load_raw_data(filepath: str | Path) -> pd.DataFrame:
    """
    Load indicator observations from the 'Data' sheet.

    Returns a tidy DataFrame with columns:
        sector, indicator, indicator_short, country_code, country,
        year, value, region, income_group
    """
    df = pd.read_excel(filepath, sheet_name="Data")
    df = df.iloc[:, :9]                      # drop any trailing empty columns
    df.columns = [
        "sector", "indicator", "indicator_short",
        "country_code", "country", "year", "value",
        "region", "income_group",
    ]
    df["year"]  = pd.to_numeric(df["year"],  errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    #df = df.dropna(subset=["value", "year"])
    return df.reset_index(drop=True)

# Ref sheet loader

def load_country_reference(filepath: str | Path) -> pd.DataFrame:
    """
    Load the country classification table from the 'Ref' sheet.

    The header row is at row 5 (zero-indexed row 4).
    Returns a DataFrame with columns:
        country_code, country_name, region, income_group
    """
    ref = pd.read_excel(filepath, sheet_name="Ref", header=4)
    ref = ref[["Code", "Economy", "Region", "Income group"]].copy()
    ref.columns = ["country_code", "country_name", "region", "income_group"]
    ref = ref.dropna(subset=["country_code"])
    return ref.reset_index(drop=True)

# Indicator selection loader (from YAML)
def load_indicator_selection(filepath: str | Path) -> list[str]:
    """
    Load a YAML file that groups indicator short_names by sector.

    The YAML structure is:
        Agriculture:
          - food_price_inflation
          - ...
        Water:
          - ...

    Returns a flat list of short_names in INDICATOR_CATALOGUE order,
    validating each name against ALL_INDICATORS.

    Raises ValueError for any unrecognised short_name.
    """
    with open(filepath, "r") as f:
        selection: dict[str, list[str]] = yaml.safe_load(f)

    flat = [name for names in selection.values() for name in names]

    unknown = set(flat) - set(ALL_INDICATORS)
    if unknown:
        raise ValueError(f"Unknown indicator short_names in YAML: {unknown}")

    # Preserve canonical catalogue ordering
    selected = set(flat)
    return [ind for ind in ALL_INDICATORS if ind in selected]

def load_aggregation_exclusions(filepath: str | Path) -> set[str]:
    """
    Load a YAML file that lists indicator short_names to exclude from
    sector-level aggregate calculations (bar_chart_sector_means).

    The YAML structure mirrors indicators.yaml:
        Climate change:
          - total_ghg_emissions
          - ...

    Returns a flat set of short_names.
    Raises ValueError for any unrecognised short_name.
    """
    with open(filepath, "r") as f:
        raw: dict[str, list[str]] = yaml.safe_load(f)

    if not raw:
        return set()

    flat = [name for names in raw.values() for name in names]

    unknown = set(flat) - set(ALL_INDICATORS)
    if unknown:
        raise ValueError(f"Unknown indicator short_names in aggregation_exclusions: {unknown}")

    return set(flat)


# Convenience loader
def load_data(filepath: str | Path) -> dict:
    """
    Load both input sheets and return a dict with keys 'data' and 'ref'.

    Parameters
    ----------
    filepath : path to the Excel workbook

    Returns
    -------
    {"data": <raw observations DataFrame>, "ref": <country reference DataFrame>}
    """
    return {
        "data": load_raw_data(filepath),
        "ref":  load_country_reference(filepath),
    }

