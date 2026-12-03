"""
pin_store.py
============
Layer 1 – storage seam backed by the ``pins`` library.

The cpf-data360-sync refresh job publishes these pins; the API reads them at startup,
then again whenever the themes index changes (``reload_registry``):

  * ``cpf_observations_<theme>`` – tidy indicator observations (parquet)
  * ``cpf_metadata_<theme>``     – indicator_metadata + selection + records +
                                   fetch_report + provenance (json)
  * ``cpf_country_reference``    – country reference table, shared (parquet)
  * ``cpf_themes``               – the themes index, written last (json); it lists
                                   the other pins' names exactly as written, and
                                   the version of each to read

``load_registry`` reads the index named by ``CPF_PIN_THEMES`` and returns the
shared reference plus one :class:`ThemeSnapshot` per theme, each read at the
version the index names (the latest, for an index written before versions were
recorded), so every theme is a matching pair of pins. With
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
from dataclasses import dataclass, field, replace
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

# How often main's reload thread checks the themes index, in seconds; 0 turns it off.
RELOAD_SECONDS = int(os.getenv("CPF_RELOAD_SECONDS", "300"))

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
    index_version: str | None = None      # the themes index version read; None in legacy mode
    reference_version: str | None = None  # as the index names it; None if it names none
    failed: tuple = ()                    # listed theme ids whose pins could not be read


def index_version(board, name: str) -> str:
    """The latest version of the themes index pin."""
    return board.pin_meta(name).version.version


def read_index(board, name: str) -> tuple[dict, str]:
    """Read the themes index pin (written last by cpf-data360-sync); returns it and its version."""
    version = index_version(board, name)
    return board.pin_read(name, version=version), version


def _reclassify(data: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Replace the peer-group codes stored with the observations by the shared reference's."""
    stored = data.drop(columns=["region_code", "income_group_code"], errors="ignore")
    return data_inputs._attach_classification_codes(stored, ref)


def read_theme(board, entry: dict, ref: pd.DataFrame) -> ThemeSnapshot:
    """Load one theme from the pins its index ``entry`` names, at the versions it names."""
    meta = board.pin_read(entry["metadata_pin"], version=entry.get("metadata_version"))
    data = board.pin_read(entry["observations_pin"], version=entry.get("observations_version"))
    return ThemeSnapshot(
        theme_id=entry["theme_id"],
        theme_name=entry["theme_name"],
        order=entry["order"],
        generated_at=entry.get("generated_at"),
        data=_reclassify(data, ref),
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


def load_registry(board, legacy_exclusions_path: Path | None = None,
                  previous: Registry | None = None) -> Registry:
    """
    Load every theme listed in the index pin ``THEMES_PIN``, plus the shared reference.

    A theme whose pins cannot be read is logged at ERROR and listed in ``failed``:
    it keeps its snapshot from ``previous`` (a reload) if it has one, else it is
    left out. Fails if the index or the reference cannot be read, or if no theme
    loads. ``CPF_LEGACY_PINS=1`` reads the legacy single-theme pins instead, with
    the sector-mean exclusions from ``legacy_exclusions_path``.
    """
    if os.getenv("CPF_LEGACY_PINS") == "1":
        logger.warning("CPF_LEGACY_PINS=1: serving the legacy pins as theme 'planet'")
        return _load_legacy(board, legacy_exclusions_path)

    index, version = read_index(board, THEMES_PIN)
    ref = board.pin_read(index["reference_pin"], version=index.get("reference_version"))
    kept = previous.themes if previous is not None else {}
    themes, failed = {}, []
    for entry in sorted(index["themes"], key=lambda e: e["order"]):
        theme_id = entry["theme_id"]
        try:
            themes[theme_id] = read_theme(board, entry, ref)
        except Exception:
            failed.append(theme_id)
            if theme_id not in kept:
                logger.exception("Theme '%s' skipped: its pins could not be read", theme_id)
                continue
            logger.exception("Theme '%s': its pins could not be read; "
                             "serving the ones loaded before", theme_id)
            old = kept[theme_id]
            themes[theme_id] = replace(old, theme_name=entry["theme_name"], order=entry["order"],
                                       data=_reclassify(old.data, ref))
    if not themes:
        raise RuntimeError(f"No theme listed in '{THEMES_PIN}' could be loaded")
    return Registry(ref=ref, themes=themes, index_version=version,
                    reference_version=index.get("reference_version"), failed=tuple(failed))


def reload_registry(board, current: Registry) -> Registry | None:
    """
    ``current`` loaded afresh when the themes index has a new version, or when a
    theme failed to load last time (e.g. the API was not yet granted its pins).

    Returns ``None`` when there is nothing to reload, and always in legacy mode.
    Raises like ``load_registry`` when the index or the reference cannot be read.
    """
    if current.index_version is None:
        return None
    if index_version(board, THEMES_PIN) == current.index_version and not current.failed:
        return None
    return load_registry(board, previous=current)
