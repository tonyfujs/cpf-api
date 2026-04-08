"""
data_inputs.py
==============
Layer 1 – Static catalogue and data loaders.

Only the 'Data' and 'Ref' sheets are used as inputs.
Everything else is computed from those two sheets in analysis2.py.

Exports
-------
INDICATOR_CATALOGUE  : list of dicts with keys
                           short_name, full_name, sector, direction, sub_category, label
INDICATOR_DIRECTION  : {short_name: "lower_is_better" | "higher_is_better"}
INDICATOR_SECTOR     : {short_name: sector}
INDICATOR_FULLNAME   : {short_name: full_name}
INDICATOR_SUBCATEGORY: {short_name: sub_category | None}
INDICATOR_LABEL      : {short_name: label | None}
ALL_INDICATORS       : list of short names in catalogue order

VALID_REGIONS        : list of valid region strings
VALID_INCOME_GROUPS  : list of valid income-group strings

INCOME_GROUP_ABBREV  : {abbrev: full_name}  e.g. {"UMC": "Upper middle income"}
REGION_ABBREV        : {abbrev: full_name}  e.g. {"LCN": "Latin America & Caribbean"}

load_raw_data(filepath, ref)    → tidy DataFrame with region_code/income_group_code merged from ref
load_country_reference()        → country lookup DataFrame from 'Ref' sheet
load_data(filepath)             → dict{"data": ..., "ref": ...}
"""

import csv
import json

import pandas as pd
from pathlib import Path
import yaml

# ---------------------------------------------------------------------------
# Indicator catalogue
# ---------------------------------------------------------------------------
# direction = "lower_is_better"  → high raw value = worse outcome
#                                  → percentile rank is inverted: 1 − PERCENTRANK.INC
# direction = "higher_is_better" → standard PERCENTRANK.INC

CATALOGUE_PATH = Path(__file__).parent.parent / "inputs" / "indicator_catalogue.csv"
REFERENCE_DIR  = Path(__file__).parent.parent / "inputs" / "reference"


def load_indicator_catalogue(filepath: str | Path = CATALOGUE_PATH) -> list[dict]:
    """Load indicator catalogue from CSV. Empty sub_category/label → None."""
    records = []
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if not row["sub_category"]:
                row["sub_category"] = None
            if not row.get("label"):
                row["label"] = None
            records.append(dict(row))
    return records


def build_indicator_metadata() -> dict[str, dict]:
    """Build the v2 indicator metadata dict from INDICATOR_CATALOGUE."""
    return {
        ind["short_name"]: {
            "direction": ind["direction"],
            "sector": ind["sector"],
            "full_name": ind["full_name"],
            "sub_category": ind["sub_category"],
            "label": ind.get("label"),
        }
        for ind in INDICATOR_CATALOGUE
    }


INDICATOR_CATALOGUE = load_indicator_catalogue()

# Derived lookup structures
_df = pd.DataFrame(INDICATOR_CATALOGUE)
INDICATOR_DIRECTION   = dict(zip(_df["short_name"], _df["direction"]))
INDICATOR_SECTOR      = dict(zip(_df["short_name"], _df["sector"]))
INDICATOR_FULLNAME    = dict(zip(_df["short_name"], _df["full_name"]))
INDICATOR_SUBCATEGORY = {ind["short_name"]: ind["sub_category"] for ind in INDICATOR_CATALOGUE}
INDICATOR_LABEL       = {ind["short_name"]: ind.get("label") for ind in INDICATOR_CATALOGUE}
ALL_INDICATORS        = _df["short_name"].tolist()

# ---------------------------------------------------------------------------
# Classification reference values
# ---------------------------------------------------------------------------

# Case-insensitive mapping from Excel indicator_short → canonical catalogue name
_INDICATOR_SHORT_CANONICAL = {name.lower(): name for name in ALL_INDICATORS}


# ---------------------------------------------------------------------------
# JSON reference loaders (WB SDMX FMR API responses)
# ---------------------------------------------------------------------------

def _load_json(filename: str) -> dict:
    """Read a JSON file from REFERENCE_DIR and return the parsed dict."""
    with open(REFERENCE_DIR / filename, encoding="utf-8") as f:
        return json.load(f)


def _parse_codelist_items(payload: dict) -> pd.DataFrame:
    """
    Generic SDMX Codelist parser.

    Walks payload["Codelist"][0]["items"] and extracts each item's id and
    its English name (from names[*] where locale == "en").

    Returns a DataFrame with columns: id, name.
    """
    items = payload["Codelist"][0]["items"]
    rows = []
    for item in items:
        en_name = next(
            (n["value"] for n in item.get("names", []) if n.get("locale") == "en"),
            None,
        )
        rows.append({"id": item["id"], "name": en_name})
    return pd.DataFrame(rows, columns=["id", "name"])


def _parse_hierarchy_pairs(payload: dict, root: str | None = None) -> pd.DataFrame:
    """
    Generic SDMX Hierarchy parser.

    Yields (parent_code, child_code) pairs from a WB SDMX Hierarchy payload.

    If `root` is given, the function first descends into the matching root
    node (e.g. "WLD") and treats its children as the parent codes — used for
    the region hierarchy where countries sit two levels below the top.

    If `root` is None, the top-level codes are treated as parents and their
    immediate children as child codes — used for the income hierarchy where
    countries sit one level below the top.

    Returns a DataFrame with columns: parent_code, child_code.
    """
    top_codes = payload["Hierarchy"][0]["codes"]

    if root is not None:
        root_node = next(c for c in top_codes if c["id"] == root)
        parents = root_node.get("codes", [])
    else:
        parents = top_codes

    rows = []
    for parent in parents:
        for child in parent.get("codes", []):
            rows.append({"parent_code": parent["id"], "child_code": child["id"]})

    return pd.DataFrame(rows, columns=["parent_code", "child_code"])


def _derive_top_level_region_codes(region_class_pairs: pd.DataFrame) -> set[str]:
    """
    A region is "top-level" iff no other region's country set is a strict
    superset of its own.

    For the WB region hierarchy this yields {EAS, ECS, LCN, MEA, NAC, SAS, SSF}
    automatically — AFE and AFW are strict subsets of SSF, all other regions
    are pairwise disjoint.
    """
    by_region = region_class_pairs.groupby("region_code")["country_code"].apply(set)
    top_level = set()
    for code, countries in by_region.items():
        is_subsumed = any(
            other_code != code and countries < other_countries
            for other_code, other_countries in by_region.items()
        )
        if not is_subsumed:
            top_level.add(code)
    return top_level


def _parse_economies() -> pd.DataFrame:
    """country_code, country_name from CL_REF_ECONOMY."""
    df = _parse_codelist_items(_load_json("fmr-economies.json"))
    return df.rename(columns={"id": "country_code", "name": "country_name"})


def _parse_regions() -> pd.DataFrame:
    """region_code, region from CL_REF_REGION."""
    df = _parse_codelist_items(_load_json("fmr-regions.json"))
    return df.rename(columns={"id": "region_code", "name": "region"})


def _parse_income_groups() -> pd.DataFrame:
    """income_group_code, income_group from CL_REF_INCOME_LEVEL."""
    df = _parse_codelist_items(_load_json("fmr-income-groups.json"))
    return df.rename(columns={"id": "income_group_code", "name": "income_group"})


def _parse_region_classification() -> pd.DataFrame:
    """
    country_code, region_code from H_WB_REGIONS.

    Filtered to top-level regions only — sub-regions like AFE/AFW are
    dropped so each country appears under exactly one region.
    """
    pairs = _parse_hierarchy_pairs(
        _load_json("fmr-region-classification.json"),
        root="WLD",
    )
    pairs = pairs.rename(columns={"parent_code": "region_code", "child_code": "country_code"})
    top_level = _derive_top_level_region_codes(pairs)
    return (
        pairs[pairs["region_code"].isin(top_level)]
        [["country_code", "region_code"]]
        .reset_index(drop=True)
    )


def _parse_income_classification() -> pd.DataFrame:
    """country_code, income_group_code from H_WB_INCOME."""
    pairs = _parse_hierarchy_pairs(_load_json("fmr-income-classification.json"))
    return (
        pairs.rename(columns={"parent_code": "income_group_code", "child_code": "country_code"})
        [["country_code", "income_group_code"]]
        .reset_index(drop=True)
    )


def _attach_classification_codes(
    data: pd.DataFrame, ref: pd.DataFrame
) -> pd.DataFrame:
    """
    Attach region_code / income_group_code from ref on country_code.

    Drops legacy name columns (region, income_group) if present on input.
    Rows whose country_code is absent from ref receive NaN codes and are
    preserved — this is deliberate so global calculations still see them,
    while peer-group filters naturally exclude them.
    """
    df = data.drop(columns=["region", "income_group"], errors="ignore")
    return df.merge(
        ref[["country_code", "region_code", "income_group_code"]],
        on="country_code",
        how="left",
    )


# Data sheet loader
def load_raw_data(filepath: str | Path, ref: pd.DataFrame) -> pd.DataFrame:
    """
    Load indicator observations from the 'Data' sheet and attach
    region_code / income_group_code from the country reference table.

    Returns a tidy DataFrame with columns:
        sector, indicator, indicator_short, country_code, country,
        year, value, region_code, income_group_code

    The ``indicator_short`` column is normalised to match the canonical
    casing from the indicator catalogue so look-ups are consistent.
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
    # Normalise indicator_short to catalogue casing
    df["indicator_short"] = df["indicator_short"].map(
        lambda x: _INDICATOR_SHORT_CANONICAL.get(str(x).lower(), x)
    )
    df = _attach_classification_codes(df, ref)
    # TODO: investigate whether dropna is needed here — see QUESTIONS.md §best_year_global
    return df.reset_index(drop=True)

# Country reference loader
def load_country_reference() -> pd.DataFrame:
    """
    Build the country classification table by merging five SDMX JSON files
    sourced from the World Bank FMR API. All files are read from
    inputs/reference/:

        fmr-economies.json
        fmr-regions.json
        fmr-region-classification.json
        fmr-income-groups.json
        fmr-income-classification.json

    Returns a DataFrame with columns:
        country_code, country_name,
        region_code, region,
        income_group_code, income_group

    Only countries that are classified into both a top-level region and an
    income group appear in the result. Sub-regions (AFE, AFW) are excluded
    so that each country maps to exactly one region.
    """
    economies     = _parse_economies()
    regions       = _parse_regions()
    region_class  = _parse_region_classification()
    income_groups = _parse_income_groups()
    income_class  = _parse_income_classification()

    df = (
        economies
        .merge(region_class,  on="country_code",      how="inner")
        .merge(regions,       on="region_code",       how="left")
        .merge(income_class,  on="country_code",      how="inner")
        .merge(income_groups, on="income_group_code", how="left")
    )
    return df[
        ["country_code", "country_name",
         "region_code", "region",
         "income_group_code", "income_group"]
    ].reset_index(drop=True)

# ---------------------------------------------------------------------------
# Derived region & income-group constants
# ---------------------------------------------------------------------------
# These were previously hardcoded. They are now derived once at import time
# from the JSON-sourced country reference dataframe so that the JSON files in
# inputs/reference/ remain the single source of truth.

_REF_DF = load_country_reference()

REGION_ABBREV: dict[str, str] = (
    _REF_DF[["region_code", "region"]]
    .drop_duplicates()
    .sort_values("region_code")
    .set_index("region_code")["region"]
    .to_dict()
)

INCOME_GROUP_ABBREV: dict[str, str] = (
    _REF_DF[["income_group_code", "income_group"]]
    .drop_duplicates()
    .sort_values("income_group_code")
    .set_index("income_group_code")["income_group"]
    .to_dict()
)

VALID_REGIONS: list[str]       = list(REGION_ABBREV.values())
VALID_INCOME_GROUPS: list[str] = list(INCOME_GROUP_ABBREV.values())

# Code for the "Not classified" income group. Countries with this classification
# remain valid focal countries, but this group is never used as a peer set in
# aggregations (no mean_pr_INX column) nor as a benchmark target.
UNCLASSIFIED_INCOME_GROUP_CODE = "INX"

REGION_FULL_TO_ABBREV       = {v: k for k, v in REGION_ABBREV.items()}
INCOME_GROUP_FULL_TO_ABBREV = {v: k for k, v in INCOME_GROUP_ABBREV.items()}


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
    sector-level aggregate calculations (percentile_rank_sector_mean).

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
    ref = load_country_reference()
    return {
        "data": load_raw_data(filepath, ref),
        "ref":  ref,
    }

