# Replace Excel `Ref` sheet with JSON-sourced country reference

**Date:** 2026-04-07
**Status:** Approved
**Scope:** `src/data_inputs.py` and downstream consumers of region/income-group constants

## Problem

`load_country_reference()` currently reads the country classification table from
the `Ref` sheet of `inputs/GRID_Master_mock_data.xlsx`. That sheet is outdated.
The authoritative source is now the World Bank SDMX FMR API, which exposes
country, region, and income-group reference data across five separate JSON
responses.

The classification information needs to come from those five JSONs instead, and
the legacy hardcoded constants (`VALID_REGIONS`, `REGION_ABBREV`, etc.) need to
stop being a parallel source of truth.

## Goals

1. `load_country_reference()` returns a DataFrame built by parsing and merging
   five JSON files committed to `inputs/reference/`.
2. Each JSON file is parsed by its own dedicated helper function. Helpers share
   common internal primitives wherever the JSON structures overlap.
3. The merged ref DataFrame becomes the **single source of truth** for region
   and income-group information. All legacy constants
   (`VALID_REGIONS`, `VALID_INCOME_GROUPS`, `REGION_ABBREV`, `INCOME_GROUP_ABBREV`,
   `REGION_FULL_TO_ABBREV`, `INCOME_GROUP_FULL_TO_ABBREV`) are derived from it
   at module-import time. No region or income-group information is hardcoded.
4. Region "top-level vs. sub-region" classification is derived programmatically
   from the data, not from a hand-curated allowlist.

## Non-goals

- No changes to `load_raw_data()`, the indicator catalogue, or any analysis
  logic.
- No live HTTP fetching of the JSONs. They are committed static files.
- No refactoring of `analysis.py` / `analysis2.py` / `utils2.py` beyond what is
  required to absorb the changed region naming and abbreviation keys.

## Source data

Five JSON files, committed to `inputs/reference/`:

| File | SDMX type | Provides |
|---|---|---|
| `fmr-economies.json` | Codelist `CL_REF_ECONOMY` | country code → country name |
| `fmr-regions.json` | Codelist `CL_REF_REGION` | region code → region name |
| `fmr-region-classification.json` | Hierarchy `H_WB_REGIONS` | country → region code (under WLD) |
| `fmr-income-groups.json` | Codelist `CL_REF_INCOME_LEVEL` | income-group code → name |
| `fmr-income-classification.json` | Hierarchy `H_WB_INCOME` | country → income-group code |

The two Codelist payloads share a common structure:
`Codelist[0].items[*]` with `id` and `names[locale=en].value`.

The two Hierarchy payloads share a common structure:
`Hierarchy[0].codes[*].codes[*]` (parent → child pairs). The region hierarchy
has an extra `WLD` root level above the regions; the income hierarchy puts
income groups directly at the top.

## Design

### Module-level layout (in `src/data_inputs.py`)

```
REFERENCE_DIR = Path(__file__).parent.parent / "inputs" / "reference"

# --- Internal JSON parsing primitives ---
_load_json(filename)
_parse_codelist_items(payload)            -> DataFrame[id, name]
_parse_hierarchy_pairs(payload, root)     -> DataFrame[parent_code, child_code]

# --- Per-file parsers ---
_parse_economies()                        -> DataFrame[country_code, country_name]
_parse_regions()                          -> DataFrame[region_code, region]
_parse_region_classification()            -> DataFrame[country_code, region_code]   # top-level only
_parse_income_groups()                    -> DataFrame[income_group_code, income_group]
_parse_income_classification()            -> DataFrame[country_code, income_group_code]

# --- Top-level region derivation ---
_derive_top_level_region_codes(pairs)     -> set[str]

# --- Public loader ---
load_country_reference()                  -> DataFrame[country_code, country_name,
                                                       region_code, region,
                                                       income_group_code, income_group]

# --- Derived constants (built once at import time from the ref dataframe) ---
_REF_DF = load_country_reference()
REGION_ABBREV, INCOME_GROUP_ABBREV
VALID_REGIONS, VALID_INCOME_GROUPS
REGION_FULL_TO_ABBREV, INCOME_GROUP_FULL_TO_ABBREV
```

### Internal helpers

**`_load_json(filename)`** — open `REFERENCE_DIR / filename`, parse with the
stdlib `json` module, return the parsed dict.

**`_parse_codelist_items(payload)`** — generic SDMX Codelist parser. Walks
`payload["Codelist"][0]["items"]`, extracts each item's `id` and the English
name from `names[*]` (the entry where `locale == "en"`). Returns a DataFrame
with columns `id` and `name`. Used by `_parse_economies`, `_parse_regions`,
and `_parse_income_groups`.

**`_parse_hierarchy_pairs(payload, root=None)`** — generic SDMX Hierarchy
parser. Walks `payload["Hierarchy"][0]["codes"]` and yields `(parent_code,
child_code)` pairs.
- If `root` is provided (e.g. `"WLD"`), the function descends into the matching
  root node first and treats its children as the parent codes. This handles the
  region hierarchy where countries sit two levels deep.
- If `root` is `None`, the top-level entries are treated as parents and their
  immediate children as the child codes. This handles the income hierarchy.

Returns a DataFrame with columns `parent_code` and `child_code`.

### Per-file parsers

Each is a thin wrapper that calls the appropriate generic helper and renames
columns to the domain-specific names:

```python
def _parse_economies() -> pd.DataFrame:
    df = _parse_codelist_items(_load_json("fmr-economies.json"))
    return df.rename(columns={"id": "country_code", "name": "country_name"})

def _parse_regions() -> pd.DataFrame:
    df = _parse_codelist_items(_load_json("fmr-regions.json"))
    return df.rename(columns={"id": "region_code", "name": "region"})

def _parse_income_groups() -> pd.DataFrame:
    df = _parse_codelist_items(_load_json("fmr-income-groups.json"))
    return df.rename(columns={"id": "income_group_code", "name": "income_group"})

def _parse_region_classification() -> pd.DataFrame:
    pairs = _parse_hierarchy_pairs(_load_json("fmr-region-classification.json"), root="WLD")
    pairs = pairs.rename(columns={"parent_code": "region_code", "child_code": "country_code"})
    top_level = _derive_top_level_region_codes(pairs)
    return pairs[pairs["region_code"].isin(top_level)].reset_index(drop=True)

def _parse_income_classification() -> pd.DataFrame:
    pairs = _parse_hierarchy_pairs(_load_json("fmr-income-classification.json"))
    return pairs.rename(columns={"parent_code": "income_group_code", "child_code": "country_code"})
```

### Top-level region derivation

```python
def _derive_top_level_region_codes(region_class_pairs: pd.DataFrame) -> set[str]:
    """
    A region is top-level iff no other region's country set is a strict
    superset of its own.

    For the WB region hierarchy this yields {EAS, ECS, LCN, MEA, NAC, SAS, SSF}
    automatically: AFE and AFW are subsets of SSF, all other regions are
    pairwise disjoint.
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

This is a fully data-driven definition: if the source ever adds new regions or
restructures the hierarchy, no code change is needed.

### Public loader

```python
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

    Only countries that are classified into both a (top-level) region and an
    income group appear in the result. Sub-regions (AFE, AFW) are excluded so
    that each country maps to exactly one region.
    """
    economies          = _parse_economies()
    regions            = _parse_regions()
    region_class       = _parse_region_classification()
    income_groups      = _parse_income_groups()
    income_class       = _parse_income_classification()

    df = (
        economies
        .merge(region_class,  on="country_code", how="inner")
        .merge(regions,       on="region_code",  how="left")
        .merge(income_class,  on="country_code", how="inner")
        .merge(income_groups, on="income_group_code", how="left")
    )
    return df[
        ["country_code", "country_name",
         "region_code", "region",
         "income_group_code", "income_group"]
    ].reset_index(drop=True)
```

The two inner joins on classification tables guarantee both `region_code` and
`income_group_code` are populated. The two left joins on the codelists then
attach human-readable names.

### Derived constants

```python
_REF_DF = load_country_reference()

REGION_ABBREV = (
    _REF_DF[["region_code", "region"]]
    .drop_duplicates()
    .sort_values("region_code")
    .set_index("region_code")["region"]
    .to_dict()
)
INCOME_GROUP_ABBREV = (
    _REF_DF[["income_group_code", "income_group"]]
    .drop_duplicates()
    .sort_values("income_group_code")
    .set_index("income_group_code")["income_group"]
    .to_dict()
)
VALID_REGIONS = list(REGION_ABBREV.values())
VALID_INCOME_GROUPS = list(INCOME_GROUP_ABBREV.values())
REGION_FULL_TO_ABBREV = {v: k for k, v in REGION_ABBREV.items()}
INCOME_GROUP_FULL_TO_ABBREV = {v: k for k, v in INCOME_GROUP_ABBREV.items()}
```

The 7 hardcoded constant blocks are deleted.

### `load_data()` change

`load_data(filepath)` no longer passes `filepath` to `load_country_reference()`:

```python
def load_data(filepath: str | Path) -> dict:
    return {
        "data": load_raw_data(filepath),
        "ref":  load_country_reference(),
    }
```

`main.py` startup code is updated identically.

## Behavioural changes (intended)

1. **Region names change.**
   - `"Middle East, North Africa, Afghanistan & Pakistan (excluding high income)"`
     → `"Middle East, North Africa, Afghanistan & Pakistan"`
   - `"Sub-Saharan Africa (excluding high income)"` is no longer a value;
     all African countries get `"Sub-Saharan Africa"`.
   - `VALID_REGIONS` shrinks from 8 → 7 entries.
   - `REGION_ABBREV` loses the `"SSA"` key.

2. **Income groups gain a 5th category.**
   - `INX` ("Not classified") is included so that Ethiopia (`ETH`) and
     Venezuela (`VEN`) remain in the ref DataFrame.
   - `VALID_INCOME_GROUPS` grows from 4 → 5 entries.

3. **Income-group abbreviation keys change.**
   - `LMI` → `LMC` (official WB code for Lower middle income)
   - `UMI` → `UMC` (official WB code for Upper middle income)
   - `HIC`, `LIC` are unchanged.
   - A grep confirmed no Python code outside the constant definition itself
     hardcodes `"LMI"` or `"UMI"` as a string literal.

4. **Module import now reads JSON files.**
   `load_country_reference()` is invoked at import time to build the derived
   constants. If `inputs/reference/` is missing or any JSON is malformed,
   import of `src.data_inputs` will fail. (This mirrors how
   `load_indicator_catalogue()` is already called at import time for the
   indicator catalogue CSV.)

## Files changed

| File | Change |
|---|---|
| `inputs/reference/*.json` | New — five JSON files committed to the repo |
| `src/data_inputs.py` | Replace `load_country_reference()`, add helpers, replace hardcoded constant blocks with derivations |
| `src/analysis.py` | No code changes expected; downstream values change (region names) |
| `src/analysis2.py` | Same |
| `src/utils2.py` | Same |
| `main.py` | Drop `filepath` arg from the `load_country_reference()` call site (if any direct call exists) |
| `tests/test_data_inputs.py` | Update length assertions (`VALID_REGIONS`: 8→7, `VALID_INCOME_GROUPS`: 4→5); add tests for new helpers |
| `tests/fixtures/reference/*.json` | New — minimal JSON fixtures for unit-testing the helpers without the full payloads |
| `.gitignore` | Ensure `inputs/reference/` is **not** ignored (the `inputs/` Excel exclusion must be narrowed if necessary) |

## Testing strategy

**Unit tests for parsing primitives** (`test_data_inputs.py`):

- `_parse_codelist_items` against a tiny synthetic Codelist payload (2-3 items),
  verifying English-name extraction and column names.
- `_parse_hierarchy_pairs` against a tiny synthetic Hierarchy payload, both
  with and without a `root` argument.
- `_derive_top_level_region_codes` against a synthetic input where region X
  contains regions Y and Z, plus a disjoint region W → expect `{X, W}`.

**Per-file parser tests:**

Each `_parse_*` helper is tested against a small fixture JSON committed to
`tests/fixtures/reference/`. Fixtures contain only 3-5 entries each, hand-
crafted so expected outputs are obvious.

**Integration test for `load_country_reference()`:**

- Monkeypatch `REFERENCE_DIR` to point at the fixtures directory.
- Assert the returned DataFrame has the expected columns and the expected row
  count for the fixture.
- Assert that a country present in `economies` but absent from either
  classification is excluded (inner-join behaviour).

**Constant-derivation tests:**

- Update existing length assertions (7 regions, 5 income groups).
- Verify `REGION_FULL_TO_ABBREV` is the inverse of `REGION_ABBREV`.
- Verify all values in `VALID_REGIONS` appear in `REGION_ABBREV.values()`.

**Smoke test the public API:**

Existing `test_main.py` tests that exercise `_serialize` and `/get_data` should
keep passing once their fixtures are updated to use the new region names.

## Risks and open questions

- **Risk:** any consumer (front-end, downstream report) that has hardcoded the
  old region strings (`"...(excluding high income)"`) will break. This change
  is intentional and the user has accepted it, but it warrants a release note.
- **Risk:** module-import-time failure if JSON files are missing. Mitigation:
  commit them to the repo so a fresh clone is self-contained.
- **Open question (deferred):** whether to add a script that re-fetches the
  JSONs from the WB FMR API on demand. Out of scope for this change.
