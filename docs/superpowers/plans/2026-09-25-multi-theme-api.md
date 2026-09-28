# Multi-theme cpf-api Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve several themes from one API. At startup the API reads the themes index that cpf-data360-sync publishes, loads one snapshot per theme plus the shared country reference, and serves them through a new `GET /themes` and a `theme` parameter on `/get_data` and `/indicators`. A call that names no theme gets today's Planet response plus a `theme` echo.

**Architecture:** `src/pin_store.py` gains a registry loader. `load_registry(board)` reads the index pin named by `CPF_PIN_THEMES`, then the shared reference and each theme's two pins under the names the index lists, and returns `Registry(ref, themes={theme_id: ThemeSnapshot})` in tab order. Each theme's observations get their peer-group codes from the shared reference, and its sector-mean exclusions come from `sector_mean: false` in its metadata. `main.py` builds the registry once and picks one theme's snapshot per request. `utils.py`, `benchmarking.py` and `analysis.py` do not change. `CPF_LEGACY_PINS=1` serves today's single-theme pins as `planet`, so the API can ship before the new sync job.

**Tech Stack:** Python 3.11, FastAPI 0.141 / Starlette 1.7, pandas 3.0, pins 0.9.1, pytest 9.1, httpx 0.28 (the versions this plan was verified with; `requirements.txt` sets only lower bounds).

**Spec:** [`specs/2026-09-25-multi-theme-design.md`](https://github.com/WB-DECIS/cpf-report/blob/claude/vigilant-mayer-k6q1po/specs/2026-09-25-multi-theme-design.md) in cpf-report: section 3 ("API — `cpf-api`"), "Seams and owners", and Rollout steps 1–2. Read it before starting; this plan argues from it.

## Global Constraints

- **Vocabulary:** the concept is **theme** everywhere in new code and docs. The metadata pin's old `pillar` key is not read.
- **Default theme:** `DEFAULT_THEME = "planet"` in `main.py`. `/get_data` and `/indicators` without `theme` serve Planet.
- **Environment variables** (all read in `src/pin_store.py`):
  - `CPF_PIN_THEMES` — the index pin's name, default `tfujs/cpf_themes`. It is the only pin name the API takes from its configuration; every other name comes from inside the index and is used **verbatim**.
  - `CPF_LEGACY_PINS` — exactly `1` turns legacy mode on: `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` (today's defaults, unchanged) load as theme `planet` (name "Planet", order 1, `generated_at` from the legacy metadata pin), with exclusions from `aggregation_exclusions.yaml`. Legacy mode is never inferred.
- **Index pin** (written last by cpf-data360-sync, JSON):

  ```json
  {"schema_version": 1, "generated_at": "<iso>", "reference_pin": "<name as written>",
   "themes": [{"theme_id": "planet", "theme_name": "Planet", "order": 1,
               "observations_pin": "<name as written>", "metadata_pin": "<name as written>",
               "generated_at": "<iso of that theme's last publish>"}]}
  ```

- **Per-theme pins:** `cpf_observations_<id>` (parquet, today's columns) and `cpf_metadata_<id>` (JSON, today's keys with `pillar` renamed `theme`; every `indicator_metadata[short]` carries `sector_mean: bool`; `records` in list order). Shared: `cpf_country_reference`.
- **Startup:** an unreadable index or reference fails startup. A theme whose pins cannot be read is logged at ERROR (`logger.exception`) and left out of the registry and `/themes`. Zero loaded themes fails startup. `data_inputs.configure(ref)` runs once, on the shared reference.
- **Classification:** at load, drop `region_code` / `income_group_code` from each theme's observations, then call `data_inputs._attach_classification_codes(data, ref)` with the shared reference. Legacy mode does the same with the legacy reference.
- **Exclusions per theme:** `{s for s, m in indicator_metadata.items() if m.get("sector_mean", True) is False}`.
- **Status codes:** 404 means the country has no data in the theme (unchanged message, `Country '<x>' not found in dataset.`). 422 means an unknown theme, on `/get_data` and `/indicators`, with exactly `{"detail": "Unknown theme '<x>'. Valid themes: <ids joined by ', ' in order>"}`. `/get_data`'s missing-`country` 422 and its existing `ValueError` → 422 path are unchanged.
- **Responses:** `GET /themes` → `[{theme_id, theme_name, order, generated_at}]` in `order`. `/get_data` → today's four tables plus a top-level `"theme": "<id>"`. `/indicators` → the theme's stored `records` in stored order, each with `"theme": "<id>"` added as it is served; the stored records are not modified.
- **Layers:** `pin_store` stays the only pins I/O. `pin_store` may import `data_inputs` (both Layer 1). `utils.py`, `benchmarking.py` and `analysis.py` do not change.
- **Tests never touch the network.** Pin round-trips use `pins.board_folder(tmp_path)`. A folder board rejects names containing `/`, so the owner-qualified names of a Connect board are tested with a small dict-backed `FakeBoard`. `tests/test_main.py` keeps its pattern: patch `src.pin_store` and `src.data_inputs` inside `pytest.MonkeyPatch.context()`, then import `main` fresh.
- **Running tests:** from the repository root, in a virtual environment with `uv pip install -r requirements.txt -r requirements-dev.txt`: `python -m pytest` (`pyproject.toml` adds `-v --tb=short` and `pythonpath = ["."]`). Baseline before Task 0: `2 failed, 169 passed, 1 warning`.
- **Test noise:** the one warning, a `StarletteDeprecationWarning` ("Using httpx with starlette.testclient is deprecated"), comes from the installed Starlette, not from this code. Any other warning is a real problem.
- **Branch workflow** (spec → "Environments"): feature branch from `DEV` → PR into `DEV` (CI green) → Connect redeploys the DEV content (git-backed, tracks `DEV`) → check the DEV chain → PR `DEV` → `main` → PROD content redeploys. Hotfixes: branch from `main`, PR into `main`, then merge `main` back into `DEV`. `manifest.json` is regenerated on the feature branch and travels with the PRs. This repository has no CI yet, so "CI green" means `python -m pytest` passes on the branch.
- **Before Task 0, once (repository owner):** fast-forward `DEV` to `data360-backend-refactor`. `DEV` is an ancestor, 13 commits behind, so no merge commit is made:

  ```bash
  git fetch origin
  git checkout DEV
  git merge --ff-only origin/data360-backend-refactor
  git push origin DEV
  ```

  `main` catches up at the PROD promotion. Branch protection on `DEV` and `main` (PRs required, CODEOWNERS review) is set by the owner too.
- **DEV and PROD contents:** `dev-cpf-api` (exists) tracks `DEV` with `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes`; `cpf-api` tracks `main` with `CPF_PIN_THEMES=<sync-owner>/cpf_themes`. The API needs **no code change** for DEV: pin names come verbatim from the index, and only `CPF_PIN_THEMES` differs.
- **Commits:** conventional prefixes as in the history (`feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `chore:`). Work on branch `claude/vigilant-mayer-k6q1po`, which is based on `data360-backend-refactor` and so, after the fast-forward, is a feature branch off `DEV`; its PR goes into `DEV`, not `main`. Do not push or deploy.
- **Scope:** this repository only. cpf-data360-sync and cpf-report have their own plans, written against the spec's "Seams and owners" table.
- **Seams implemented** (spec → "Seams and owners"), consumer side of the first and producer side of the second:

  | Seam | Artifact | Producer (owns) | Consumer | Tested by |
  |---|---|---|---|---|
  | sync → api | `cpf_themes` index (pin names as written), `cpf_observations_<id>`, `cpf_metadata_<id>` (`records` in list order, `sector_mean` in `indicator_metadata`), `cpf_country_reference` | `cpf-data360-sync` | `cpf-api` (reads the index named by `CPF_PIN_THEMES`) | sync: index contents, record order; API: verbatim names, skipped theme, legacy switch |
  | api → report | `/themes`; `?theme=` on `/get_data` and `/indicators`; the `theme` echo; `/indicators` in list order; 404 = no data, 422 = unknown theme | `cpf-api` | `cpf-report` (`R/utils.R`, `R/themes_master.R`) | API endpoint tests; report API-client tests against mocked responses |

  The "sync → api, on Connect" row (viewer access per new pin, for both the `dev_*` and the PROD pins) is a runbook item: README (Task 5) and "After the tasks".
- **Which build prod runs:** the spec asks to confirm, before rollout step 1, which cpf-api build is deployed. This plan builds on the pins-based API (`data360-backend-refactor`, which `DEV` is fast-forwarded to); if production still runs the April 2026 Excel build, the pins-based API reaches `cpf-api` at the first `DEV` → `main` promotion.

## File map

| File | Status | Responsibility |
|---|---|---|
| `tests/test_pin_store.py` | modify | Bare pin names on the folder board; registry, legacy and exclusion tests |
| `src/pin_store.py` | modify | `THEMES_PIN`, `ThemeSnapshot`, `Registry`, `read_index()`, `read_theme()`, `load_registry()`, legacy loader |
| `src/data_inputs.py` | modify | `sector_mean_exclusions()`; `load_aggregation_exclusions()` warns instead of raising |
| `tests/test_data_inputs.py` | modify | The two exclusion helpers |
| `main.py` | modify | Registry at startup, `GET /themes`, `theme` on `/get_data` and `/indicators`, 422, echo |
| `tests/test_main.py` | modify | Two-theme registry fixture; endpoint tests |
| `tests/test_themes_e2e.py` | new | Folder board → `load_registry()` → endpoints: two themes sharing a sector name and a `short_name` |
| `README.md`, `CLAUDE.md` | modify | Environment variables, endpoints, legacy mode, deploy order |

---

### Task 0: Fix the pin round-trip tests

**Files:**
- Modify: `tests/test_pin_store.py` (imports; new autouse fixture)

**Interfaces:**
- Consumes: `src.pin_store.OBS_PIN` / `REF_PIN` / `META_PIN`, read by `write_snapshot()` / `read_snapshot()` at call time.
- Produces: an autouse fixture `_bare_pin_names` that every later test in this file relies on.

The two round-trip tests write the owner-qualified defaults (`tfujs/cpf_observations`, …) to `pins.board_folder`, which pins 0.9.1 rejects. The fix is in the tests: patch the three constants to bare names. The owner-qualified defaults stay, because they are right for Connect.

- [ ] **Step 1: Check you are on the branch**

```bash
git branch --show-current
```

Expected: `claude/vigilant-mayer-k6q1po`.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python -m pytest tests/test_pin_store.py`
Expected: FAIL — `2 failed`, both with `ValueError: Invalid pin name: tfujs/cpf_observations`.

- [ ] **Step 3: Use bare names in the tests**

In `tests/test_pin_store.py`, replace

```python
import pandas as pd
import pins

from src.pin_store import Snapshot, read_snapshot, write_snapshot
```

with

```python
import pandas as pd
import pins
import pytest

import src.pin_store
from src.pin_store import Snapshot, read_snapshot, write_snapshot


@pytest.fixture(autouse=True)
def _bare_pin_names(monkeypatch):
    """A folder board accepts only bare pin names; the defaults are owner-qualified for Connect."""
    monkeypatch.setattr(src.pin_store, "OBS_PIN", "cpf_observations")
    monkeypatch.setattr(src.pin_store, "REF_PIN", "cpf_country_reference")
    monkeypatch.setattr(src.pin_store, "META_PIN", "cpf_metadata")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_pin_store.py`
Expected: `2 passed`.

Run: `python -m pytest`
Expected: `171 passed, 1 warning`.

- [ ] **Step 5: Commit**

```bash
git add tests/test_pin_store.py
git commit -m "test: use bare pin names in the folder-board round-trip tests"
```

---

### Task 1: Theme registry in `src/pin_store.py`

**Files:**
- Modify: `src/pin_store.py` (module docstring; constants; new dataclasses and loaders after `read_snapshot()`)
- Test: `tests/test_pin_store.py`

**Interfaces:**
- Consumes: the index and per-theme pins described in Global Constraints; `data_inputs._attach_classification_codes(data, ref)`; `read_snapshot(board)` (legacy mode).
- Produces:
  - `THEMES_PIN` — `os.getenv("CPF_PIN_THEMES", "tfujs/cpf_themes")`
  - `ThemeSnapshot(theme_id, theme_name, order, generated_at, data, indicator_metadata, selection, records, exclusions=set())`
  - `Registry(ref, themes)` — `themes` is `{theme_id: ThemeSnapshot}` in ascending `order`
  - `read_index(board, name) -> dict`
  - `read_theme(board, entry, ref) -> ThemeSnapshot` — reads `entry["metadata_pin"]`, then `entry["observations_pin"]`
  - `load_registry(board) -> Registry` — Task 2 adds `legacy_exclusions_path`
- Unchanged: `Snapshot`, `read_snapshot()`, `write_snapshot()`, `OBS_PIN` / `REF_PIN` / `META_PIN` (legacy mode and the round-trip tests use them).

- [ ] **Step 1: Write the failing tests**

In `tests/test_pin_store.py`, replace

```python
import pandas as pd
import pins
import pytest

import src.pin_store
from src.pin_store import Snapshot, read_snapshot, write_snapshot


@pytest.fixture(autouse=True)
def _bare_pin_names(monkeypatch):
    """A folder board accepts only bare pin names; the defaults are owner-qualified for Connect."""
    monkeypatch.setattr(src.pin_store, "OBS_PIN", "cpf_observations")
    monkeypatch.setattr(src.pin_store, "REF_PIN", "cpf_country_reference")
    monkeypatch.setattr(src.pin_store, "META_PIN", "cpf_metadata")
```

with

```python
import copy
import logging

import pandas as pd
import pins
import pytest

import src.pin_store
from src.pin_store import Snapshot, load_registry, read_snapshot, write_snapshot


@pytest.fixture(autouse=True)
def _bare_pin_names(monkeypatch):
    """A folder board accepts only bare pin names; the defaults are owner-qualified for Connect."""
    monkeypatch.setattr(src.pin_store, "OBS_PIN", "cpf_observations")
    monkeypatch.setattr(src.pin_store, "REF_PIN", "cpf_country_reference")
    monkeypatch.setattr(src.pin_store, "META_PIN", "cpf_metadata")
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "cpf_themes")
    monkeypatch.delenv("CPF_LEGACY_PINS", raising=False)
```

Then append to the end of `tests/test_pin_store.py`:

```python
# ===================================================================
# Theme registry (load_registry)
# ===================================================================

class FakeBoard:
    """Dict-backed stand-in for a pins board that records every name it is asked for.

    Unlike a folder board it accepts owner-qualified names, as a Connect board does.
    """

    def __init__(self, pins_by_name):
        self.pins = pins_by_name
        self.reads = []

    def pin_read(self, name):
        self.reads.append(name)
        if name not in self.pins:
            raise pins.errors.PinsError(f"Cannot check version, since pin {name} does not exist")
        value = self.pins[name]
        return value.copy() if isinstance(value, pd.DataFrame) else copy.deepcopy(value)


# The shared Infrastructure fixture (three indicators, three sectors).
_INFRA_INDICATORS = [
    ("Energy", "access_to_electricity", "Access to electricity (% of population)",
     "Access", "Access to electricity"),
    ("Water", "safely_managed_drinking_water",
     "People using safely managed drinking water services (% of population)",
     "WASH", "Safe drinking water"),
    ("ICT and digital", "internet_users", "Individuals using the Internet (% of population)",
     "Access", "Internet users"),
]


def _planet_metadata():
    meta = {k: v for k, v in _make_metadata().items() if k != "pillar"}
    meta["theme"] = "planet"
    meta["indicator_metadata"]["cereal_yield"]["sector_mean"] = True
    return meta


def _infra_metadata():
    indicator_metadata = {
        short: {"direction": "higher_is_better", "sector": sector, "full_name": full,
                "sub_category": group, "label": label, "sector_mean": True}
        for sector, short, full, group, label in _INFRA_INDICATORS
    }
    return {
        "indicator_metadata": indicator_metadata,
        "selection": [short for _, short, *_ in _INFRA_INDICATORS],
        "records": [
            {"short_name": short, "full_name": m["full_name"], "sector": m["sector"],
             "direction": m["direction"], "sub_category": m["sub_category"], "label": m["label"]}
            for short, m in indicator_metadata.items()
        ],
        "generated_at": "2026-09-22T06:00:00+00:00",
        "theme": "infrastructure",
    }


def _infra_data():
    return pd.DataFrame([
        {"sector": sector, "indicator": full, "indicator_short": short,
         "country_code": "PER", "country": "Peru", "year": 2020, "value": 90.0,
         "region_code": "LCN", "income_group_code": "UMC"}
        for sector, short, full, _, _ in _INFRA_INDICATORS
    ])


def _entry(theme_id, theme_name, order, owner=""):
    return {"theme_id": theme_id, "theme_name": theme_name, "order": order,
            "observations_pin": f"{owner}cpf_observations_{theme_id}",
            "metadata_pin": f"{owner}cpf_metadata_{theme_id}",
            "generated_at": f"2026-09-2{order}T06:00:00+00:00"}


def _theme_board(owner=""):
    """Index, shared reference and two themes, as cpf-data360-sync publishes them.

    The index lists Infrastructure (order 2) before Planet (order 1).
    """
    return FakeBoard({
        f"{owner}cpf_themes": {
            "schema_version": 1, "generated_at": "2026-09-25T06:00:00+00:00",
            "reference_pin": f"{owner}cpf_country_reference",
            "themes": [_entry("infrastructure", "Infrastructure", 2, owner),
                       _entry("planet", "Planet", 1, owner)],
        },
        f"{owner}cpf_country_reference": _make_ref(),
        f"{owner}cpf_observations_planet": _make_data(),
        f"{owner}cpf_metadata_planet": _planet_metadata(),
        f"{owner}cpf_observations_infrastructure": _infra_data(),
        f"{owner}cpf_metadata_infrastructure": _infra_metadata(),
    })


def _legacy_board():
    return FakeBoard({"cpf_observations": _make_data(), "cpf_country_reference": _make_ref(),
                      "cpf_metadata": _make_metadata()})


def test_registry_orders_themes_and_keeps_the_index_fields():
    registry = load_registry(_theme_board())

    assert list(registry.themes) == ["planet", "infrastructure"]
    infra = registry.themes["infrastructure"]
    assert (infra.theme_id, infra.theme_name, infra.order, infra.generated_at) == (
        "infrastructure", "Infrastructure", 2, "2026-09-22T06:00:00+00:00")
    assert infra.selection == ["access_to_electricity", "safely_managed_drinking_water", "internet_users"]
    assert infra.records == _infra_metadata()["records"]
    assert list(registry.ref["country_code"]) == ["PER"]


def test_registry_uses_the_index_pin_names_verbatim(monkeypatch):
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "sync-owner/cpf_themes")
    board = _theme_board(owner="sync-owner/")

    load_registry(board)

    assert board.reads == [
        "sync-owner/cpf_themes", "sync-owner/cpf_country_reference",
        "sync-owner/cpf_metadata_planet", "sync-owner/cpf_observations_planet",
        "sync-owner/cpf_metadata_infrastructure", "sync-owner/cpf_observations_infrastructure",
    ]


def test_registry_reads_the_dev_pin_names_verbatim(monkeypatch):
    """The DEV sync writes dev_-prefixed pins; only CPF_PIN_THEMES differs on the API."""
    monkeypatch.setattr(src.pin_store, "THEMES_PIN", "sync-owner/dev_cpf_themes")
    board = _theme_board(owner="sync-owner/dev_")

    registry = load_registry(board)

    assert list(registry.themes) == ["planet", "infrastructure"]
    assert board.reads == [
        "sync-owner/dev_cpf_themes", "sync-owner/dev_cpf_country_reference",
        "sync-owner/dev_cpf_metadata_planet", "sync-owner/dev_cpf_observations_planet",
        "sync-owner/dev_cpf_metadata_infrastructure", "sync-owner/dev_cpf_observations_infrastructure",
    ]


def test_registry_reads_a_folder_board(tmp_path):
    board = pins.board_folder(str(tmp_path))
    for name, value in _theme_board().pins.items():
        board.pin_write(value, name, type="parquet" if isinstance(value, pd.DataFrame) else "json")

    registry = load_registry(board)

    assert list(registry.themes) == ["planet", "infrastructure"]
    assert registry.themes["planet"].records == _planet_metadata()["records"]


def test_theme_whose_pins_cannot_be_read_is_skipped(caplog):
    board = _theme_board()
    del board.pins["cpf_metadata_infrastructure"]

    with caplog.at_level(logging.ERROR, logger="src.pin_store"):
        registry = load_registry(board)

    assert list(registry.themes) == ["planet"]
    assert [r.levelname for r in caplog.records] == ["ERROR"]
    assert "infrastructure" in caplog.text


def test_no_readable_theme_fails_startup():
    board = _theme_board()
    del board.pins["cpf_metadata_planet"], board.pins["cpf_metadata_infrastructure"]

    with pytest.raises(RuntimeError, match="No theme"):
        load_registry(board)


@pytest.mark.parametrize("missing", ["cpf_themes", "cpf_country_reference"])
def test_missing_index_or_reference_fails_startup(missing):
    board = _theme_board()
    del board.pins[missing]

    with pytest.raises(pins.errors.PinsError):
        load_registry(board)


def test_observations_are_reclassified_from_the_shared_reference():
    board = _theme_board()
    stale = _make_data().assign(region_code="SSF", income_group_code="LIC")
    board.pins["cpf_observations_planet"] = pd.concat(
        [stale, stale.assign(country_code="ZZZ", country="Nowhere")], ignore_index=True)

    data = load_registry(board).themes["planet"].data

    assert {"region_code", "income_group_code"} <= set(data.columns)
    assert not {"region_code_x", "region_code_y"} & set(data.columns)
    per = data[data["country_code"] == "PER"].iloc[0]
    assert (per["region_code"], per["income_group_code"]) == ("LCN", "UMC")
    assert data.loc[data["country_code"] == "ZZZ", "region_code"].isna().all()


def test_legacy_pins_are_ignored_without_the_flag():
    board = _legacy_board()

    with pytest.raises(pins.errors.PinsError):
        load_registry(board)
    assert board.reads == ["cpf_themes"]


def test_legacy_mode_serves_the_legacy_pins_as_planet(monkeypatch):
    monkeypatch.setenv("CPF_LEGACY_PINS", "1")
    board = _legacy_board()

    registry = load_registry(board)

    assert "cpf_themes" not in board.reads
    assert list(registry.themes) == ["planet"]
    planet = registry.themes["planet"]
    assert (planet.theme_name, planet.order, planet.generated_at) == (
        "Planet", 1, "2026-07-15T00:00:00+00:00")
    assert planet.selection == ["cereal_yield"]
    assert planet.data.loc[0, "region_code"] == "LCN"
```

`_theme_board()` lists Infrastructure (order 2) before Planet (order 1), so the order test fails if the loader keeps index order instead of sorting by `order`. The Infrastructure indicators are the shared fixture's, in list order, which is not alphabetical. `owner` is a plain string prefix, so `owner="sync-owner/dev_"` builds the names the DEV sync writes (`sync-owner/dev_cpf_observations_planet`, …); the DEV test checks that they are read as listed, with nothing added or stripped.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_pin_store.py`
Expected: FAIL — collection error, `ImportError: cannot import name 'load_registry' from 'src.pin_store'` (`1 error`).

- [ ] **Step 3: Implement the registry**

1. In `src/pin_store.py`, replace

```python
"""
pin_store.py
============
Layer 1 – storage seam backed by the ``pins`` library.

The cpf-data360-sync refresh job publishes three pins; the API reads them at startup:

  * ``cpf_observations``       – tidy indicator observations (parquet)
  * ``cpf_country_reference``  – country reference table (parquet)
  * ``cpf_metadata``           – indicator_metadata + selection + records +
                                 fetch_report + provenance (json)
```

with

```python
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
```

2. In `src/pin_store.py`, replace

```python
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
```

with

```python
``main`` uses ``get_board`` + ``load_registry`` (the sync job does the writing);
``write_snapshot`` is retained here for the pin round-trip test. Moving to Connect
is pure configuration.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

import pandas as pd

from src import data_inputs

logger = logging.getLogger(__name__)

# Legacy single-theme pins, read only when CPF_LEGACY_PINS=1.
OBS_PIN = os.getenv("CPF_PIN_OBSERVATIONS", "tfujs/cpf_observations")
REF_PIN = os.getenv("CPF_PIN_REFERENCE", "tfujs/cpf_country_reference")
META_PIN = os.getenv("CPF_PIN_METADATA", "tfujs/cpf_metadata")

# The themes index. Every other pin name comes from inside it, used verbatim.
THEMES_PIN = os.getenv("CPF_PIN_THEMES", "tfujs/cpf_themes")
```

3. In `src/pin_store.py`, replace

```python
        generated_at=meta.get("generated_at"),
        extra=extra,
    )
```

with

```python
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
    )


def _load_legacy(board) -> Registry:
    """Serve the single-theme pins as theme ``planet``."""
    snap = read_snapshot(board)
    planet = ThemeSnapshot(
        theme_id="planet",
        theme_name="Planet",
        order=1,
        generated_at=snap.generated_at,
        data=_reclassify(snap.data, snap.ref),
        indicator_metadata=snap.indicator_metadata,
        selection=snap.selection,
        records=snap.records,
    )
    return Registry(ref=snap.ref, themes={"planet": planet})


def load_registry(board) -> Registry:
    """
    Load every theme listed in the index pin ``THEMES_PIN``, plus the shared reference.

    A theme whose pins cannot be read is logged at ERROR and left out. Startup
    fails if the index or the reference cannot be read, or if no theme loads.
    ``CPF_LEGACY_PINS=1`` reads the legacy single-theme pins instead.
    """
    if os.getenv("CPF_LEGACY_PINS") == "1":
        logger.warning("CPF_LEGACY_PINS=1: serving the legacy pins as theme 'planet'")
        return _load_legacy(board)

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
```

`read_theme()` reads the metadata pin first, so a theme whose metadata is unreadable fails before its larger observations pin is downloaded. `logger.exception` logs at ERROR with the traceback. On Connect, with no logging configured, Python's last-resort handler prints it to stderr, which is the content log.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_pin_store.py`
Expected: `13 passed`.

Run: `python -m pytest`
Expected: `182 passed, 1 warning`. (`main.py` still uses `read_snapshot()` until Task 3.)

- [ ] **Step 5: Commit**

```bash
git add src/pin_store.py tests/test_pin_store.py
git commit -m "feat: load a registry of themes from the themes index pin"
```

---

### Task 2: Sector-mean exclusions per theme

**Files:**
- Modify: `src/data_inputs.py` (module docstring; logger; new `sector_mean_exclusions()`; `load_aggregation_exclusions()` warns)
- Modify: `src/pin_store.py` (`read_theme()`, legacy loader, `load_registry()` signature)
- Test: `tests/test_data_inputs.py`, `tests/test_pin_store.py`

**Interfaces:**
- Produces:
  - `data_inputs.sector_mean_exclusions(indicator_metadata) -> set[str]`
  - `data_inputs.load_aggregation_exclusions(filepath, valid_short_names=None)` — same signature; names outside `valid_short_names` are logged at WARNING and dropped instead of raising `ValueError`
  - `load_registry(board, legacy_exclusions_path: Path | None = None) -> Registry` — `ThemeSnapshot.exclusions` is filled in both modes
- Why the warning: in legacy mode `valid_short_names` is the pin's `selection`, which the sync job limits to indicators that returned data. If `total_ghg_emissions` ever returns none, today's `ValueError` would stop the API from starting.

- [ ] **Step 1: Write the failing tests**

1. In `tests/test_data_inputs.py`, replace

```python
from pathlib import Path

import pandas as pd
```

with

```python
import logging
from pathlib import Path

import pandas as pd
```

2. In `tests/test_data_inputs.py`, replace

```python
    load_country_reference,
    payloads_from_dir,
)
```

with

```python
    load_country_reference,
    payloads_from_dir,
    sector_mean_exclusions,
)
```

3. In `tests/test_data_inputs.py`, replace

```python
    def test_validates_against_valid_short_names(self, tmp_path):
        p = tmp_path / "bad.yaml"
        p.write_text("Fake:\n  - nonexistent_indicator\n")
        with pytest.raises(ValueError, match="Unknown indicator"):
            load_aggregation_exclusions(p, valid_short_names={"total_ghg_emissions"})
```

with

```python
    def test_unknown_names_are_dropped_with_a_warning(self, tmp_path, caplog):
        p = tmp_path / "bad.yaml"
        p.write_text("Climate change:\n  - total_ghg_emissions\nFake:\n  - nonexistent_indicator\n")
        with caplog.at_level(logging.WARNING, logger="src.data_inputs"):
            result = load_aggregation_exclusions(p, valid_short_names={"total_ghg_emissions"})
        assert result == {"total_ghg_emissions"}
        assert "nonexistent_indicator" in caplog.text
```

Append to the end of `tests/test_data_inputs.py`:

```python
# ===================================================================
# sector_mean_exclusions
# ===================================================================

def test_sector_mean_exclusions_keeps_only_explicit_false():
    metadata = {
        "total_ghg_emissions": {"sector": "Climate change", "sector_mean": False},
        "cereal_yield": {"sector": "Agriculture", "sector_mean": True},
        "forest_area": {"sector": "Environment"},
    }
    assert sector_mean_exclusions(metadata) == {"total_ghg_emissions"}
```

Append to the end of `tests/test_pin_store.py`:

```python
def test_theme_exclusions_come_from_sector_mean():
    board = _theme_board()
    board.pins["cpf_metadata_infrastructure"]["indicator_metadata"]["internet_users"]["sector_mean"] = False

    registry = load_registry(board)

    assert registry.themes["infrastructure"].exclusions == {"internet_users"}
    assert registry.themes["planet"].exclusions == set()


def test_legacy_exclusions_come_from_the_yaml_file(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("CPF_LEGACY_PINS", "1")
    path = tmp_path / "aggregation_exclusions.yaml"
    path.write_text("Agriculture:\n  - cereal_yield\nClimate change:\n  - total_ghg_emissions\n")

    with caplog.at_level(logging.WARNING, logger="src.data_inputs"):
        registry = load_registry(_legacy_board(), legacy_exclusions_path=path)

    assert registry.themes["planet"].exclusions == {"cereal_yield"}
    assert "total_ghg_emissions" in caplog.text
```

The legacy test's YAML lists `total_ghg_emissions`, which is not in the legacy pin's selection: it must be dropped with a WARNING, not abort.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_data_inputs.py`
Expected: FAIL — collection error, `ImportError: cannot import name 'sector_mean_exclusions' from 'src.data_inputs'`.

Run: `python -m pytest tests/test_pin_store.py`
Expected: FAIL — `2 failed, 13 passed`: `test_theme_exclusions_come_from_sector_mean` (`AssertionError: assert set() == {'internet_users'}`) and `test_legacy_exclusions_come_from_the_yaml_file` (`TypeError: load_registry() got an unexpected keyword argument 'legacy_exclusions_path'`).

- [ ] **Step 3: Add the exclusion helper and the warning**

1. In `src/data_inputs.py`, replace

```python
  * ``load_aggregation_exclusions`` — sector-aggregate exclusion list.
```

with

```python
  * ``sector_mean_exclusions`` — a theme's sector-aggregate exclusions, from its
    indicator metadata (``sector_mean: false``),
  * ``load_aggregation_exclusions`` — the legacy exclusion file, read only in
    legacy mode (``CPF_LEGACY_PINS=1``).
```

2. In `src/data_inputs.py`, replace

```python
import json
from pathlib import Path
```

with

```python
import json
import logging
from pathlib import Path
```

3. In `src/data_inputs.py`, replace

```python
REFERENCE_DIR = Path(__file__).parent.parent / "inputs" / "reference"
```

with

```python
logger = logging.getLogger(__name__)

REFERENCE_DIR = Path(__file__).parent.parent / "inputs" / "reference"
```

4. In `src/data_inputs.py`, replace

```python
# ---------------------------------------------------------------------------
# Aggregation-exclusion loader
# ---------------------------------------------------------------------------

def load_aggregation_exclusions(
```

with

```python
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
```

5. In `src/data_inputs.py`, replace

```python
    The YAML structure is ``{sector: [short_name, ...]}``. Returns a flat set of
    short_names. If ``valid_short_names`` is given, every listed name must be a
    member or a ``ValueError`` is raised. Empty/None file → empty set.
    """
```

with

```python
    The YAML structure is ``{sector: [short_name, ...]}``. Returns a flat set of
    short_names. If ``valid_short_names`` is given, names outside it are logged
    at WARNING and dropped. Empty/None file → empty set.
    """
```

6. In `src/data_inputs.py`, replace

```python
        unknown = flat - set(valid_short_names)
        if unknown:
            raise ValueError(
                f"Unknown indicator short_names in aggregation_exclusions: {unknown}"
            )

    return flat
```

with

```python
        unknown = flat - set(valid_short_names)
        if unknown:
            logger.warning(
                "Ignoring unknown indicator short_names in aggregation_exclusions: %s",
                sorted(unknown),
            )
            flat -= unknown

    return flat
```

- [ ] **Step 4: Fill the exclusions in the registry**

1. In `src/pin_store.py`, replace

```python
from dataclasses import dataclass, field

import pandas as pd
```

with

```python
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
```

2. In `src/pin_store.py`, replace

```python
        selection=meta["selection"],
        records=meta["records"],
    )


def _load_legacy(board) -> Registry:
    """Serve the single-theme pins as theme ``planet``."""
    snap = read_snapshot(board)
```

with

```python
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
```

3. In `src/pin_store.py`, replace

```python
        selection=snap.selection,
        records=snap.records,
    )
    return Registry(
```

with

```python
        selection=snap.selection,
        records=snap.records,
        exclusions=exclusions,
    )
    return Registry(
```

4. In `src/pin_store.py`, replace

```python
def load_registry(board) -> Registry:
    """
    Load every theme listed in the index pin ``THEMES_PIN``, plus the shared reference.

    A theme whose pins cannot be read is logged at ERROR and left out. Startup
    fails if the index or the reference cannot be read, or if no theme loads.
    ``CPF_LEGACY_PINS=1`` reads the legacy single-theme pins instead.
    """
    if os.getenv("CPF_LEGACY_PINS") == "1":
        logger.warning("CPF_LEGACY_PINS=1: serving the legacy pins as theme 'planet'")
        return _load_legacy(board)
```

with

```python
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
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/test_data_inputs.py tests/test_pin_store.py`
Expected: `43 passed`.

Run: `python -m pytest`
Expected: `185 passed, 1 warning`.

- [ ] **Step 6: Commit**

```bash
git add src/data_inputs.py src/pin_store.py tests/test_data_inputs.py tests/test_pin_store.py
git commit -m "feat: take sector-mean exclusions from each theme's metadata"
```

---

### Task 3: Theme-aware endpoints in `main.py`

**Files:**
- Modify: `main.py` (docstring; imports; startup block; new `_get_theme()`; new `/themes`; `/get_data`; `/indicators`)
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: `load_registry(board, legacy_exclusions_path=...)`, `Registry`, `ThemeSnapshot` (Tasks 1–2); `preprocess_data()` unchanged.
- Produces (the api → report seam):
  - `GET /themes` → `[{"theme_id", "theme_name", "order", "generated_at"}]` in `order`
  - `GET /get_data?country=<ISO3>&theme=<id>` (`theme` defaults to `"planet"`) → `{"theme": "<id>", "values": […], "percentile_rank": […], "percentile_rank_sector_mean": […], "distance": […]}`
  - `GET /indicators?theme=<id>` (default `"planet"`) → the theme's `records` in stored order, each with `"theme": "<id>"`
  - unknown theme on either → 422 `{"detail": "Unknown theme '<x>'. Valid themes: planet, infrastructure"}` (ids in `order`, joined by `", "`)
  - module globals `_ref`, `_themes`, `_theme_records`, `DEFAULT_THEME`, `_get_theme(theme)`
- Removed from `main.py`: `_snapshot`, `_data`, `_indicators`, `_indicator_metadata`, `_indicator_records`, `_aggregation_exclusions`, and the `load_aggregation_exclusions` / `read_snapshot` imports. `AGGREGATION_EXCLUSIONS_PATH` stays for legacy mode.

- [ ] **Step 1: Write the failing tests**

The fixture now patches `load_registry` instead of `read_snapshot` and `load_aggregation_exclusions`, and serves two themes: Planet (the existing `analysis_data` / `analysis_ref` fixtures and metadata) and Infrastructure (the shared three-indicator fixture, with data for PER, KEN and COL but not TZA).

In `tests/test_main.py`, replace everything above `@pytest.fixture\ndef client(main_module):` — currently:

```python
"""
Unit tests for main.py — FastAPI endpoints and _serialize helper.

Startup pin reads are patched, so no pins board, Data360, or Excel is needed.
The region/income abbreviation maps come from the autouse configure() fixture
(real reference) — configure() is patched to a no-op during main import so those
7-region / 5-income maps survive.
"""

import importlib
import sys

import numpy as np
import pandas as pd
import pytest

import src.data_inputs
import src.pin_store
import src.utils
from src.pin_store import Snapshot


@pytest.fixture(scope="module")
def main_module(analysis_data, analysis_ref):
    indicator_metadata = {
        "cereal_yield": {
            "direction": "higher_is_better", "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production", "label": "Cereal yield",
        },
        "water_stress_withdrawal_ratio": {
            "direction": "lower_is_better", "sector": "Water",
            "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
            "sub_category": "Water resources", "label": "Level of water stress",
        },
    }
    selection = ["cereal_yield", "water_stress_withdrawal_ratio"]
    records = [
        {"short_name": k, "full_name": v["full_name"], "sector": v["sector"],
         "direction": v["direction"], "sub_category": v["sub_category"], "label": v["label"]}
        for k, v in indicator_metadata.items()
    ]
    snap = Snapshot(
        data=analysis_data, ref=analysis_ref,
        indicator_metadata=indicator_metadata, selection=selection, records=records,
        generated_at="2026-07-15T00:00:00+00:00", extra={},
    )

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(src.pin_store, "get_board", lambda: None)
        mp.setattr(src.pin_store, "read_snapshot", lambda board: snap)
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.data_inputs, "load_aggregation_exclusions", lambda *a, **k: set())
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        yield mod

    sys.modules.pop("main", None)
```

with:

```python
"""
Unit tests for main.py — FastAPI endpoints and _serialize helper.

The startup registry load is patched, so no pins board, Data360, or Excel is needed.
The region/income abbreviation maps come from the autouse configure() fixture
(real reference) — configure() is patched to a no-op during main import so those
7-region / 5-income maps survive.
"""

import importlib
import sys

import numpy as np
import pandas as pd
import pytest

import src.data_inputs
import src.pin_store
import src.utils
from src.analysis import preprocess_data
from src.pin_store import Registry, ThemeSnapshot

PLANET_METADATA = {
    "cereal_yield": {
        "direction": "higher_is_better", "sector": "Agriculture",
        "full_name": "Cereal yield (kg per hectare)",
        "sub_category": "Production", "label": "Cereal yield",
    },
    "water_stress_withdrawal_ratio": {
        "direction": "lower_is_better", "sector": "Water",
        "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
        "sub_category": "Water resources", "label": "Level of water stress",
    },
}

# The shared Infrastructure fixture (three indicators, three sectors), in list order.
INFRA_INDICATORS = [
    ("Energy", "access_to_electricity", "Access to electricity (% of population)",
     "Access", "Access to electricity"),
    ("Water", "safely_managed_drinking_water",
     "People using safely managed drinking water services (% of population)",
     "WASH", "Safe drinking water"),
    ("ICT and digital", "internet_users", "Individuals using the Internet (% of population)",
     "Access", "Internet users"),
]
# TZA is in the reference but has no Infrastructure data.
INFRA_VALUES = {"PER": 90.0, "KEN": 40.0, "COL": 95.0}


def _records(indicator_metadata):
    return [
        {"short_name": k, "full_name": v["full_name"], "sector": v["sector"],
         "direction": v["direction"], "sub_category": v["sub_category"], "label": v["label"]}
        for k, v in indicator_metadata.items()
    ]


def _planet(data):
    return ThemeSnapshot(
        theme_id="planet", theme_name="Planet", order=1,
        generated_at="2026-07-15T00:00:00+00:00", data=data,
        indicator_metadata=PLANET_METADATA, selection=list(PLANET_METADATA),
        records=_records(PLANET_METADATA),
    )


def _infrastructure(ref):
    indicator_metadata = {
        short: {"direction": "higher_is_better", "sector": sector, "full_name": full,
                "sub_category": group, "label": label, "sector_mean": True}
        for sector, short, full, group, label in INFRA_INDICATORS
    }
    data = pd.DataFrame([
        {"sector": sector, "indicator": full, "indicator_short": short,
         "country_code": row.country_code, "country": row.country_name, "year": 2020,
         "value": INFRA_VALUES[row.country_code],
         "region_code": row.region_code, "income_group_code": row.income_group_code}
        for sector, short, full, _, _ in INFRA_INDICATORS
        for row in ref.itertuples() if row.country_code in INFRA_VALUES
    ])
    return ThemeSnapshot(
        theme_id="infrastructure", theme_name="Infrastructure", order=2,
        generated_at="2026-09-25T06:00:00+00:00", data=data,
        indicator_metadata=indicator_metadata, selection=list(indicator_metadata),
        records=_records(indicator_metadata),
    )


@pytest.fixture(scope="module")
def main_module(analysis_data, analysis_ref):
    registry = Registry(ref=analysis_ref, themes={
        "planet": _planet(analysis_data),
        "infrastructure": _infrastructure(analysis_ref),
    })

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(src.pin_store, "get_board", lambda: None)
        mp.setattr(src.pin_store, "load_registry", lambda board, **kwargs: registry)
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        if "main" in sys.modules:
            del sys.modules["main"]
        mod = importlib.import_module("main")
        yield mod

    sys.modules.pop("main", None)
```

1. In `tests/test_main.py`, replace

```python
class TestIndicatorsEndpoint:

    def test_returns_200(self, client):
        assert client.get("/indicators").status_code == 200

    def test_returns_records_with_expected_keys(self, client):
        data = client.get("/indicators").json()
        assert isinstance(data, list) and data
        assert {"short_name", "full_name", "sub_category"} <= set(data[0])

    def test_only_selected_indicators(self, client):
        names = {r["short_name"] for r in client.get("/indicators").json()}
        assert names == {"cereal_yield", "water_stress_withdrawal_ratio"}
```

with

```python
class TestThemesEndpoint:

    def test_lists_the_themes_in_order(self, client):
        assert client.get("/themes").json() == [
            {"theme_id": "planet", "theme_name": "Planet", "order": 1,
             "generated_at": "2026-07-15T00:00:00+00:00"},
            {"theme_id": "infrastructure", "theme_name": "Infrastructure", "order": 2,
             "generated_at": "2026-09-25T06:00:00+00:00"},
        ]


class TestIndicatorsEndpoint:

    def test_returns_200(self, client):
        assert client.get("/indicators").status_code == 200

    def test_returns_records_with_expected_keys(self, client):
        data = client.get("/indicators").json()
        assert isinstance(data, list) and data
        assert {"short_name", "full_name", "sub_category", "theme"} <= set(data[0])

    def test_defaults_to_planet(self, client):
        data = client.get("/indicators").json()
        assert [r["short_name"] for r in data] == ["cereal_yield", "water_stress_withdrawal_ratio"]
        assert {r["theme"] for r in data} == {"planet"}

    def test_keeps_list_order_for_a_theme(self, client):
        data = client.get("/indicators", params={"theme": "infrastructure"}).json()
        assert [r["short_name"] for r in data] == [
            "access_to_electricity", "safely_managed_drinking_water", "internet_users",
        ]
        assert {r["theme"] for r in data} == {"infrastructure"}

    def test_stored_records_are_not_modified(self, client, main_module):
        client.get("/indicators")
        assert "theme" not in main_module._themes["planet"].records[0]

    def test_unknown_theme_returns_422(self, client):
        resp = client.get("/indicators", params={"theme": "people"})
        assert resp.status_code == 422
        assert resp.json() == {"detail": "Unknown theme 'people'. Valid themes: planet, infrastructure"}
```

2. In `tests/test_main.py`, replace

```python
    def test_response_has_four_keys(self, client):
        resp = client.get("/get_data", params={"country": "PER"})
        assert set(resp.json()) == {"values", "percentile_rank", "percentile_rank_sector_mean", "distance"}
```

with

```python
    def test_response_has_four_tables_and_the_theme_echo(self, client):
        resp = client.get("/get_data", params={"country": "PER"})
        assert set(resp.json()) == {
            "theme", "values", "percentile_rank", "percentile_rank_sector_mean", "distance",
        }

    def test_without_theme_returns_todays_planet_response_plus_echo(
        self, client, main_module, analysis_data, analysis_ref,
    ):
        body = client.get("/get_data", params={"country": "PER"}).json()
        expected = main_module._serialize(preprocess_data(
            analysis_data, analysis_ref, country_code="PER",
            indicators=list(PLANET_METADATA), indicator_metadata=PLANET_METADATA,
            aggregation_exclusions=set(),
        ))
        assert body.pop("theme") == "planet"
        assert body == expected

    def test_theme_selects_its_own_data(self, client):
        body = client.get("/get_data", params={"country": "PER", "theme": "infrastructure"}).json()
        assert body["theme"] == "infrastructure"
        assert {r["indicator_short"] for r in body["values"]} == {
            "access_to_electricity", "safely_managed_drinking_water", "internet_users",
        }
        assert {r["sector"] for r in body["percentile_rank_sector_mean"]} == {
            "Energy", "Water", "ICT and digital",
        }

    def test_unknown_theme_returns_422(self, client):
        resp = client.get("/get_data", params={"country": "PER", "theme": "people"})
        assert resp.status_code == 422
        assert resp.json() == {"detail": "Unknown theme 'people'. Valid themes: planet, infrastructure"}

    def test_country_without_data_in_the_theme_returns_404(self, client):
        assert client.get("/get_data", params={"country": "TZA"}).status_code == 200
        resp = client.get("/get_data", params={"country": "TZA", "theme": "infrastructure"})
        assert resp.status_code == 404
```

`test_response_has_four_keys` becomes `test_response_has_four_tables_and_the_theme_echo`, and the set comparison in `test_only_selected_indicators` becomes list comparisons (`test_defaults_to_planet`, `test_keeps_list_order_for_a_theme`).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_main.py`
Expected: FAIL — `29 errors`, each `AttributeError: 'NoneType' object has no attribute 'pin_read'` (today's `main.py` still calls `read_snapshot(get_board())`, which the fixture no longer patches).

- [ ] **Step 3: Serve themes**

1. In `main.py`, replace

```python
Endpoints
---------
GET /get_data?country=<ISO3>
GET /indicators
GET /regions
```

with

```python
Endpoints
---------
GET /themes
GET /get_data?country=<ISO3>[&theme=<id>]
GET /indicators[?theme=<id>]
GET /regions
```

2. In `main.py`, replace

```python
from src import data_inputs
from src.data_inputs import load_aggregation_exclusions
from src.pin_store import get_board, read_snapshot
from src.analysis import preprocess_data
```

with

```python
from src import data_inputs
from src.pin_store import ThemeSnapshot, get_board, load_registry
from src.analysis import preprocess_data
```

3. In `main.py`, replace

```python
AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"

# Loaded once at startup from the pins published by the cpf-data360-sync job.
_snapshot = read_snapshot(get_board())
_data: pd.DataFrame = _snapshot.data
_ref: pd.DataFrame = _snapshot.ref
_indicators = _snapshot.selection
_indicator_metadata = _snapshot.indicator_metadata
_indicator_records = _snapshot.records

# Populate region/income abbreviation maps from the reference table.
data_inputs.configure(ref=_ref)
_aggregation_exclusions = load_aggregation_exclusions(
    AGGREGATION_EXCLUSIONS_PATH, valid_short_names=set(_indicators)
)
_region_records = [
```

with

```python
# Read only in legacy mode (CPF_LEGACY_PINS=1); themes carry their own exclusions.
AGGREGATION_EXCLUSIONS_PATH = Path(__file__).parent / "aggregation_exclusions.yaml"
DEFAULT_THEME = "planet"

# Loaded once at startup from the pins published by the cpf-data360-sync job.
_registry = load_registry(get_board(), legacy_exclusions_path=AGGREGATION_EXCLUSIONS_PATH)
_ref: pd.DataFrame = _registry.ref
_themes: dict[str, ThemeSnapshot] = _registry.themes

# Populate region/income abbreviation maps from the shared reference table.
data_inputs.configure(ref=_ref)
_theme_records = [
    {"theme_id": t.theme_id, "theme_name": t.theme_name,
     "order": t.order, "generated_at": t.generated_at}
    for t in _themes.values()
]
_region_records = [
```

4. In `main.py`, replace

```python
    if isinstance(obj, float) and np.isnan(obj):
        return None
    return obj
```

with

```python
    if isinstance(obj, float) and np.isnan(obj):
        return None
    return obj


def _get_theme(theme: str) -> ThemeSnapshot:
    """Return the theme's snapshot, or raise a 422 that lists the valid theme ids."""
    if theme not in _themes:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown theme '{theme}'. Valid themes: {', '.join(_themes)}",
        )
    return _themes[theme]
```

5. In `main.py`, replace

```python
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
):
    """
    Run the full analysis for one country.

    Returns a JSON object with four keys:
    - **values** – country value + group means at country best year
```

with

```python
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/themes", response_class=JSONResponse)
def get_themes():
    """
    Return the themes served, in tab order, as records with ``theme_id``,
    ``theme_name``, ``order`` and ``generated_at``.
    """
    return JSONResponse(content=_theme_records)


@app.get("/get_data", response_class=JSONResponse)
def get_data(
    country: str = Query(..., description="ISO-3 country code, e.g. 'PER'"),
    theme: str = Query(DEFAULT_THEME, description="Theme id, as listed by GET /themes"),
):
    """
    Run the full analysis for one country in one theme.

    Returns a JSON object with the theme served and four tables:
    - **theme** – the theme id, echoed
    - **values** – country value + group means at country best year
```

6. In `main.py`, replace

```python
    available = _data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data(
            _data, _ref, country_code=country, indicators=_indicators,
            indicator_metadata=_indicator_metadata, aggregation_exclusions=_aggregation_exclusions,
        )
```

with

```python
    snap = _get_theme(theme)
    available = snap.data["country_code"].dropna().unique().tolist()
    if country not in available:
        raise HTTPException(status_code=404, detail=f"Country '{country}' not found in dataset.")
    try:
        result = preprocess_data(
            snap.data, _ref, country_code=country, indicators=snap.selection,
            indicator_metadata=snap.indicator_metadata, aggregation_exclusions=snap.exclusions,
        )
```

7. In `main.py`, replace

```python
    return JSONResponse(content=_serialize(result))


@app.get("/indicators", response_class=JSONResponse)
def get_indicators():
    """
    Return the selected indicators as a list of records with ``short_name``,
    ``full_name``, ``sector``, ``direction``, ``sub_category`` and ``label``
    columns (ingestible as a DataFrame). Only indicators served by the current
    snapshot are included.
    """
    return JSONResponse(content=_indicator_records)
```

with

```python
    return JSONResponse(content={"theme": snap.theme_id, **_serialize(result)})


@app.get("/indicators", response_class=JSONResponse)
def get_indicators(
    theme: str = Query(DEFAULT_THEME, description="Theme id, as listed by GET /themes"),
):
    """
    Return one theme's indicators, in list order, as records with ``short_name``,
    ``full_name``, ``sector``, ``direction``, ``sub_category``, ``label`` and
    ``theme`` columns (ingestible as a DataFrame). Only indicators served by the
    theme's snapshot are included.
    """
    snap = _get_theme(theme)
    return JSONResponse(content=[{**record, "theme": snap.theme_id} for record in snap.records])
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_main.py`
Expected: `29 passed, 1 warning`.

Run: `python -m pytest`
Expected: `193 passed, 1 warning`.

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_main.py
git commit -m "feat: serve themes: GET /themes and a theme parameter on /get_data and /indicators"
```

---

### Task 4: End-to-end theme isolation

**Files:**
- Create: `tests/test_themes_e2e.py`

**Interfaces:**
- Consumes: everything from Tasks 1–3, through the real `get_board()` and `load_registry()` on a folder board (only `THEMES_PIN`, `configure()` and `MIN_COUNTRIES_FOR_LATEST` are patched).
- Produces: no production code. This is the spec's "two themes that share a sector name and a `short_name` stay isolated" check, run from pins to HTTP.

Two themes share the sector "Water" and the short_name `water_stress_withdrawal_ratio`, with different observations. Planet also marks `cereal_yield` `sector_mean: false`, which checks exclusions from the metadata pin through to `percentile_rank_sector_mean`.

- [ ] **Step 1: Write the test**

Create `tests/test_themes_e2e.py`:

```python
"""
End-to-end theme isolation: pins on a local folder board → load_registry() → endpoints.

Two themes share the sector name "Water" and the short_name
"water_stress_withdrawal_ratio", with different observations. Each request must
see only its own theme's data.
"""

import importlib
import sys

import pins
import pytest

import src.data_inputs
import src.pin_store
import src.utils

WATER_STRESS = "water_stress_withdrawal_ratio"
# Mirror's water-stress values. PER has the second-lowest stress of four in Planet
# (percentile rank 2/3) and the highest in Mirror (percentile rank 0).
MIRROR_VALUES = {"PER": 7.0, "KEN": 1.0, "COL": 2.0, "TZA": 3.0}


def _metadata(theme_id, indicator_metadata):
    return {
        "indicator_metadata": indicator_metadata,
        "selection": list(indicator_metadata),
        "records": [
            {"short_name": k, "full_name": v["full_name"], "sector": v["sector"],
             "direction": v["direction"], "sub_category": v["sub_category"], "label": v["label"]}
            for k, v in indicator_metadata.items()
        ],
        "generated_at": "2026-09-25T06:00:00+00:00",
        "theme": theme_id,
    }


def _entry(theme_id, theme_name, order):
    return {"theme_id": theme_id, "theme_name": theme_name, "order": order,
            "observations_pin": f"cpf_observations_{theme_id}",
            "metadata_pin": f"cpf_metadata_{theme_id}",
            "generated_at": "2026-09-25T06:00:00+00:00"}


@pytest.fixture(scope="module")
def client(tmp_path_factory, analysis_data, analysis_ref):
    water_stress = {
        "direction": "lower_is_better", "sector": "Water",
        "full_name": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
        "sub_category": "Water resources", "label": "Level of water stress", "sector_mean": True,
    }
    planet_metadata = {
        "cereal_yield": {
            "direction": "higher_is_better", "sector": "Agriculture",
            "full_name": "Cereal yield (kg per hectare)",
            "sub_category": "Production", "label": "Cereal yield", "sector_mean": False,
        },
        WATER_STRESS: water_stress,
    }
    mirror_data = analysis_data[analysis_data["indicator_short"] == WATER_STRESS].assign(
        value=lambda d: d["country_code"].map(MIRROR_VALUES))

    folder = tmp_path_factory.mktemp("pins")
    board = pins.board_folder(str(folder))
    board.pin_write(analysis_ref, "cpf_country_reference", type="parquet")
    board.pin_write(analysis_data, "cpf_observations_planet", type="parquet")
    board.pin_write(_metadata("planet", planet_metadata), "cpf_metadata_planet", type="json")
    board.pin_write(mirror_data, "cpf_observations_mirror", type="parquet")
    board.pin_write(_metadata("mirror", {WATER_STRESS: water_stress}), "cpf_metadata_mirror", type="json")
    board.pin_write({
        "schema_version": 1, "generated_at": "2026-09-25T06:00:00+00:00",
        "reference_pin": "cpf_country_reference",
        "themes": [_entry("planet", "Planet", 1), _entry("mirror", "Mirror", 2)],
    }, "cpf_themes", type="json")

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CPF_PINS_BOARD", "folder")
        mp.setenv("CPF_PINS_FOLDER", str(folder))
        mp.delenv("CPF_LEGACY_PINS", raising=False)
        mp.setattr(src.pin_store, "THEMES_PIN", "cpf_themes")
        # Keep the real 7-region / 5-income maps from the autouse fixture.
        mp.setattr(src.data_inputs, "configure", lambda ref: None)
        mp.setattr(src.utils, "MIN_COUNTRIES_FOR_LATEST", 2)

        sys.modules.pop("main", None)
        main = importlib.import_module("main")
        from fastapi.testclient import TestClient
        yield TestClient(main.app)

    sys.modules.pop("main", None)


def _water_stress_row(body, table):
    return next(r for r in body[table] if r["indicator_short"] == WATER_STRESS)


def test_themes_listed_from_the_index(client):
    assert [t["theme_id"] for t in client.get("/themes").json()] == ["planet", "mirror"]


def test_shared_short_name_uses_each_themes_own_observations(client):
    planet = client.get("/get_data", params={"country": "PER"}).json()
    mirror = client.get("/get_data", params={"country": "PER", "theme": "mirror"}).json()

    assert _water_stress_row(planet, "values")["country_value"] == 1.5
    assert _water_stress_row(mirror, "values")["country_value"] == 7.0
    assert _water_stress_row(planet, "percentile_rank")["country_pr"] == pytest.approx(2 / 3, abs=1e-6)
    assert _water_stress_row(mirror, "percentile_rank")["country_pr"] == 0.0


def test_shared_sector_name_holds_only_the_themes_indicators(client):
    mirror = client.get("/get_data", params={"country": "PER", "theme": "mirror"}).json()

    assert {r["indicator_short"] for r in mirror["values"]} == {WATER_STRESS}
    assert [r["sector"] for r in mirror["percentile_rank_sector_mean"]] == ["Water"]
    assert [(r["short_name"], r["theme"]) for r in client.get(
        "/indicators", params={"theme": "mirror"}).json()] == [(WATER_STRESS, "mirror")]


def test_sector_mean_false_leaves_the_indicator_out_of_its_sector_mean(client):
    planet = client.get("/get_data", params={"country": "PER"}).json()

    assert "cereal_yield" in {r["indicator_short"] for r in planet["percentile_rank"]}
    assert [r["sector"] for r in planet["percentile_rank_sector_mean"]] == ["Water"]
```

- [ ] **Step 2: Run it**

Run: `python -m pytest tests/test_themes_e2e.py`
Expected: `4 passed, 1 warning`. This task adds no production code, so the tests pass at once; a failure means Tasks 1–3 let themes mix. If you want to see it catch that, temporarily change both `snap.data` in `get_data()` to `_themes[DEFAULT_THEME].data`: `test_shared_short_name_uses_each_themes_own_observations` then fails.

Run: `python -m pytest`
Expected: `197 passed, 1 warning`.

- [ ] **Step 3: Commit**

```bash
git add tests/test_themes_e2e.py
git commit -m "test: check theme isolation end to end from a folder board"
```

---

### Task 5: Documentation

**Files:**
- Modify: `README.md`, `CLAUDE.md`

**Interfaces:**
- Produces: this repository's half of "Who documents what" (spec → Rollout): settings, the pin contract it reads, the endpoints, legacy mode and the deploy order for rollout steps 1–2, including the Connect access grants and `CPF_PIN_THEMES`; the two Connect contents (`dev-cpf-api` on `DEV`, `cpf-api` on `main`), their `dev_*` and PROD grants, and the branch workflow.
- Left to rollout step 6 (cross-repo): the chain diagram under "Where this fits" (it still says "3 pins"; it is mirrored in four repositories) and the cpf-report "System architecture" section.

- [ ] **Step 1: Update `README.md`**

Make these replacements, top to bottom. Each quoted text occurs exactly once in the file.

1. **Where this fits** — replace

```markdown
This API is the **third of four repositories** behind the CPF Planet diagnostics. Upstream,
the [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job publishes the three
pins this service reads at startup, built from the indicator list in
[`cpf-indicator-selection`](https://github.com/WB-DECIS/cpf-indicator-selection). Downstream,
```

with

```markdown
This API is the **third of four repositories** behind the CPF diagnostics. Upstream,
the [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job publishes the
per-theme pins this service reads at startup, built from the theme lists in
[`cpf-indicator-selection`](https://github.com/WB-DECIS/cpf-indicator-selection). Downstream,
```

2. **the startup note under the diagram** — replace

```markdown
> start** (`main.py:43`).
```

with

```markdown
> start** (`main.py:45`).
```

3. **For git-backed deployments** — replace

```markdown
## For git-backed deployments on PositConnect
Run the following command, commit and push the output after each update that needs to be published:
`rsconnect write-manifest fastapi --overwrite --python .venv/Scripts/python.exe --entrypoint main:app .`
```

with

```markdown
## For git-backed deployments on PositConnect
Two git-backed Connect contents run this API, one per branch:

| Content | Tracks | `CPF_PIN_THEMES` |
|---|---|---|
| `dev-cpf-api` (DEV) | `DEV` | `<sync-owner>/dev_cpf_themes` |
| `cpf-api` (PROD) | `main` | `<sync-owner>/cpf_themes` |

The code is the same on both; only `CPF_PIN_THEMES` differs, because every other pin name comes from the index (see [Data pins on Connect](#data-pins-on-connect)).

Branch workflow: feature branch from `DEV` → PR into `DEV` (tests green) → Connect redeploys `dev-cpf-api` → check the DEV chain → PR `DEV` → `main` → `cpf-api` redeploys. Hotfixes: branch from `main`, PR into `main`, then merge `main` back into `DEV`. Both branches are protected: PRs required, CODEOWNERS review.

`manifest.json` is regenerated on the feature branch and travels with the PRs. Run the following command and commit the output whenever an update changes what is deployed:
`rsconnect write-manifest fastapi --overwrite --python .venv/Scripts/python.exe --entrypoint main:app .`
```

4. **Setup step 3, first paragraph** — replace

```markdown
Indicator data comes from the **Data360 API** and the country reference from the **WB SDMX FMR API**. A standalone scheduled job — **cpf-data360-sync** (a sibling repo) — pulls both and publishes them as three **pins** this API reads at startup: `cpf_observations`, `cpf_country_reference`, `cpf_metadata`. (These names are defined in the code at `src/pin_store.py` — see [Where the pin names are defined](#where-the-pin-names-are-defined).)
```

with

```markdown
Indicator data comes from the **Data360 API** and the country reference from the **WB SDMX FMR API**. A standalone scheduled job — **cpf-data360-sync** (a sibling repo) — pulls both and publishes, for each theme listed in `cpf-indicator-selection`'s `themes.yaml`, two **pins**: `cpf_observations_<theme>` and `cpf_metadata_<theme>`. It also publishes the shared `cpf_country_reference` and, last, the themes index `cpf_themes`, which lists every other pin under the name it was written with. This API reads the index at startup and takes every other pin name from it — see [Where the pin names are defined](#where-the-pin-names-are-defined).
```

5. **Setup step 3, the sync command** — replace

```markdown
# in the cpf-data360-sync repo — writes the three pins to its ./data/pins/
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

with

```markdown
# in the cpf-data360-sync repo — writes the pins to its ./data/pins/
CPF_SELECTION_DIR=../cpf-indicator-selection CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

6. **Setup step 3, the `aggregation_exclusions.yaml` row** — replace

```markdown
| `aggregation_exclusions.yaml` | Indicators excluded from sector-level mean calculations |
```

with

```markdown
| `aggregation_exclusions.yaml` | Legacy mode only (`CPF_LEGACY_PINS=1`): indicators excluded from sector-level means. Themes carry this as `sector_mean: false` in their metadata pin. |
```

7. **Setup step 3, the environment-variable paragraph** — replace

```markdown
Key environment variables: `CPF_PINS_BOARD` (`folder` default / `connect`), `CPF_PINS_FOLDER` (local board dir, default `data/pins`), and the pin-name overrides `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` (set to the qualified `<owner>/<pin>` names when reading a Connect board). Indicator-selection and fetch settings (`CPF_INDICATOR_YAML`, `CPF_PILLAR`, `CPF_TIME_FROM`) now live with the sync job.
```

with

```markdown
Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `CPF_PINS_BOARD` | `folder` | `folder` → local board; `connect` → Posit Connect board |
| `CPF_PINS_FOLDER` | `data/pins` | Local board directory |
| `CPF_PIN_THEMES` | `tfujs/cpf_themes` | Name of the themes index pin. Every other pin name is read from the index. Use `cpf_themes` for a local folder board. |
| `CPF_LEGACY_PINS` | *unset* | `1` → ignore the index and serve the single-theme pins below as theme `planet` (rollout only) |
| `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` | `tfujs/cpf_observations` / `tfujs/cpf_country_reference` / `tfujs/cpf_metadata` | The single-theme pins, read only when `CPF_LEGACY_PINS=1` |

Indicator-selection and fetch settings (`CPF_SELECTION_DIR`, `CPF_THEMES`, `CPF_TIME_FROM`) live with the sync job.
```

8. **Setup step 4, the run command** — replace

```markdown
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --reload
```

with

```markdown
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins CPF_PIN_THEMES=cpf_themes uvicorn main:app --reload
```

9. **Data pins on Connect** — replace

```markdown
The deployed API reads its data from pins. Set `CPF_PINS_BOARD=connect` on the deployed content so it reads from a Connect pins board (the `pins` library reads `CONNECT_SERVER` / `CONNECT_API_KEY` from the environment). The pins are published by the scheduled **cpf-data360-sync** job. Because that job owns the pins under its own content identity, grant this API viewer access to the three pins and set `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` to the qualified `<sync-owner>/<pin>` names.
```

with

```markdown
The deployed API reads its data from pins. Set `CPF_PINS_BOARD=connect` on both deployed contents so they read from a Connect pins board (the `pins` library reads `CONNECT_SERVER` / `CONNECT_API_KEY` from the environment). The pins are published by the scheduled **cpf-data360-sync** job under its own account — the DEV sync content with the prefix `dev_`, the PROD one without — and Connect creates every new pin visible to its owner only. So:

- on `dev-cpf-api` (tracks `DEV`): set `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes`, and after the first DEV sync render grant it viewer access to `dev_cpf_themes`, `dev_cpf_country_reference`, and each theme's `dev_cpf_observations_<theme>` and `dev_cpf_metadata_<theme>`;
- on `cpf-api` (tracks `main`): set `CPF_PIN_THEMES=<sync-owner>/cpf_themes`, and grant it viewer access to `cpf_themes`, `cpf_country_reference`, and each theme's `cpf_observations_<theme>` and `cpf_metadata_<theme>`.

The grants are manual, as for PROD. Nothing else differs between the two contents: every other pin name comes from the index.

Startup fails if the API cannot read the index or the reference. A theme whose pins it cannot read — typically because access has not been granted yet — is logged at ERROR and left out of `/themes`; startup fails only when no theme loads. Connect starts API processes on demand, so a new index or a new grant takes effect at the next process start. Restart the content to force it.

**Legacy mode.** With `CPF_LEGACY_PINS=1` the API ignores the index and serves the single-theme pins named by `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` as theme `planet`, with the sector-mean exclusions from `aggregation_exclusions.yaml` (names not in the selection are logged at WARNING and ignored). It exists only so this API can ship before the multi-theme sync job. Without the flag a missing index fails startup; legacy mode is never inferred.

**Deploy order** ([design → Rollout](https://github.com/WB-DECIS/cpf-report/blob/claude/vigilant-mayer-k6q1po/specs/2026-09-25-multi-theme-design.md#rollout)):

Each step runs on `dev-cpf-api` first, is checked in the DEV app, then is promoted: PR `DEV` → `main` for code, the same variables and grants on `cpf-api` for configuration.

1. Set `CPF_LEGACY_PINS=1` on the content, keeping today's `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`, then merge the theme-aware API into its branch (`DEV` for `dev-cpf-api`, `main` for `cpf-api`). Set the variable before the merge: the redeploy it triggers fails to start without an index otherwise. Calls without `theme` behave as before.
2. After the multi-theme sync job has rendered on the same chain: grant the content viewer access to the new pins (`dev_cpf_themes`, `dev_cpf_country_reference`, `dev_cpf_observations_planet`, `dev_cpf_metadata_planet` on DEV; `cpf_themes`, `cpf_observations_planet`, `cpf_metadata_planet` on PROD); set `CPF_PIN_THEMES` (`<sync-owner>/dev_cpf_themes` on DEV, `<sync-owner>/cpf_themes` on PROD); remove `CPF_LEGACY_PINS`; restart.
3. For each theme added later: it is listed on `DEV` first. After the DEV sync render, grant `dev-cpf-api` viewer access to its two new `dev_*` pins, restart it (then the DEV app) and check; after promotion and the PROD render, do the same for `cpf-api` with the unprefixed pins.
```

10. **the overview paragraph** — replace

```markdown
This API implements a **country-level benchmarking framework** for a set of development indicators (configurable via the enriched `indicator-selection.yaml`). The current iteration covers the 26 "planet"-pillar indicators across four thematic sectors: Agriculture, Climate change, Environment, and Water. (Social Development is planned for a later iteration.)
```

with

```markdown
This API implements a **country-level benchmarking framework** for sets of development indicators grouped into **themes** (Planet today, Infrastructure next), each with its own list in `cpf-indicator-selection`. Planet covers 26 indicators across four sectors: Agriculture, Climate change, Environment, and Water. Every request is computed on one theme's data only.
```

11. **the endpoints table rows for `/get_data` and `/indicators`** — replace

```markdown
| `GET /get_data?country=<ISO3>` | Full analysis for one country. Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below). |
| `GET /indicators` | Returns the active indicators (`short_name`, `full_name`, `sector`, `direction`, `sub_category`, `label`), as selected by the enriched `indicator-selection.yaml`. |
```

with

```markdown
| `GET /themes` | Returns the themes served, in tab order (`theme_id`, `theme_name`, `order`, `generated_at`). A theme whose pins could not be read at startup is absent. |
| `GET /get_data?country=<ISO3>[&theme=<id>]` | Full analysis for one country in one theme (default `planet`). Computes all benchmark comparisons (income group **and** region) in a single call. Returns four result sets (see below) and a top-level `theme` echo. 404 if the country has no data in the theme. |
| `GET /indicators[?theme=<id>]` | Returns one theme's indicators (default `planet`) in list order (`short_name`, `full_name`, `sector`, `direction`, `sub_category`, `label`, `theme`). |
```

12. **the endpoints table, last row** — replace

```markdown
| `GET /countries[?country_code=<ISO3>]` | Returns the country reference table. Optionally filtered to a single ISO-3 country. |
```

with

```markdown
| `GET /countries[?country_code=<ISO3>]` | Returns the country reference table. Optionally filtered to a single ISO-3 country. |

An unknown `theme` on `/get_data` or `/indicators` returns **422** with `{"detail": "Unknown theme '<x>'. Valid themes: <ids, comma-separated, in order>"}`, for example `Valid themes: planet, infrastructure`.
```

13. **the `/get_data` output intro** — replace

```markdown
The endpoint takes only a country code and computes comparisons against **both** income group and region in one response. It returns a JSON object with four keys:
```

with

```markdown
The endpoint takes a country code and an optional theme, and computes comparisons against **both** income group and region in one response. It returns a JSON object with a `theme` key (the theme served) and four tables:
```

14. **Data acquisition, first paragraph** — replace

```markdown
Fetching Data360 observations and the FMR reference, and publishing the three pins, is done by
```

with

```markdown
Fetching Data360 observations and the FMR reference, and publishing the pins, is done by
```

15. **Data acquisition, the `pin_store` bullet** — replace

```markdown
- **`src/pin_store.py`** — the `pins`-backed read seam here: `read_snapshot(get_board())` loads the three pins (`board_folder` locally, `board_connect` on Posit Connect, chosen by `CPF_PINS_BOARD`).
```

with

```markdown
- **`src/pin_store.py`** — the `pins`-backed read seam here: `load_registry(get_board())` loads the themes index, the shared reference and each theme's pins (`board_folder` locally, `board_connect` on Posit Connect, chosen by `CPF_PINS_BOARD`). At load, each theme's `region_code` / `income_group_code` are replaced by the shared reference's, so every theme uses the same peer groups.
```

16. **Where the pin names are defined (the whole section body)** — replace

````markdown
The three pin names live in **exactly one place** — [`src/pin_store.py`](src/pin_store.py) (lines 32–34) — as module-level constants, each overridable by an environment variable:

```python
OBS_PIN  = os.getenv("CPF_PIN_OBSERVATIONS", "tfujs/cpf_observations")
REF_PIN  = os.getenv("CPF_PIN_REFERENCE",    "tfujs/cpf_country_reference")
META_PIN = os.getenv("CPF_PIN_METADATA",     "tfujs/cpf_metadata")
```

These constants are the **single source of truth** for the pin names: `read_snapshot()` / `write_snapshot()` reference them, and no other file hard-codes the strings. `main.py` reads the pins via `read_snapshot(get_board())` at startup and never touches the names directly. To read differently-named pins — e.g. the qualified `<owner>/<pin>` names a Connect board uses — set the `CPF_PIN_*` env vars; no code change is needed.

The defaults are **owner-qualified** (`tfujs/…`), because that is how a Posit Connect board addresses a pin. The [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job that *writes* these pins defaults to the **unqualified** names (`cpf_observations`, …) — correct for its side, since Connect qualifies a pin by its publishing account. Reading a local folder board written by that job therefore needs the `CPF_PIN_*` overrides; see [cpf-report → Verifying the chain locally](https://github.com/WB-DECIS/cpf-report#verifying-the-chain-locally).
````

with

````markdown
The API takes **one** pin name from its configuration — the themes index, `THEMES_PIN` in [`src/pin_store.py`](src/pin_store.py):

```python
THEMES_PIN = os.getenv("CPF_PIN_THEMES", "tfujs/cpf_themes")
```

Every other name — the shared reference and each theme's observations and metadata — is read from inside the index and used **verbatim**. The [`cpf-data360-sync`](https://github.com/WB-DECIS/cpf-data360-sync) job writes the index with the names exactly as it wrote the pins: `<owner>/cpf_…` on Connect, bare `cpf_…` on a folder board (pins rejects bare names on Connect and qualified names on a folder board). The default is owner-qualified for Connect; for a local folder board set `CPF_PIN_THEMES=cpf_themes`.

The legacy constants `OBS_PIN` / `REF_PIN` / `META_PIN` (`CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`, owner-qualified `tfujs/…` defaults) are read only in legacy mode (`CPF_LEGACY_PINS=1`).
````

17. **the `main.py` paragraph** — replace

```markdown
Reads the snapshot from pins once at startup (`read_snapshot(get_board())`) into `_data` / `_ref` / `_indicators` / `_indicator_metadata`, then calls `data_inputs.configure(_ref)` to populate the region/income lookups. Exposes the five endpoints above and uses `_serialize()` to recursively convert numpy/pandas types to JSON-safe Python types.
```

with

```markdown
Builds the theme registry from pins once at startup (`load_registry(get_board())`) into `_ref` (the shared country reference) and `_themes` (`{theme_id: ThemeSnapshot}`, in tab order), then calls `data_inputs.configure(_ref)` to populate the region/income lookups. Each `/get_data` and `/indicators` request runs on one theme's snapshot, so themes that share a sector name or a `short_name` never mix. Exposes the six endpoints above and uses `_serialize()` to recursively convert numpy/pandas types to JSON-safe Python types.
```

18. **the `load_aggregation_exclusions` bullet** — replace

```markdown
- `load_aggregation_exclusions(path, valid_short_names)` — reads `aggregation_exclusions.yaml` → a set of indicators excluded from sector-level aggregates, validated against the active selection.
```

with

```markdown
- `sector_mean_exclusions(indicator_metadata)` — a theme's indicators excluded from sector-level aggregates: those with `sector_mean: false` in its metadata pin.
- `load_aggregation_exclusions(path, valid_short_names)` — legacy mode only: reads `aggregation_exclusions.yaml`; names outside the selection are logged at WARNING and dropped.
```

19. **the call graph, endpoint nodes** — replace

```markdown
        EP1["GET /get_data"]
        EP2["GET /indicators"]
```

with

```markdown
        EP0["GET /themes"]
        EP1["GET /get_data?theme="]
        EP2["GET /indicators?theme="]
```

20. **the call graph, startup nodes** — replace

```markdown
        RS["read_snapshot() (pins)"]
        CFG["configure()"]
        IR["_indicator_records"]
```

with

```markdown
        RS["load_registry() (pins)"]
        CFG["configure()"]
        TR["_theme_records"]
        IR["_themes[theme].records"]
```

21. **the call graph, first endpoint edge** — replace

```markdown
    EP1 --> PP2
    EP1 --> SER
```

with

```markdown
    EP0 --> TR
    EP1 --> PP2
    EP1 --> SER
```

22. **the call graph, startup edges** — replace

```markdown
    RS --> IR
```

with

```markdown
    RS --> TR
    RS --> IR
```

23. **the startup-loading paragraph** — replace

```markdown
`main.py` calls `read_snapshot(get_board())` to load the observations, reference, indicator metadata and selection from the pins, then `data_inputs.configure(_ref)` to build the region/income lookups and the `/indicators`, `/regions`, `/income_groups` record tables.
```

with

```markdown
`main.py` calls `load_registry(get_board())` to load the themes index, the shared reference and each theme's observations, indicator metadata and selection from the pins, then `data_inputs.configure(_ref)` to build the region/income lookups and the `/themes`, `/regions`, `/income_groups` record tables.
```

- [ ] **Step 2: Update `CLAUDE.md`**

1. **Repository Overview, second paragraph** — replace

```markdown
then publishes them as **pins**; this API reads those pins at startup.
```

with

```markdown
then publishes them as **pins** — two per theme, plus a shared country reference and a themes index; this API reads those pins at startup and serves each theme separately.
```

2. **the layout block, `main.py` line** — replace

```markdown
main.py               # FastAPI app: reads pins at startup, wraps preprocess_data()
```

with

```markdown
main.py               # FastAPI app: loads the theme registry at startup, wraps preprocess_data()
```

3. **Data acquisition (separate repo)** — replace

```markdown
fetching Data360 + FMR and publishing the three pins (`cpf_observations`, `cpf_country_reference`, `cpf_metadata`) is done by
```

with

```markdown
fetching Data360 + FMR and publishing the pins (per theme `cpf_observations_<theme>` + `cpf_metadata_<theme>`, the shared `cpf_country_reference`, and the `cpf_themes` index, written last) is done by
```

4. **`src/pin_store.py`** — replace

```markdown
**`src/pin_store.py`** – read seam over the `pins` library. `board_folder` locally, `board_connect` on Posit Connect (env `CPF_PINS_BOARD`). `read_snapshot` loads the three pins at startup (`write_snapshot` is retained only for its round-trip test). The pin names are defined here as the module constants `OBS_PIN` / `REF_PIN` / `META_PIN` (env-overridable via `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`) — the single source of truth for the pin names.
```

with

```markdown
**`src/pin_store.py`** – read seam over the `pins` library. `board_folder` locally, `board_connect` on Posit Connect (env `CPF_PINS_BOARD`). `load_registry` reads the themes index named by `THEMES_PIN` (`CPF_PIN_THEMES`, default `tfujs/cpf_themes`), then the shared reference and one `ThemeSnapshot` per theme, using the pin names the index lists **verbatim**. A theme whose pins cannot be read is logged at ERROR and skipped; an unreadable index or reference, or zero themes, fails startup. At load each theme's `region_code` / `income_group_code` are dropped and re-attached from the shared reference, and its sector-mean exclusions come from `sector_mean: false` in its metadata. `CPF_LEGACY_PINS=1` (rollout only) instead serves the single-theme pins `OBS_PIN` / `REF_PIN` / `META_PIN` (`CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`) as theme `planet` through `read_snapshot` (`write_snapshot` is retained only for its round-trip test).
```

5. **`src/data_inputs.py`, the last bullet** — replace

```markdown
- `load_aggregation_exclusions(path, valid_short_names)` → sector-aggregate exclusion set
```

with

```markdown
- `sector_mean_exclusions(indicator_metadata)` → a theme's sector-aggregate exclusion set (`sector_mean: false`)
- `load_aggregation_exclusions(path, valid_short_names)` → legacy-mode exclusion set from `aggregation_exclusions.yaml`; unknown names are logged at WARNING and dropped
```

6. **the indicator-metadata sentence** — replace

```markdown
Indicator metadata (`{short_name: {direction, sector, full_name, sub_category, label}}`), the ordered selection, and the `/indicators` records are read from the `cpf_metadata` pin (produced by cpf-data360-sync).
```

with

```markdown
Indicator metadata (`{short_name: {direction, sector, full_name, sub_category, label, sector_mean}}`), the ordered selection, and the `/indicators` records (in list order) are read from each theme's `cpf_metadata_<theme>` pin (produced by cpf-data360-sync).
```

7. **`main.py` bullets** — replace

```markdown
- Reads the snapshot from pins once at startup (`read_snapshot(get_board())`) into `_data` / `_ref` / `_indicators` / `_indicator_metadata`, then `data_inputs.configure(_ref)`
- Endpoints: `GET /get_data?country=<ISO3>`, `/indicators`, `/regions`, `/income_groups`, `/countries`
```

with

```markdown
- Loads the theme registry once at startup (`load_registry(get_board())`) into `_ref` and `_themes` (`{theme_id: ThemeSnapshot}`, in tab order), then calls `data_inputs.configure(_ref)` once
- Endpoints: `GET /themes`, `/get_data?country=<ISO3>&theme=<id>`, `/indicators?theme=<id>`, `/regions`, `/income_groups`, `/countries`. `theme` defaults to `planet`; an unknown theme returns 422 (`Unknown theme '<x>'. Valid themes: …`); `/get_data` echoes a top-level `theme`; `/indicators` adds `theme` to each record as it serves it (the stored records are not modified)
```

8. **Development Setup, the sync command** — replace

```markdown
#    CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

with

```markdown
#    CPF_SELECTION_DIR=../cpf-indicator-selection CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins python -m cpf_sync.pipeline
```

9. **Development Setup, the run command** — replace

```markdown
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --reload
```

with

```markdown
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins CPF_PIN_THEMES=cpf_themes uvicorn main:app --reload
```

10. **the environment-variable paragraph** — replace

```markdown
Key environment variables: `CPF_PINS_BOARD` (`folder` default / `connect`), `CPF_PINS_FOLDER` (local board dir, default `data/pins`), and the pin-name overrides `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` (defined in `src/pin_store.py`). On Posit Connect: `CPF_PINS_BOARD=connect` + `CONNECT_SERVER` + `CONNECT_API_KEY` (the latter two read by the `pins` library). Indicator-selection and fetch settings (`CPF_INDICATOR_YAML`, `CPF_PILLAR`, `CPF_TIME_FROM`) now live with the cpf-data360-sync job.
```

with

```markdown
Key environment variables: `CPF_PINS_BOARD` (`folder` default / `connect`), `CPF_PINS_FOLDER` (local board dir, default `data/pins`), `CPF_PIN_THEMES` (the themes index pin, default `tfujs/cpf_themes`; `cpf_themes` for a local folder board), and `CPF_LEGACY_PINS=1` (rollout only: serve the single-theme pins named by `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA` as theme `planet`, with `aggregation_exclusions.yaml`). All are read in `src/pin_store.py`. On Posit Connect: `CPF_PINS_BOARD=connect` + `CONNECT_SERVER` + `CONNECT_API_KEY` (the latter two read by the `pins` library). Indicator-selection and fetch settings (`CPF_SELECTION_DIR`, `CPF_THEMES`, `CPF_TIME_FROM`) live with the cpf-data360-sync job.
```

11. **Key Domain Concepts, **Indicators**** — replace

```markdown
Iteration 1 covers the 26 "planet"-pillar indicators across 4 sectors (Agriculture, Climate change, Environment, Water).
```

with

```markdown
They are grouped into **themes** (Planet, Infrastructure, …), each with its own list, pins and snapshot; Planet covers 26 indicators across 4 sectors (Agriculture, Climate change, Environment, Water). An indicator is identified by `(theme, short_name)`: two themes may share a `short_name` or a sector name without mixing.
```

12. **Adding or Modifying Indicators, steps 1 and 3** — replace

```markdown
1. Add the indicator to the enriched `indicator-selection.yaml` (upstream `WB-DECIS/cpf-indicator-selection`, consumed by cpf-data360-sync) under `planet: <sector_key>:` with `short_name`, `dataset_id` (Data360 `DATABASE_ID`), `indicator_id`, `full_name`, `group` (→ sub_category), `direction`, and `label`.
```

with

```markdown
1. Add the indicator to its theme's file `themes/<id>.yaml` (upstream `WB-DECIS/cpf-indicator-selection`, consumed by cpf-data360-sync) under a sector's `indicators:` with `short_name`, `dataset_id` (Data360 `DATABASE_ID`), `indicator_id`, `full_name`, `group` (→ sub_category), `direction`, and `label`; add `sector_mean: false` to keep it out of its sector's mean. A new theme also needs an entry in `themes.yaml`.
```

13. **Adding or Modifying Indicators, step 3** — replace

```markdown
3. Re-run the **cpf-data360-sync** job to republish the pins. No changes to `utils.py`, `benchmarking.py`, or `analysis.py` here are needed unless the formula logic differs.
```

with

```markdown
3. Re-run the **cpf-data360-sync** job to republish the pins, then restart the API (it reads the pins at startup). For a new theme, first grant the API viewer access to its two new pins. No changes to `utils.py`, `benchmarking.py`, or `analysis.py` here are needed unless the formula logic differs.
```

14. **Deployment, second paragraph** — replace

```markdown
the API reads them via `CPF_PINS_BOARD=connect`. See the cpf-data360-sync repo for its deployment and scheduling.
```

with

```markdown
the API reads them via `CPF_PINS_BOARD=connect` and `CPF_PIN_THEMES`, and needs viewer access to the index, the reference and every theme's two pins (Connect creates each pin owner-only). Two git-backed contents run the same code: `dev-cpf-api` tracks `DEV` with `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes` (and reads the `dev_*` pins the index lists), `cpf-api` tracks `main` with `CPF_PIN_THEMES=<sync-owner>/cpf_themes`. Branch workflow: feature branch from `DEV` → PR into `DEV` → check the DEV chain → PR `DEV` → `main`; hotfixes branch from `main` and are merged back into `DEV`. README → "Data pins on Connect" has legacy mode (`CPF_LEGACY_PINS=1`) and the deploy order. See the cpf-data360-sync repo for its deployment and scheduling.
```

15. **Guidelines, **Keep layers separate**** — replace

```markdown
`pin_store` is the only storage I/O here (it reads the three pins);
```

with

```markdown
`pin_store` is the only storage I/O here (it reads the themes index, the shared reference and each theme's pins);
```

- [ ] **Step 3: Check the docs against the code**

Run: `grep -n "read_snapshot(get_board())\|three pins\|main.py:43" README.md CLAUDE.md`
Expected: no output.

Run: `python -m pytest`
Expected: `197 passed, 1 warning`.

- [ ] **Step 4: Commit**

```bash
git add README.md CLAUDE.md
git commit -m "docs: document themes, the registry, legacy mode and the deploy order"
```

---

## After the tasks

Every rollout step runs on the DEV chain first — `dev-cpf-api` (tracks `DEV`), the DEV sync render, the DEV app — is checked there, and only then is promoted to PROD (`cpf-api`, tracks `main`). The one-time setup (fast-forward `DEV`, branch protection, `dev-cpf-api` pointed at `DEV`) is in Global Constraints and in the spec's "Environments" checklist.

### Rollout step 1 — deploy the theme-aware API in legacy mode

Before anything else, confirm which cpf-api build production runs (spec → "Before step 1").

**On DEV:**

1. On the feature branch, regenerate `manifest.json` with the README command (`rsconnect write-manifest fastapi --overwrite --python .venv/Scripts/python.exe --entrypoint main:app .`) and commit it with `chore: update manifest`, so it travels with the PRs. Dependencies do not change.
2. In `dev-cpf-api`'s **Vars**: add `CPF_LEGACY_PINS=1`. Keep `CPF_PINS_BOARD=connect` and today's `CPF_PIN_OBSERVATIONS` / `CPF_PIN_REFERENCE` / `CPF_PIN_METADATA`. Leave `CPF_PIN_THEMES` unset. Do this before the merge: without it the redeploy looks for an index that does not exist yet and fails to start.
3. Merge the PR into `DEV`; Connect redeploys `dev-cpf-api`. Then check:
   - the log shows `CPF_LEGACY_PINS=1: serving the legacy pins as theme 'planet'` (and, if the selection lacks an excluded indicator, one `Ignoring unknown indicator short_names …` WARNING);
   - `GET /themes` → one entry, `{"theme_id": "planet", "theme_name": "Planet", "order": 1, "generated_at": "<legacy metadata's generated_at>"}`;
   - `GET /get_data?country=PER` → today's four tables plus `"theme": "planet"`; `GET /get_data?country=PER&theme=infrastructure` → 422;
   - the DEV app (not yet theme-aware) still renders Planet: it reads the `/get_data` tables by name (`api_data$values`, …), so the extra `theme` key is ignored.

**Promote to PROD:** set the same **Vars** on `cpf-api` (step 2), then open and merge the PR `DEV` → `main`; Connect redeploys `cpf-api`. Repeat the checks of step 3 against `cpf-api` and the PROD app.

### Rollout step 2 — switch to the themes index

After the multi-theme cpf-data360-sync job is deployed, has had `CPF_PILLAR`, `CPF_PIN_OBSERVATIONS` and `CPF_PIN_METADATA` removed, and has rendered on the same chain (the sync plan covers that). This step changes only Connect settings, not code.

**On DEV** (after the DEV sync render, which writes the `dev_*` pins):

1. On Connect, grant the account whose `CONNECT_API_KEY` `dev-cpf-api` uses **viewer** access to `<sync-owner>/dev_cpf_themes`, `<sync-owner>/dev_cpf_country_reference`, `<sync-owner>/dev_cpf_observations_planet` and `<sync-owner>/dev_cpf_metadata_planet` (Connect creates each pin owner-only; all four are new).
2. In `dev-cpf-api`'s **Vars**: set `CPF_PIN_THEMES=<sync-owner>/dev_cpf_themes`; remove `CPF_LEGACY_PINS`. Leave the legacy `CPF_PIN_*` vars; they are ignored now and go in step 6.
3. Restart `dev-cpf-api`, then check:
   - no ERROR in the startup log (an ERROR `Theme 'planet' skipped: …` means a grant is missing; with no theme left, startup fails with `RuntimeError: No theme listed in '…' could be loaded`);
   - `GET /themes` → `planet` with the DEV sync render's `generated_at`;
   - `GET /indicators` → Planet's records in `themes/planet.yaml` order, each with `"theme": "planet"`;
   - the DEV app still renders Planet.

**Promote to PROD** (after the PROD sync render):

1. Grant `cpf-api`'s account **viewer** access to `<sync-owner>/cpf_themes`, `<sync-owner>/cpf_observations_planet` and `<sync-owner>/cpf_metadata_planet`. `cpf_country_reference` keeps the grant it already has, as long as the PROD index's `reference_pin` names the same pin.
2. In `cpf-api`'s **Vars**: set `CPF_PIN_THEMES=<sync-owner>/cpf_themes`; remove `CPF_LEGACY_PINS`.
3. Restart `cpf-api` and repeat the DEV checks against it and the PROD app.

### Local chain

The spec's Verification section runs a three-indicator Infrastructure draft through every layer before step 3. It is optional, for offline work; the DEV chain is where changes are checked before PROD. This repository's part, after the sync job has written a folder board (sync plan; confirm the three Data360 ids of the shared Infrastructure fixture against the Data360 metadata endpoint before a live run):

```bash
# in cpf-api
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins CPF_PIN_THEMES=cpf_themes \
  uvicorn main:app --port 8000

curl -s http://127.0.0.1:8000/themes
curl -s "http://127.0.0.1:8000/get_data?country=PER&theme=infrastructure" \
  | python -c "import json,sys; d=json.load(sys.stdin); print(d['theme'], list(d), [r['sector'] for r in d['percentile_rank_sector_mean']])"
curl -s "http://127.0.0.1:8000/indicators?theme=infrastructure" \
  | python -c "import json,sys; print([(r['short_name'], r['theme']) for r in json.load(sys.stdin)])"
curl -s -w " %{http_code}\n" "http://127.0.0.1:8000/get_data?country=PER&theme=people"
```

Expected (verified against a synthetic folder board with the same pin layout; `generated_at` will differ):

```
[{"theme_id":"planet","theme_name":"Planet","order":1,"generated_at":"…"},{"theme_id":"infrastructure","theme_name":"Infrastructure","order":2,"generated_at":"…"}]
infrastructure ['theme', 'values', 'percentile_rank', 'percentile_rank_sector_mean', 'distance'] ['Energy', 'ICT and digital', 'Water']
[('access_to_electricity', 'infrastructure'), ('safely_managed_drinking_water', 'infrastructure'), ('internet_users', 'infrastructure')]
{"detail":"Unknown theme 'people'. Valid themes: planet, infrastructure"} 422
```

`percentile_rank_sector_mean` rows come sorted by sector name; display order is `/indicators`' job. Then point the app at this API (`CPF_API_URL=http://127.0.0.1:8000`, any non-empty `CONNECT_API_KEY`) for the report plan's checks.

### Rollout step 6 — cleanup owned by this repository

In this order, after the app no longer needs the Planet-without-echo allowance. The code deletions go through `DEV` first, like every change, and reach `main` at the next promotion:

- Delete legacy mode: `_load_legacy()`, the `CPF_LEGACY_PINS` branch and the `legacy_exclusions_path` parameter of `load_registry()`; `OBS_PIN` / `REF_PIN` / `META_PIN`; `Snapshot`, `read_snapshot()`, `write_snapshot()` and their two round-trip tests, plus `test_legacy_*` in `tests/test_pin_store.py`.
- Delete `load_aggregation_exclusions()`, its `TestLoadAggregationExclusions` tests, `AGGREGATION_EXCLUSIONS_PATH` in `main.py`, `aggregation_exclusions.yaml`, and the `yaml` import in `src/data_inputs.py` if nothing else uses it.
- On both Connect contents, `dev-cpf-api` first: unset `CPF_LEGACY_PINS`, `CPF_PIN_OBSERVATIONS`, `CPF_PIN_REFERENCE` and `CPF_PIN_METADATA`.
- Docs: drop the legacy rows and paragraphs added in Task 5; update the "Where this fits" chain diagram together with its mirrors in the other repositories.

### Noticed and left alone

- `requirements.txt` does not list PyYAML, which `src/data_inputs.py` imports; it arrives as a dependency of `pins`.
- `CLAUDE.md`'s "Unit Testing" examples (`patch("main._aggregation_exclusions", set())`, …) predate the pins refactor, as its own note says; they now describe globals that no longer exist.
- `/countries`, `/regions` and `/income_groups` take no `theme`, as the spec says: they come from the shared reference.
