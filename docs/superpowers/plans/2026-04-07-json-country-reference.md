# JSON Country Reference Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Excel `Ref` sheet loader with a JSON-sourced country reference built from five WB SDMX FMR API responses, and make the merged ref dataframe the single source of truth for region/income-group constants.

**Architecture:** Five committed JSON files in `inputs/reference/` are parsed by dedicated per-file helpers that share two generic primitives (`_parse_codelist_items` for SDMX Codelists and `_parse_hierarchy_pairs` for SDMX Hierarchies). The merged result of `load_country_reference()` is computed once at module-import time and used to derive `REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `VALID_REGIONS`, and `VALID_INCOME_GROUPS` — eliminating the hardcoded constant blocks.

**Tech Stack:** Python 3, pandas, stdlib `json`, `pytest`.

**Spec:** [docs/superpowers/specs/2026-04-07-json-country-reference-design.md](../specs/2026-04-07-json-country-reference-design.md)

---

## File Structure

| File | Action | Responsibility |
|---|---|---|
| `inputs/reference/fmr-economies.json` | Move from `inputs/` | Country code → name (SDMX Codelist) |
| `inputs/reference/fmr-regions.json` | Move from `inputs/` | Region code → name (SDMX Codelist) |
| `inputs/reference/fmr-region-classification.json` | Move from `inputs/` | Country → region (SDMX Hierarchy) |
| `inputs/reference/fmr-income-groups.json` | Move from `inputs/` | Income-group code → name (SDMX Codelist) |
| `inputs/reference/fmr-income-classification.json` | Move from `inputs/` | Country → income group (SDMX Hierarchy) |
| `.gitignore` | Modify | Whitelist `inputs/reference/` directory |
| `src/data_inputs.py` | Modify | Replace `load_country_reference()`, add JSON parsing helpers, derive constants |
| `tests/fixtures/reference/*.json` | Create | Minimal SDMX-shaped fixtures for unit tests |
| `tests/test_data_inputs.py` | Modify | Add tests for new helpers, update length assertions |
| `tests/conftest.py` | Modify (if needed) | Fixture pointing at `tests/fixtures/reference/` |

---

## Task 1: Move JSON files into `inputs/reference/` and un-gitignore them

**Files:**
- Move: `inputs/fmr-*.json` → `inputs/reference/fmr-*.json`
- Modify: `.gitignore`

- [ ] **Step 1: Create the `inputs/reference/` directory and move files**

```bash
mkdir -p inputs/reference
mv inputs/fmr-economies.json            inputs/reference/
mv inputs/fmr-regions.json               inputs/reference/
mv inputs/fmr-region-classification.json inputs/reference/
mv inputs/fmr-income-groups.json         inputs/reference/
mv inputs/fmr-income-classification.json inputs/reference/
ls inputs/reference/
```

Expected: 5 JSON files listed.

- [ ] **Step 2: Whitelist `inputs/reference/` in `.gitignore`**

Open `.gitignore` and locate the existing `/inputs/*` block:

```
/inputs/*
!/inputs/GRID_Master_mock_data.xlsx
!/inputs/indicator_catalogue.csv
```

Add a single line below them:

```
!/inputs/reference/
```

Note: A single negation on the directory is sufficient — git's gitignore semantics will then track files inside it.

- [ ] **Step 3: Verify git sees the JSON files as tracked**

Run: `git status`
Expected: 5 new files under `inputs/reference/` shown as untracked, and the `.gitignore` modification shown.

- [ ] **Step 4: Commit**

```bash
git add .gitignore inputs/reference/
git commit -m "chore: move WB SDMX reference JSONs into inputs/reference/"
```

---

## Task 2: Create test fixtures

**Files:**
- Create: `tests/fixtures/reference/fmr-economies.json`
- Create: `tests/fixtures/reference/fmr-regions.json`
- Create: `tests/fixtures/reference/fmr-region-classification.json`
- Create: `tests/fixtures/reference/fmr-income-groups.json`
- Create: `tests/fixtures/reference/fmr-income-classification.json`

The fixtures must mirror the SDMX structure of the real files but be hand-tiny so expected outputs are obvious. Use **3 countries** (`AAA`, `BBB`, `CCC`), **2 regions** (`R1`, `R2`) where `R1` contains `R2` as a sub-region (so the top-level derivation can be tested), and **2 income groups** (`G1`, `G2`).

Country layout:
- `AAA` → region `R1` (top-level), income group `G1`
- `BBB` → region `R1` (top-level) AND region `R2` (sub-region of R1), income group `G2`
- `CCC` → region `R1` (top-level) only, no income group → should be excluded by inner join

- [ ] **Step 1: Create `tests/fixtures/reference/fmr-economies.json`**

```json
{
  "Codelist": [
    {
      "id": "CL_REF_ECONOMY",
      "items": [
        {"id": "AAA", "names": [{"locale": "en", "value": "Alphaland"}]},
        {"id": "BBB", "names": [{"locale": "en", "value": "Betania"}]},
        {"id": "CCC", "names": [{"locale": "en", "value": "Gammastan"}]}
      ]
    }
  ]
}
```

- [ ] **Step 2: Create `tests/fixtures/reference/fmr-regions.json`**

```json
{
  "Codelist": [
    {
      "id": "CL_REF_REGION",
      "items": [
        {"id": "R1", "names": [{"locale": "en", "value": "Region One"}]},
        {"id": "R2", "names": [{"locale": "en", "value": "Region Two"}]}
      ]
    }
  ]
}
```

- [ ] **Step 3: Create `tests/fixtures/reference/fmr-region-classification.json`**

R2 is a strict subset of R1 (only `BBB`), so the top-level derivation should drop R2.

```json
{
  "Hierarchy": [
    {
      "id": "H_WB_REGIONS",
      "codes": [
        {
          "id": "WLD",
          "codes": [
            {
              "id": "R1",
              "codes": [
                {"id": "AAA"},
                {"id": "BBB"},
                {"id": "CCC"}
              ]
            },
            {
              "id": "R2",
              "codes": [
                {"id": "BBB"}
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

- [ ] **Step 4: Create `tests/fixtures/reference/fmr-income-groups.json`**

```json
{
  "Codelist": [
    {
      "id": "CL_REF_INCOME_LEVEL",
      "items": [
        {"id": "G1", "names": [{"locale": "en", "value": "Group One"}]},
        {"id": "G2", "names": [{"locale": "en", "value": "Group Two"}]}
      ]
    }
  ]
}
```

- [ ] **Step 5: Create `tests/fixtures/reference/fmr-income-classification.json`**

`CCC` is intentionally absent so it gets dropped by the inner join.

```json
{
  "Hierarchy": [
    {
      "id": "H_WB_INCOME",
      "codes": [
        {
          "id": "G1",
          "codes": [
            {"id": "AAA"}
          ]
        },
        {
          "id": "G2",
          "codes": [
            {"id": "BBB"}
          ]
        }
      ]
    }
  ]
}
```

- [ ] **Step 6: Commit**

```bash
git add tests/fixtures/reference/
git commit -m "test: add SDMX fixture JSONs for country reference helpers"
```

---

## Task 3: `_load_json` and `_parse_codelist_items` (TDD)

**Files:**
- Modify: `src/data_inputs.py` (add helpers)
- Modify: `tests/test_data_inputs.py` (add tests)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_data_inputs.py`:

```python
from pathlib import Path
import pandas as pd
from src.data_inputs import _load_json, _parse_codelist_items

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "reference"


def test_load_json_reads_fixture(monkeypatch):
    from src import data_inputs
    monkeypatch.setattr(data_inputs, "REFERENCE_DIR", FIXTURE_DIR)
    payload = data_inputs._load_json("fmr-economies.json")
    assert payload["Codelist"][0]["id"] == "CL_REF_ECONOMY"


def test_parse_codelist_items_extracts_id_and_english_name():
    payload = {
        "Codelist": [
            {
                "items": [
                    {"id": "X", "names": [{"locale": "en", "value": "X-name"}]},
                    {"id": "Y", "names": [
                        {"locale": "fr", "value": "Y-fr"},
                        {"locale": "en", "value": "Y-name"},
                    ]},
                ]
            }
        ]
    }
    df = _parse_codelist_items(payload)
    assert list(df.columns) == ["id", "name"]
    assert len(df) == 2
    assert df.iloc[0].to_dict() == {"id": "X", "name": "X-name"}
    assert df.iloc[1].to_dict() == {"id": "Y", "name": "Y-name"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_data_inputs.py::test_load_json_reads_fixture tests/test_data_inputs.py::test_parse_codelist_items_extracts_id_and_english_name -v`
Expected: FAIL with `ImportError` (helpers don't exist yet).

- [ ] **Step 3: Add the helpers to `src/data_inputs.py`**

Near the top of `src/data_inputs.py`, add the `json` import and a `REFERENCE_DIR` constant:

```python
import json
```

Just after the existing `CATALOGUE_PATH = ...` line, add:

```python
REFERENCE_DIR = Path(__file__).parent.parent / "inputs" / "reference"
```

Then add the two helpers (place them above the existing `# Data sheet loader` comment):

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_data_inputs.py::test_load_json_reads_fixture tests/test_data_inputs.py::test_parse_codelist_items_extracts_id_and_english_name -v`
Expected: 2 PASSED.

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py tests/test_data_inputs.py
git commit -m "feat(data_inputs): add _load_json and _parse_codelist_items helpers"
```

---

## Task 4: `_parse_hierarchy_pairs` (TDD)

**Files:**
- Modify: `src/data_inputs.py`
- Modify: `tests/test_data_inputs.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_data_inputs.py`:

```python
from src.data_inputs import _parse_hierarchy_pairs


def test_parse_hierarchy_pairs_with_root():
    """Region hierarchy: WLD root → regions → countries (two levels deep)."""
    payload = {
        "Hierarchy": [
            {
                "codes": [
                    {
                        "id": "WLD",
                        "codes": [
                            {"id": "R1", "codes": [{"id": "AAA"}, {"id": "BBB"}]},
                            {"id": "R2", "codes": [{"id": "CCC"}]},
                        ],
                    }
                ]
            }
        ]
    }
    df = _parse_hierarchy_pairs(payload, root="WLD")
    assert list(df.columns) == ["parent_code", "child_code"]
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("R1", "AAA"), ("R1", "BBB"), ("R2", "CCC"),
    ]


def test_parse_hierarchy_pairs_without_root():
    """Income hierarchy: top-level codes → countries (one level deep)."""
    payload = {
        "Hierarchy": [
            {
                "codes": [
                    {"id": "G1", "codes": [{"id": "AAA"}]},
                    {"id": "G2", "codes": [{"id": "BBB"}, {"id": "CCC"}]},
                ]
            }
        ]
    }
    df = _parse_hierarchy_pairs(payload)
    assert sorted(df.itertuples(index=False, name=None)) == [
        ("G1", "AAA"), ("G2", "BBB"), ("G2", "CCC"),
    ]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_data_inputs.py::test_parse_hierarchy_pairs_with_root tests/test_data_inputs.py::test_parse_hierarchy_pairs_without_root -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Add the helper to `src/data_inputs.py`**

Below `_parse_codelist_items`, add:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_data_inputs.py::test_parse_hierarchy_pairs_with_root tests/test_data_inputs.py::test_parse_hierarchy_pairs_without_root -v`
Expected: 2 PASSED.

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py tests/test_data_inputs.py
git commit -m "feat(data_inputs): add _parse_hierarchy_pairs helper"
```

---

## Task 5: `_derive_top_level_region_codes` (TDD)

**Files:**
- Modify: `src/data_inputs.py`
- Modify: `tests/test_data_inputs.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_data_inputs.py`:

```python
from src.data_inputs import _derive_top_level_region_codes


def test_derive_top_level_region_codes_strict_subset_excluded():
    """R2 is a strict subset of R1, so only R1 (and disjoint R3) are top-level."""
    pairs = pd.DataFrame([
        {"region_code": "R1", "country_code": "AAA"},
        {"region_code": "R1", "country_code": "BBB"},
        {"region_code": "R1", "country_code": "CCC"},
        {"region_code": "R2", "country_code": "BBB"},  # ⊂ R1
        {"region_code": "R3", "country_code": "DDD"},  # disjoint
    ])
    assert _derive_top_level_region_codes(pairs) == {"R1", "R3"}


def test_derive_top_level_region_codes_no_overlap():
    """All regions disjoint → all are top-level."""
    pairs = pd.DataFrame([
        {"region_code": "R1", "country_code": "AAA"},
        {"region_code": "R2", "country_code": "BBB"},
    ])
    assert _derive_top_level_region_codes(pairs) == {"R1", "R2"}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_data_inputs.py -k derive_top_level -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Add the helper to `src/data_inputs.py`**

Below `_parse_hierarchy_pairs`, add:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_data_inputs.py -k derive_top_level -v`
Expected: 2 PASSED.

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py tests/test_data_inputs.py
git commit -m "feat(data_inputs): add _derive_top_level_region_codes helper"
```

---

## Task 6: Per-file parser wrappers (TDD)

**Files:**
- Modify: `src/data_inputs.py`
- Modify: `tests/test_data_inputs.py`

All five wrappers are thin and tested together in one batch.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_data_inputs.py`:

```python
import pytest
from src.data_inputs import (
    _parse_economies,
    _parse_regions,
    _parse_region_classification,
    _parse_income_groups,
    _parse_income_classification,
)


@pytest.fixture
def use_fixture_reference_dir(monkeypatch):
    from src import data_inputs
    monkeypatch.setattr(data_inputs, "REFERENCE_DIR", FIXTURE_DIR)


def test_parse_economies(use_fixture_reference_dir):
    df = _parse_economies()
    assert list(df.columns) == ["country_code", "country_name"]
    assert set(df["country_code"]) == {"AAA", "BBB", "CCC"}
    assert df.set_index("country_code").loc["AAA", "country_name"] == "Alphaland"


def test_parse_regions(use_fixture_reference_dir):
    df = _parse_regions()
    assert list(df.columns) == ["region_code", "region"]
    assert df.set_index("region_code").loc["R1", "region"] == "Region One"


def test_parse_region_classification_filters_to_top_level(use_fixture_reference_dir):
    """R2 is a sub-region of R1 in the fixture and must be excluded."""
    df = _parse_region_classification()
    assert list(df.columns) == ["country_code", "region_code"]
    assert set(df["region_code"].unique()) == {"R1"}
    assert sorted(df["country_code"]) == ["AAA", "BBB", "CCC"]


def test_parse_income_groups(use_fixture_reference_dir):
    df = _parse_income_groups()
    assert list(df.columns) == ["income_group_code", "income_group"]
    assert set(df["income_group_code"]) == {"G1", "G2"}


def test_parse_income_classification(use_fixture_reference_dir):
    df = _parse_income_classification()
    assert list(df.columns) == ["country_code", "income_group_code"]
    assert df.set_index("country_code").loc["AAA", "income_group_code"] == "G1"
    assert "CCC" not in set(df["country_code"])  # absent in fixture
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_data_inputs.py -k "parse_economies or parse_regions or parse_region_classification or parse_income_groups or parse_income_classification" -v`
Expected: FAIL with ImportError.

- [ ] **Step 3: Add the wrappers to `src/data_inputs.py`**

Below `_derive_top_level_region_codes`, add:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_data_inputs.py -k "parse_economies or parse_regions or parse_region_classification or parse_income_groups or parse_income_classification" -v`
Expected: 5 PASSED.

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py tests/test_data_inputs.py
git commit -m "feat(data_inputs): add per-file SDMX parser wrappers"
```

---

## Task 7: Replace `load_country_reference()` (TDD)

**Files:**
- Modify: `src/data_inputs.py:171-183`
- Modify: `tests/test_data_inputs.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_data_inputs.py`:

```python
from src.data_inputs import load_country_reference


def test_load_country_reference_returns_expected_columns_and_inner_join(use_fixture_reference_dir):
    df = load_country_reference()

    # Schema
    assert list(df.columns) == [
        "country_code", "country_name",
        "region_code", "region",
        "income_group_code", "income_group",
    ]

    # CCC has no income classification → dropped by inner join.
    assert set(df["country_code"]) == {"AAA", "BBB"}

    aaa = df.set_index("country_code").loc["AAA"]
    assert aaa["country_name"]      == "Alphaland"
    assert aaa["region_code"]       == "R1"
    assert aaa["region"]            == "Region One"
    assert aaa["income_group_code"] == "G1"
    assert aaa["income_group"]      == "Group One"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_data_inputs.py::test_load_country_reference_returns_expected_columns_and_inner_join -v`
Expected: FAIL — old implementation still expects the Excel `Ref` sheet and a `filepath` argument.

- [ ] **Step 3: Replace `load_country_reference()` in `src/data_inputs.py`**

Replace the existing function (lines ~169-183) with:

```python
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
        .merge(region_class,  on="country_code",     how="inner")
        .merge(regions,       on="region_code",      how="left")
        .merge(income_class,  on="country_code",     how="inner")
        .merge(income_groups, on="income_group_code", how="left")
    )
    return df[
        ["country_code", "country_name",
         "region_code", "region",
         "income_group_code", "income_group"]
    ].reset_index(drop=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_data_inputs.py::test_load_country_reference_returns_expected_columns_and_inner_join -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py tests/test_data_inputs.py
git commit -m "feat(data_inputs): replace load_country_reference with JSON-based loader"
```

---

## Task 8: Update `load_data()` to drop the filepath argument

**Files:**
- Modify: `src/data_inputs.py:244-259`
- Modify: `main.py` (if it directly calls `load_country_reference`)

- [ ] **Step 1: Update `load_data()`**

Change the existing `load_data` body (around lines 244-259) so the `ref` value no longer passes `filepath`:

```python
def load_data(filepath: str | Path) -> dict:
    """
    Load both inputs and return a dict with keys 'data' and 'ref'.

    Parameters
    ----------
    filepath : path to the Excel workbook (used for raw observations only)

    Returns
    -------
    {"data": <raw observations DataFrame>, "ref": <country reference DataFrame>}
    """
    return {
        "data": load_raw_data(filepath),
        "ref":  load_country_reference(),
    }
```

- [ ] **Step 2: Check whether `main.py` calls `load_country_reference` directly**

Run: `grep -n "load_country_reference" main.py`

If a direct call exists, update it to drop the filepath argument. Otherwise no change.

- [ ] **Step 3: Run the data_inputs tests as a smoke check**

Run: `pytest tests/test_data_inputs.py -v`
Expected: All tests written so far pass.

- [ ] **Step 4: Commit**

```bash
git add src/data_inputs.py main.py
git commit -m "refactor(data_inputs): drop filepath arg from load_country_reference call sites"
```

---

## Task 9: Replace hardcoded constants with derivations

**Files:**
- Modify: `src/data_inputs.py:91-135` (delete hardcoded blocks, replace with derived versions)

This task **does not** add new tests first — Task 10 updates the existing constant tests to match the new values, which validates this task's output.

- [ ] **Step 1: Delete the hardcoded constant blocks**

In `src/data_inputs.py`, delete these existing blocks (lines ~91-135):

- `VALID_REGIONS = [...]`
- `VALID_INCOME_GROUPS = [...]`
- `INCOME_GROUP_ABBREV = {...}`
- `REGION_ABBREV = {...}`
- `REGION_FULL_TO_ABBREV = {...}`
- `INCOME_GROUP_FULL_TO_ABBREV = {...}`

**Keep** `VALID_BENCHMARK_TYPES = ["region", "income_group"]` — it is unaffected by this change.

- [ ] **Step 2: Add derived versions at the bottom of the constant section**

Place the following block immediately after the `VALID_BENCHMARK_TYPES` line:

```python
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

REGION_FULL_TO_ABBREV       = {v: k for k, v in REGION_ABBREV.items()}
INCOME_GROUP_FULL_TO_ABBREV = {v: k for k, v in INCOME_GROUP_ABBREV.items()}
```

**Important:** Because `load_country_reference()` is referenced here, this block must appear **after** the function definition in the file. If the existing constant block is positioned above `load_country_reference`, move the derived block to the bottom of the module instead (after `load_data`).

- [ ] **Step 3: Update the module docstring**

In the docstring at the top of `src/data_inputs.py`, update the line that describes `INCOME_GROUP_ABBREV`:

```python
INCOME_GROUP_ABBREV  : {abbrev: full_name}  e.g. {"UMC": "Upper middle income"}
```

(was `"UMI"`).

- [ ] **Step 4: Verify import succeeds**

Run: `python -c "from src import data_inputs; print(sorted(data_inputs.REGION_ABBREV.keys())); print(sorted(data_inputs.INCOME_GROUP_ABBREV.keys()))"`

Expected output:
```
['EAS', 'ECS', 'LCN', 'MEA', 'NAC', 'SAS', 'SSF']
['HIC', 'INX', 'LIC', 'LMC', 'UMC']
```

- [ ] **Step 5: Commit**

```bash
git add src/data_inputs.py
git commit -m "refactor(data_inputs): derive region/income-group constants from ref dataframe"
```

---

## Task 10: Update existing constant tests in `test_data_inputs.py`

**Files:**
- Modify: `tests/test_data_inputs.py:133-155`

- [ ] **Step 1: Read the existing test block**

Run: `grep -n "VALID_REGIONS\|VALID_INCOME_GROUPS\|REGION_ABBREV\|INCOME_GROUP_ABBREV\|REGION_FULL_TO_ABBREV" tests/test_data_inputs.py`

Identify the assertions that hardcode `len(VALID_REGIONS) == 8` and `len(VALID_INCOME_GROUPS) == 4`.

- [ ] **Step 2: Update the length assertions**

Change:
```python
assert len(VALID_REGIONS) == 8
```
to:
```python
assert len(VALID_REGIONS) == 7
```

Change:
```python
assert len(VALID_INCOME_GROUPS) == 4
```
to:
```python
assert len(VALID_INCOME_GROUPS) == 5
```

The other assertions in that block (`for abbrev, full in INCOME_GROUP_ABBREV.items(): assert full in VALID_INCOME_GROUPS`, the inverse-mapping check, etc.) should keep passing unchanged because they only verify internal consistency, not specific values.

- [ ] **Step 3: Run the data_inputs tests**

Run: `pytest tests/test_data_inputs.py -v`
Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
git add tests/test_data_inputs.py
git commit -m "test(data_inputs): update length assertions for new region/income-group counts"
```

---

## Task 11: Run the full test suite and fix any fallout

**Files:** Whatever surfaces.

The downstream code in `analysis.py`, `analysis2.py`, `utils2.py`, and `main.py` reads region and income-group values via the constants — which now have new keys/values. This task is the integration check.

- [ ] **Step 1: Run the full suite**

Run: `pytest -v`

- [ ] **Step 2: Categorize failures**

Expected categories of failures (none should require code changes outside tests, but check carefully):

1. **Tests that hardcode `"LMI"` or `"UMI"` as dict keys** — update to `"LMC"` / `"UMC"`.
2. **Tests that hardcode the old region names** (e.g. `"Sub-Saharan Africa (excluding high income)"` or `"Middle East, North Africa, Afghanistan & Pakistan (excluding high income)"`) — update to the new names from the JSON.
3. **Tests that assume only 4 income groups or 8 regions** — relax or update the expectations.
4. **Tests that pass `filepath` to `load_country_reference()`** — drop the argument.
5. **Tests that read the old `Ref` sheet via `load_country_reference(excel_path)`** — switch to no-arg call.

If a non-test file (`analysis.py` etc.) uses a hardcoded string region name, that's a real bug — file a note in the commit message and fix it.

- [ ] **Step 3: Fix failures iteratively**

For each failing test, read it, decide the category, apply the fix, re-run that test only with `pytest <path>::<test_name> -v` until it passes. Then move on.

- [ ] **Step 4: Re-run the full suite**

Run: `pytest -v`
Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add -u
git commit -m "test: update fixtures and assertions for new region/income-group values"
```

---

## Task 12: Manual smoke test of the API

**Files:** None.

- [ ] **Step 1: Start the API**

Run: `uvicorn main:app --reload`
Expected: server starts without errors. The startup log should show no exceptions during import of `src.data_inputs`.

- [ ] **Step 2: Hit `/get_data` for a region-benchmark country**

In a second terminal:
```bash
curl "http://127.0.0.1:8000/get_data?country=KEN&benchmark=region"
```
Expected: 200 response with a JSON body. The `region` field for Kenya should now be `"Sub-Saharan Africa"` (no `"(excluding high income)"` suffix).

- [ ] **Step 3: Hit `/get_data` for an income-benchmark country**

```bash
curl "http://127.0.0.1:8000/get_data?country=KEN&benchmark=income_group"
```
Expected: 200 response. The `income_group` field for Kenya should be `"Lower middle income"`.

- [ ] **Step 4: Stop the server**

Ctrl+C in the uvicorn terminal.

No commit — this is a verification step only.

---

## Task 13: Update `README.md` constant inventory

**Files:**
- Modify: `README.md:127` (and any other inventory lines that mention constants)

- [ ] **Step 1: Locate the constant inventory line**

Run: `grep -n "REGION_ABBREV\|INCOME_GROUP_ABBREV\|VALID_REGIONS\|VALID_INCOME_GROUPS" README.md`

- [ ] **Step 2: Update the description**

Change the existing line that says these constants are hardcoded into a description that says they are derived from the SDMX JSON files in `inputs/reference/` at module-import time. Keep the inventory list itself.

Suggested wording (adapt to existing prose):

> Region and income-group mappings (`REGION_ABBREV`, `INCOME_GROUP_ABBREV`, `REGION_FULL_TO_ABBREV`, `INCOME_GROUP_FULL_TO_ABBREV`, `VALID_REGIONS`, `VALID_INCOME_GROUPS`) are derived at import time from the WB SDMX JSON files in `inputs/reference/`. `VALID_BENCHMARK_TYPES` remains a fixed `["region", "income_group"]`.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: note that region/income constants are derived from SDMX JSONs"
```

---

## Done

All tasks complete. The merged ref dataframe is now the single source of truth, the JSON files in `inputs/reference/` are committed, and no region or income-group information is hardcoded.
