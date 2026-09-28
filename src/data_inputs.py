"""
data_inputs.py
==============
Layer 1 – country reference loaders and classification helpers.

Indicator observations and the country reference are produced by the standalone
``cpf-data360-sync`` refresh job (Data360 + FMR → pins); ``main.py`` reads those
pins at startup. This module keeps the reference-parsing and classification
helpers that remain on the API side:

  * the SDMX FMR reference parsing (regions / income groups / hierarchies),
  * ``_attach_classification_codes`` (attach region/income codes to observations),
  * ``configure`` — populate the region/income abbreviation globals from a ref,
  * ``sector_mean_exclusions`` — a theme's sector-aggregate exclusions, from its
    indicator metadata (``sector_mean: false``),
  * ``load_aggregation_exclusions`` — the legacy exclusion file, read only in
    legacy mode (``CPF_LEGACY_PINS=1``).

``configure`` is used by the running API, ``load_aggregation_exclusions`` only in
legacy mode (via ``pin_store``); the reference-parsing helpers (``load_country_reference``
etc.) are used by the test suite (``conftest.py``'s autouse fixture) and ``local_utils.py``.
The FMR payloads are passed in; ``payloads_from_dir`` reads the recorded ``inputs/reference/*.json``
for tests and offline use. (The live FMR/Data360 fetch now lives in cpf-data360-sync.)

Exports
-------
REGION_ABBREV        : {region_code: region_name}       — populated by configure()
INCOME_GROUP_ABBREV  : {income_group_code: income_name}  — populated by configure()
VALID_REGIONS        : list of region names              — populated by configure()
VALID_INCOME_GROUPS  : list of income-group names        — populated by configure()
UNCLASSIFIED_INCOME_GROUP_CODE : "INX"

load_country_reference(payloads)  → country reference DataFrame
payloads_from_dir(dir)            → dict of the five FMR payloads read from disk
configure(ref)                    → populate the abbreviation/validity globals
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

REFERENCE_DIR = Path(__file__).parent.parent / "inputs" / "reference"

# Logical name -> recorded JSON filename (for payloads_from_dir / tests).
_REFERENCE_FILES = {
    "economies": "fmr-economies.json",
    "regions": "fmr-regions.json",
    "income_groups": "fmr-income-groups.json",
    "region_classification": "fmr-region-classification.json",
    "income_classification": "fmr-income-classification.json",
}


# ---------------------------------------------------------------------------
# SDMX FMR parsing (Fusion-JSON)
# ---------------------------------------------------------------------------

def _load_json(filename: str, directory: str | Path | None = None) -> dict:
    """Read a recorded FMR JSON file from ``directory`` (default REFERENCE_DIR)."""
    directory = Path(directory) if directory is not None else REFERENCE_DIR
    with open(directory / filename, encoding="utf-8") as f:
        return json.load(f)


def payloads_from_dir(directory: str | Path | None = None) -> dict[str, dict]:
    """
    Build the five-structure payloads dict from recorded JSON on disk.

    Mirrors the sync job's live FMR reference fetch for tests / offline use.
    """
    return {name: _load_json(fname, directory) for name, fname in _REFERENCE_FILES.items()}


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


def _parse_economies(payload: dict) -> pd.DataFrame:
    """country_code, country_name from CL_REF_ECONOMY."""
    df = _parse_codelist_items(payload)
    return df.rename(columns={"id": "country_code", "name": "country_name"})


def _parse_regions(payload: dict) -> pd.DataFrame:
    """region_code, region from CL_REF_REGION."""
    df = _parse_codelist_items(payload)
    return df.rename(columns={"id": "region_code", "name": "region"})


def _parse_income_groups(payload: dict) -> pd.DataFrame:
    """income_group_code, income_group from CL_REF_INCOME_LEVEL."""
    df = _parse_codelist_items(payload)
    return df.rename(columns={"id": "income_group_code", "name": "income_group"})


def _parse_region_classification(payload: dict) -> pd.DataFrame:
    """
    country_code, region_code from H_WB_REGIONS.

    Filtered to top-level regions only — sub-regions like AFE/AFW are
    dropped so each country appears under exactly one region.
    """
    pairs = _parse_hierarchy_pairs(payload, root="WLD")
    pairs = pairs.rename(columns={"parent_code": "region_code", "child_code": "country_code"})
    top_level = _derive_top_level_region_codes(pairs)
    return (
        pairs[pairs["region_code"].isin(top_level)]
        [["country_code", "region_code"]]
        .reset_index(drop=True)
    )


def _parse_income_classification(payload: dict) -> pd.DataFrame:
    """country_code, income_group_code from H_WB_INCOME."""
    pairs = _parse_hierarchy_pairs(payload)
    return (
        pairs.rename(columns={"parent_code": "income_group_code", "child_code": "country_code"})
        [["country_code", "income_group_code"]]
        .reset_index(drop=True)
    )


def load_country_reference(payloads: dict[str, dict]) -> pd.DataFrame:
    """
    Build the country classification table by merging the five FMR structures.

    ``payloads`` is a dict keyed ``economies / regions / income_groups /
    region_classification / income_classification`` (see ``payloads_from_dir``;
    the live FMR fetch lives in the cpf-data360-sync repo).

    Returns a DataFrame with columns:
        country_code, country_name,
        region_code, region,
        income_group_code, income_group

    Only countries classified into both a top-level region and an income group
    appear. Sub-regions (AFE, AFW) are excluded so each country maps to one region.
    """
    economies = _parse_economies(payloads["economies"])
    regions = _parse_regions(payloads["regions"])
    region_class = _parse_region_classification(payloads["region_classification"])
    income_groups = _parse_income_groups(payloads["income_groups"])
    income_class = _parse_income_classification(payloads["income_classification"])

    df = (
        economies
        .merge(region_class, on="country_code", how="inner")
        .merge(regions, on="region_code", how="left")
        .merge(income_class, on="country_code", how="inner")
        .merge(income_groups, on="income_group_code", how="left")
    )
    return df[
        ["country_code", "country_name",
         "region_code", "region",
         "income_group_code", "income_group"]
    ].reset_index(drop=True)


def _attach_classification_codes(data: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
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


# ---------------------------------------------------------------------------
# Region / income-group globals — populated at startup via configure()
# ---------------------------------------------------------------------------
# These are mutated *in place* by configure() so that
# ``from src.data_inputs import INCOME_GROUP_ABBREV`` (in benchmarking.py) keeps
# a live view without needing re-import.

REGION_ABBREV: dict[str, str] = {}
INCOME_GROUP_ABBREV: dict[str, str] = {}
VALID_REGIONS: list[str] = []
VALID_INCOME_GROUPS: list[str] = []

# Code for the "Not classified" income group. Countries with this classification
# remain valid focal countries, but this group is never used as a peer set in
# aggregations (no mean_pr_INX column) nor as a benchmark target.
UNCLASSIFIED_INCOME_GROUP_CODE = "INX"


def configure(ref: pd.DataFrame) -> None:
    """
    Populate the region/income abbreviation and validity globals from a
    country-reference DataFrame. Idempotent; mutates the module dicts/lists in
    place so existing ``from ... import`` bindings stay valid.
    """
    region_map = (
        ref[["region_code", "region"]]
        .drop_duplicates()
        .sort_values("region_code")
        .set_index("region_code")["region"]
        .to_dict()
    )
    income_map = (
        ref[["income_group_code", "income_group"]]
        .drop_duplicates()
        .sort_values("income_group_code")
        .set_index("income_group_code")["income_group"]
        .to_dict()
    )
    REGION_ABBREV.clear()
    REGION_ABBREV.update(region_map)
    INCOME_GROUP_ABBREV.clear()
    INCOME_GROUP_ABBREV.update(income_map)
    VALID_REGIONS.clear()
    VALID_REGIONS.extend(region_map.values())
    VALID_INCOME_GROUPS.clear()
    VALID_INCOME_GROUPS.extend(income_map.values())


# ---------------------------------------------------------------------------
# Sector-aggregate exclusions
# ---------------------------------------------------------------------------

def sector_mean_exclusions(indicator_metadata: dict[str, dict]) -> set[str]:
    """
    Short names kept out of their sector's mean: those whose metadata carries
    ``sector_mean: false``. A missing flag means ``true``.
    """
    return {
        short for short, meta in indicator_metadata.items()
        if meta.get("sector_mean", True) is False
    }


def load_aggregation_exclusions(
    filepath: str | Path,
    valid_short_names: set[str] | None = None,
) -> set[str]:
    """
    Load a YAML file listing indicator short_names to exclude from sector-level
    aggregate calculations (percentile_rank_sector_mean).

    The YAML structure is ``{sector: [short_name, ...]}``. Returns a flat set of
    short_names. If ``valid_short_names`` is given, names outside it are logged
    at WARNING and dropped. Empty/None file → empty set.
    """
    with open(filepath, "r", encoding="utf-8") as f:
        raw: dict[str, list[str]] = yaml.safe_load(f)

    if not raw:
        return set()

    flat = {name for names in raw.values() for name in (names or [])}

    if valid_short_names is not None:
        unknown = flat - set(valid_short_names)
        if unknown:
            logger.warning(
                "Ignoring unknown indicator short_names in aggregation_exclusions: %s",
                sorted(unknown),
            )
            flat -= unknown

    return flat
