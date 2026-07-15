"""
generate_enriched_yaml.py
=========================
One-time generator: build the *enriched* indicator-selection YAML for the
"planet" pillar from ``docs/cpf-diagnostic-indicators-groups.xlsx``.

The upstream selection YAML (WB-DECIS/cpf-indicator-selection) identifies each
indicator only by a ``DATASET:INDICATOR`` code. This backend also needs, per
indicator: ``short_name`` (stable API id), ``full_name``, ``group``
(-> pipeline sub_category), ``direction``, ``label``, and the *authoritative*
Data360 ``dataset_id`` (a.k.a. ``DATABASE_ID``).

Two facts learned from probing the live Data360 API drive this script:

1. ``DATABASE_ID`` **cannot** be derived by prefix-splitting the indicator code
   (e.g. ``AG_SH_OFFFR`` lives in database ``WB_AFS``; ``FAO_CP_23014`` in
   ``FAO_CP``). We resolve it from the Data360 *metadata* endpoint.
2. The xlsx's ``group`` column maps deterministically to sector, which is more
   reliable than the irregularly-merged sector cells in column A.

Run (from repo root, with the venv active)::

    python -m scripts.generate_enriched_yaml            # -> indicator-selection.yaml
    python -m scripts.generate_enriched_yaml --out foo.yaml --offline

``--offline`` skips the metadata calls and uses the recorded DATABASE_ID map
below (handy for reproducibility / no-network environments).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import openpyxl
import requests
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
XLSX_PATH = REPO_ROOT / "docs" / "cpf-diagnostic-indicators-groups.xlsx"
DEFAULT_OUT = REPO_ROOT / "indicator-selection.yaml"

METADATA_URL = "https://data360api.worldbank.org/data360/metadata"

# xlsx column indices (0-based) on the single sheet.
COL_SECTOR, COL_FULLNAME, COL_SHORT, COL_GROUP, COL_DIRECTION, COL_LABEL = 0, 1, 2, 3, 4, 5
COL_URL = 7

# group (col D) -> (sector nesting key). Deterministic and robust against the
# xlsx's merged/misplaced sector cells in column A.
GROUP_TO_SECTOR_KEY = {
    "Food and Nutrition": "agriculture",
    "Production": "agriculture",
    "Jobs": "agriculture",
    "Adaptation": "climate_change",
    "Mitigation": "climate_change",
    "Blue": "environment",
    "Brown": "environment",
    "Green": "environment",
    "Water resources": "water",
    "WASH": "water",
}
# Preserve a stable sector order in the emitted YAML.
SECTOR_ORDER = ["agriculture", "climate_change", "environment", "water"]

# short_name normalisation: drop the uppercase-first anomalies so ids are
# consistent snake_case. Other established ids (SDG_Water, the space-containing
# diet id) are kept verbatim for continuity.
SHORT_NAME_NORMALISE = {
    "Primary_Forest_Loss": "primary_forest_loss",
    "Forest_area": "forest_area",
}

# co2_intensity's "Data links" cell is a classic data.worldbank.org URL, not a
# Data360 one, so its indicator code can't be parsed from the URL.
INDICATOR_ID_OVERRIDE = {
    "co2_intensity": "WB_WDI_EN_GHG_CO2_RT_GDP_PP_KD",
}

# Recorded DATABASE_ID resolution (probed against the live metadata endpoint on
# 2026-07-15). Used as the source in --offline mode and as a cross-check.
RESOLVED_DATABASE_ID = {
    "FAO_CP_23014": "FAO_CP",
    "IPC_IPC_P3PLUS": "IPC_IPC",
    "UNICEF_DW_NT_ANT_HAZ_NE2": "UNICEF_DW",
    "WB_WDI_AG_YLD_CREL_KG": "WB_WDI",
    "FAO_CAHD_7005": "FAO_CAHD",
    "WB_WDI_SL_AGR_EMPL_ZS": "WB_WDI",
    "AG_SH_OFFFR": "WB_AFS",
    "WB_CCKP_CDD": "WB_CCKP",
    "WB_CCKP_HI35": "WB_CCKP",
    "WB_CLEAR_EXP_DRT": "WB_CLEAR",
    "FAO_AS_4543": "FAO_AS",
    "OWID_CB_TOTAL_GHG": "OWID_CB",
    "WB_WDI_EN_GHG_CO2_RT_GDP_PP_KD": "WB_WDI",
    "OHI_OHI_GIS": "OHI_OHI",
    "WB_CSC_EN_ATM_HAZA": "WB_CSC",
    "WB_CSC_ER_LND_HEAL": "WB_CSC",
    "WB_WDI_ER_MRN_PTMR_ZS": "WB_WDI",
    "WB_CSC_ER_PTD_TOTL_ZS": "WB_CSC",
    "WRI_GFW_PRFRST_LOSS": "WRI_GFW",
    "WB_WDI_AG_LND_FRST_ZS": "WB_WDI",
    "WB_WDI_ER_H2O_FWST_ZS": "WB_WDI",
    "WB_WDI_SH_H2O_SMDW_ZS": "WB_WDI",
    "WB_WDI_SH_STA_SMSS_ZS": "WB_WDI",
    "WB_CLEAR_AQUASTAT_4551": "WB_CLEAR",
    "WB_CLEAR_AQUASTAT_4158": "WB_CLEAR",
    "WB_CLEAR_WTL_NEW": "WB_CLEAR",
}


def _cell(row, idx):
    val = row[idx] if idx < len(row) else None
    if isinstance(val, str):
        val = val.strip()
    return val or None


def parse_xlsx(path: Path) -> list[dict]:
    """Extract the 26 planet indicator entries from the diagnostic xlsx."""
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.worksheets[0]
    entries: list[dict] = []
    for row in ws.iter_rows(values_only=True):
        short = _cell(row, COL_SHORT)
        group = _cell(row, COL_GROUP)
        full_name = _cell(row, COL_FULLNAME)
        # Skip header / blank rows.
        if not short or full_name == "Indicator Name":
            continue
        if group not in GROUP_TO_SECTOR_KEY:
            print(f"  WARN: skipping '{short}' — unknown group {group!r}", file=sys.stderr)
            continue

        direction_mark = _cell(row, COL_DIRECTION)
        direction = "higher_is_better" if direction_mark == "+" else "lower_is_better"
        if direction_mark not in ("+", "-"):
            print(f"  WARN: '{short}' has ambiguous direction {direction_mark!r} "
                  f"-> defaulting lower_is_better", file=sys.stderr)

        short_name = SHORT_NAME_NORMALISE.get(short, short)
        indicator_id = INDICATOR_ID_OVERRIDE.get(short_name)
        if indicator_id is None:
            url = _cell(row, COL_URL) or ""
            indicator_id = url.rstrip("/").rsplit("/", 1)[-1] if "/indicator/" in url else None
        if not indicator_id:
            print(f"  WARN: skipping '{short}' — could not resolve indicator_id "
                  f"(url={_cell(row, COL_URL)!r})", file=sys.stderr)
            continue

        entries.append({
            "sector_key": GROUP_TO_SECTOR_KEY[group],
            "short_name": short_name,
            "indicator_id": indicator_id,
            "full_name": full_name,
            "group": group,
            "direction": direction,
            "label": _cell(row, COL_LABEL) or full_name,
        })
    return entries


def resolve_database_id(indicator_id: str, session: requests.Session) -> str:
    """Resolve the authoritative Data360 DATABASE_ID for an indicator code."""
    resp = session.post(
        METADATA_URL,
        json={"query": f"series_description/idno eq '{indicator_id}'"},
        timeout=60,
    )
    resp.raise_for_status()
    values = resp.json().get("value") or []
    if not values:
        raise ValueError(f"no metadata record for indicator {indicator_id!r}")
    return values[0]["series_description"]["database_id"]


def build_document(entries: list[dict], *, offline: bool) -> dict:
    """Assemble the nested planet -> sector -> [entry] mapping."""
    session = None if offline else requests.Session()
    doc: dict = {"planet": {key: [] for key in SECTOR_ORDER}}

    for e in entries:
        code = e["indicator_id"]
        if offline:
            dataset_id = RESOLVED_DATABASE_ID.get(code)
            if dataset_id is None:
                raise ValueError(f"offline: no recorded DATABASE_ID for {code!r}")
        else:
            dataset_id = resolve_database_id(code, session)
            expected = RESOLVED_DATABASE_ID.get(code)
            flag = "" if expected in (None, dataset_id) else f"  (recorded was {expected})"
            print(f"  {e['short_name']:33s} {dataset_id}/{code}{flag}")

        doc["planet"][e["sector_key"]].append({
            "short_name": e["short_name"],
            "dataset_id": dataset_id,
            "indicator_id": code,
            "full_name": e["full_name"],
            "group": e["group"],
            "direction": e["direction"],
            "label": e["label"],
        })
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the enriched planet indicator YAML.")
    parser.add_argument("--xlsx", type=Path, default=XLSX_PATH)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--offline", action="store_true",
                        help="skip metadata calls; use the recorded DATABASE_ID map")
    args = parser.parse_args(argv)

    print(f"Reading {args.xlsx.relative_to(REPO_ROOT)} ...")
    entries = parse_xlsx(args.xlsx)
    print(f"Parsed {len(entries)} indicator entries. Resolving DATABASE_IDs "
          f"({'offline' if args.offline else 'live metadata'}) ...")
    doc = build_document(entries, offline=args.offline)

    header = (
        "# indicator-selection.yaml (enriched)\n"
        "# ----------------------------------\n"
        "# Generated from docs/cpf-diagnostic-indicators-groups.xlsx by\n"
        "# scripts/generate_enriched_yaml.py. Single source of indicator metadata\n"
        "# for the Data360 backend. Each entry: short_name (stable API id),\n"
        "# dataset_id (Data360 DATABASE_ID), indicator_id, full_name, group\n"
        "# (-> sub_category), direction, label. Sector = 2nd-level nesting key.\n"
    )
    body = yaml.safe_dump(doc, sort_keys=False, default_flow_style=False, allow_unicode=True)
    args.out.write_text(header + body, encoding="utf-8")

    n = sum(len(v) for v in doc["planet"].values())
    print(f"\nWrote {n} indicators to {args.out.relative_to(REPO_ROOT)}")
    for sector, items in doc["planet"].items():
        print(f"  {sector:14s} {len(items)}")


if __name__ == "__main__":
    main()
