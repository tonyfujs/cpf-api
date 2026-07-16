"""
pin_store.py
============
Layer 1 – storage seam backed by the ``pins`` library.

The cpf-data360-sync refresh job publishes three pins; the API reads them at startup:

  * ``cpf_observations``       – tidy indicator observations (parquet)
  * ``cpf_country_reference``  – country reference table (parquet)
  * ``cpf_metadata``           – indicator_metadata + selection + records +
                                 fetch_report + provenance (json)

Board selection is by environment variable so the same code path serves local
development and Posit Connect:

  * ``CPF_PINS_BOARD=folder`` (default) → ``pins.board_folder(CPF_PINS_FOLDER)``
    (default folder ``data/pins``) — a local board, no server needed.
  * ``CPF_PINS_BOARD=connect``          → ``pins.board_connect()`` — reads
    ``CONNECT_SERVER`` + ``CONNECT_API_KEY`` from the environment.

``main`` uses ``get_board`` + ``read_snapshot`` (the sync job does the writing);
``write_snapshot`` is retained here for the pin round-trip test. Moving to Connect
is pure configuration.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import pandas as pd

OBS_PIN = os.getenv("CPF_PIN_OBSERVATIONS", "tfujs/cpf_observations")
REF_PIN = os.getenv("CPF_PIN_REFERENCE", "tfujs/cpf_country_reference")
META_PIN = os.getenv("CPF_PIN_METADATA", "tfujs/cpf_metadata")

# Keys stored inside the metadata pin that map to named Snapshot fields.
_NAMED_META_KEYS = ("indicator_metadata", "selection", "records", "generated_at")


@dataclass
class Snapshot:
    """In-memory view of the three pins, decoupled from pins mechanics."""

    data: pd.DataFrame
    ref: pd.DataFrame
    indicator_metadata: dict
    selection: list
    records: list
    generated_at: str | None = None
    extra: dict = field(default_factory=dict)


def get_board():
    """Return the configured pins board (local folder by default)."""
    import pins

    if os.getenv("CPF_PINS_BOARD", "folder") == "connect":
        return pins.board_connect()  # reads CONNECT_SERVER + CONNECT_API_KEY
    folder = os.getenv("CPF_PINS_FOLDER", "data/pins")
    os.makedirs(folder, exist_ok=True)
    return pins.board_folder(folder)


def write_snapshot(board, data: pd.DataFrame, ref: pd.DataFrame, metadata: dict) -> None:
    """
    Publish the three pins. ``metadata`` must carry at least
    ``indicator_metadata``, ``selection`` and ``records`` (plus any provenance
    such as ``generated_at`` / ``fetch_report``).
    """
    board.pin_write(data, OBS_PIN, type="parquet",
                    description="CPF tidy indicator observations (Data360)")
    board.pin_write(ref, REF_PIN, type="parquet",
                    description="CPF country classification reference (FMR)")
    board.pin_write(metadata, META_PIN, type="json",
                    description="CPF indicator metadata + selection + fetch report")


def read_snapshot(board) -> Snapshot:
    """Read the three pins into a :class:`Snapshot`."""
    meta = board.pin_read(META_PIN)
    extra = {k: v for k, v in meta.items() if k not in _NAMED_META_KEYS}
    return Snapshot(
        data=board.pin_read(OBS_PIN),
        ref=board.pin_read(REF_PIN),
        indicator_metadata=meta["indicator_metadata"],
        selection=meta["selection"],
        records=meta["records"],
        generated_at=meta.get("generated_at"),
        extra=extra,
    )
