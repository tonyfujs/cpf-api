"""
local_utils.py
==============
Local-only utilities for ad-hoc data validation and maintenance tasks.

These helpers are intended to be run by hand from a Python shell or script
on a developer machine. They are NOT imported by the FastAPI app and have
no effect on the running API.

Usage:
    from local_utils import check_code_validity
    from src.pin_store import get_board, read_snapshot
    obs = read_snapshot(get_board()).data
    bad = check_code_validity(obs)
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.data_inputs import load_country_reference, payloads_from_dir


def check_code_validity(data: pd.DataFrame, ref_path: str | Path | None = None) -> list[str]:
    """
    Return the country codes present in ``data`` (a tidy observations frame, e.g.
    the ``cpf_observations`` pin) that do not appear in the FMR country reference.

    Parameters
    ----------
    data : pd.DataFrame
        Tidy observations with a ``country_code`` column.
    ref_path : str | Path | None
        Directory of the FMR reference JSON files. Defaults to the recorded
        ``inputs/reference/`` copy.

    Returns
    -------
    list[str]
        Sorted, de-duplicated country codes in ``data`` absent from the
        reference. Empty if every code matches.
    """
    ref_df = load_country_reference(payloads_from_dir(ref_path))
    valid_codes = set(ref_df["country_code"].dropna().unique())
    data_codes = set(data["country_code"].dropna().unique())
    return sorted(data_codes - valid_codes)
