"""
pin_store.py
============
Layer 1 – storage seam backed by the ``pins`` library.

The cpf-data360-sync refresh job publishes these pins; the API reads them at startup:

  * ``cpf_observations_<theme>`` – tidy indicator observations (parquet)
  * ``cpf_metadata_<theme>``     – indicator_metadata + selection + records +
                                   fetch_report + provenance (json)
  * ``cpf_country_reference``    – country reference table, shared (parquet)
  * ``cpf_themes``               – the themes index, written last (json); it lists
                                   the other pins' names exactly as written

``load_registry`` reads the index named by ``CPF_PIN_THEMES`` and returns the
shared reference plus one :class:`ThemeSnapshot` per theme. With
``CPF_LEGACY_PINS=1`` it reads the single-theme pins (``cpf_observations`` /
``cpf_country_reference`` / ``cpf_metadata``) instead and serves them as theme
``planet``.

Board selection is by environment variable so the same code path serves local
development and Posit Connect:

  * ``CPF_PINS_BOARD=folder`` (default) → ``pins.board_folder(CPF_PINS_FOLDER)``
    (default folder ``data/pins``) — a local board, no server needed.
  * ``CPF_PINS_BOARD=connect``          → ``pins.board_connect()`` — reads
    ``CONNECT_SERVER`` + ``CONNECT_API_KEY`` from the environment.

``main`` uses ``get_board`` + ``load_registry`` (the sync job does the writing);
``write_snapshot`` is retained here for the pin round-trip test. Moving to Connect
is pure configuration.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from src import data_inputs

logger = logging.getLogger(__name__)

# Legacy single-theme pins, read only when CPF_LEGACY_PINS=1.
OBS_PIN = os.getenv("CPF_PIN_OBSERVATIONS", "tfujs/cpf_observations")
REF_PIN = os.getenv("CPF_PIN_REFERENCE", "tfujs/cpf_country_reference")
META_PIN = os.getenv("CPF_PIN_METADATA", "tfujs/cpf_metadata")

# The themes index. Every other pin name comes from inside it, used verbatim.
THEMES_PIN = os.getenv("CPF_PIN_THEMES", "tfujs/cpf_themes")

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


@dataclass
class ThemeSnapshot:
    """One theme's data: what ``/get_data`` and ``/indicators`` serve for it."""

    theme_id: str
    theme_name: str
    order: int
    generated_at: str | None
    data: pd.DataFrame
    indicator_metadata: dict
    selection: list
    records: list
    exclusions: set = field(default_factory=set)


@dataclass
class Registry:
    """The shared country reference plus one ThemeSnapshot per theme, in ``order``."""

    ref: pd.DataFrame
    themes: dict  # {theme_id: ThemeSnapshot}


def read_index(board, name: str) -> dict:
    """Read the themes index pin (written last by cpf-data360-sync)."""
    return board.pin_read(name)


def _reclassify(data: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Replace the peer-group codes stored with the observations by the shared reference's."""
    stored = data.drop(columns=["region_code", "income_group_code"], errors="ignore")
    return data_inputs._attach_classification_codes(stored, ref)


def read_theme(board, entry: dict, ref: pd.DataFrame) -> ThemeSnapshot:
    """Load one theme from the pins its index ``entry`` names."""
    meta = board.pin_read(entry["metadata_pin"])
    return ThemeSnapshot(
        theme_id=entry["theme_id"],
        theme_name=entry["theme_name"],
        order=entry["order"],
        generated_at=entry.get("generated_at"),
        data=_reclassify(board.pin_read(entry["observations_pin"]), ref),
        indicator_metadata=meta["indicator_metadata"],
        selection=meta["selection"],
        records=meta["records"],
        exclusions=data_inputs.sector_mean_exclusions(meta["indicator_metadata"]),
    )


def _load_legacy(board, exclusions_path: Path | None) -> Registry:
    """Serve the single-theme pins as theme ``planet``, exclusions from the legacy YAML file."""
    snap = read_snapshot(board)
    exclusions = (
        data_inputs.load_aggregation_exclusions(exclusions_path, valid_short_names=set(snap.selection))
        if exclusions_path is not None else set()
    )
    planet = ThemeSnapshot(
        theme_id="planet",
        theme_name="Planet",
        order=1,
        generated_at=snap.generated_at,
        data=_reclassify(snap.data, snap.ref),
        indicator_metadata=snap.indicator_metadata,
        selection=snap.selection,
        records=snap.records,
        exclusions=exclusions,
    )
    return Registry(ref=snap.ref, themes={"planet": planet})


def load_registry(board, legacy_exclusions_path: Path | None = None) -> Registry:
    """
    Load every theme listed in the index pin ``THEMES_PIN``, plus the shared reference.

    A theme whose pins cannot be read is logged at ERROR and left out. Startup
    fails if the index or the reference cannot be read, or if no theme loads.
    ``CPF_LEGACY_PINS=1`` reads the legacy single-theme pins instead, with the
    sector-mean exclusions from ``legacy_exclusions_path``.
    """
    if os.getenv("CPF_LEGACY_PINS") == "1":
        logger.warning("CPF_LEGACY_PINS=1: serving the legacy pins as theme 'planet'")
        return _load_legacy(board, legacy_exclusions_path)

    index = read_index(board, THEMES_PIN)
    ref = board.pin_read(index["reference_pin"])
    themes = {}
    for entry in sorted(index["themes"], key=lambda e: e["order"]):
        try:
            themes[entry["theme_id"]] = read_theme(board, entry, ref)
        except Exception:
            logger.exception("Theme '%s' skipped: its pins could not be read", entry["theme_id"])
    if not themes:
        raise RuntimeError(f"No theme listed in '{THEMES_PIN}' could be loaded")
    return Registry(ref=ref, themes=themes)
