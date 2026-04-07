"""
local_utils.py
==============
Local-only utilities for ad-hoc data validation and maintenance tasks.

These helpers are intended to be run by hand from a Python shell or script
on a developer machine. They are NOT imported by the FastAPI app and have
no effect on the running API.

Usage:
from local_utils import check_code_validity
bad = check_code_validity("inputs/GRID_Master_Planet.xlsx", "inputs/reference")
"""
from __future__ import annotations

from pathlib import Path

from src import data_inputs
from src.data_inputs import load_raw_data, load_country_reference


def check_code_validity(data_path: str | Path, ref_path: str | Path) -> list[str]:
    """
    Return the list of country codes present in the Excel data file that
    do not appear in the JSON reference (the source-of-truth API export).

    Parameters
    ----------
    data_path : str | Path
        Path to the GRID Excel workbook (read via ``load_raw_data``).
    ref_path : str | Path
        Path to the directory containing the FMR reference JSON files
        (the same files normally read from ``inputs/reference/``).

    Returns
    -------
    list[str]
        Sorted, de-duplicated list of country codes from the Excel data
        sheet that are not present in the reference table. Empty list if
        every code matches.
    """
    data_df = load_raw_data(data_path)

    # load_country_reference() reads from data_inputs.REFERENCE_DIR. Temporarily
    # point it at the caller-supplied directory so the existing loader can be
    # reused unchanged.
    original_ref_dir = data_inputs.REFERENCE_DIR
    data_inputs.REFERENCE_DIR = Path(ref_path)
    try:
        ref_df = load_country_reference()
    finally:
        data_inputs.REFERENCE_DIR = original_ref_dir

    valid_codes = set(ref_df["country_code"].dropna().unique())
    data_codes = set(data_df["country_code"].dropna().unique())

    return sorted(data_codes - valid_codes)
