# Plan — add `indicator_id` to the `/indicators` endpoint

Status: **SUPERSEDED — do not implement as written.**

The dependency review this plan was parked for has now happened, and it changed
the decision. `indicator_id` was added to the sync job's **`records`**, not to
`indicator_metadata`, so **cpf-api needs no code change at all** — `main.py`
already serves `records` verbatim. Do **not** add the `main.py:48` projection
described in Part 2 below.

Why the change:

1. **Wrong layer.** `records` *is* the `/indicators` payload. `indicator_metadata`
   is the analysis layer's computation dict — `analysis.py` and `benchmarking.py`
   read only `direction`, `sector`, `full_name`, `label`, `sub_category` from it.
   `indicator_id` participates in no calculation. Putting it in `metadata` and then
   projecting it onto `records` moves it to where it was needed all along.
2. **The degradation was backwards.** cpf-report's guard (`app_server.R:34-36`) is a
   *presence* check. The projection would make `indicator_id` present-but-`null` on
   every row during deploy skew, passing the guard on worthless data and falling
   through to jsonlite's all-null column handling — which can yield the literal
   string `"NULL"` in every URL. Keeping the key on `records` means it is either
   present and correct, or absent and the guard trips cleanly. Both paths verified.

Retained below for the dependency map and the reasoning that led here.

## Context

`GET /indicators` currently returns `short_name`, `full_name`, `sector`,
`direction`, `sub_category`, `label`. We want `indicator_id` — the Data360
indicator code, e.g. `WB_WDI_AG_YLD_CREL_KG` — on each record so a consumer can
tie an API row back to its Data360 source.

The field **cannot be added inside cpf-api alone.** After the Data360 refactor
this repo no longer reads `indicator-selection.yaml`; `src/data_inputs.py` has no
indicator loader left, and `indicator_id` appears nowhere in this repo's Python.
`main.py:126` returns `_indicator_records` verbatim, and that is
`_snapshot.records` → `meta["records"]` read straight out of the `cpf_metadata`
pin (`src/pin_store.py:87`).

The pin is built by **cpf-data360-sync**, which already parses `indicator_id`
from the YAML and validates it (`cpf_sync/indicator_yaml.py:50`, in
`_REQUIRED_KEYS`) — but routes it only into `fetch_specs` for the Data360 HTTP
call (`indicator_yaml.py:129-133`). It is dropped from both `metadata` and
`records`.

Decision taken: `indicator_id` is added to **`indicator_metadata` only**, not to
the sync job's `records`. Because `/indicators` serves `records`, cpf-api must
therefore project the field from `_indicator_metadata` onto the records it
returns. **This is a two-repo change.**

## Dependency map

```
WB-DECIS/cpf-indicator-selection          indicator-selection.yaml
  (public; per-indicator: short_name, dataset_id, indicator_id,
   full_name, group, direction, label)
        │  fetched at run time over HTTPS (raw.githubusercontent.com)
        │  cpf_sync/indicator_yaml.py:33 RAW_URL — no committed copy
        ▼
WB-DECIS/cpf-data360-sync                 the only producer of the pins
  parse_indicator_selection() → IndicatorSelection
      .selection    ordered short_names
      .metadata     short_name -> {direction, sector, full_name,
                                   sub_category, label}      ← ADD indicator_id
      .fetch_specs  {short_name, dataset_id, indicator_id}   (Data360 call only)
      .records      /indicators payload rows                 ← leave unchanged
  build_snapshot_payload() (pipeline.py:208) intersects selection/records
  with indicators that actually returned data; metadata passes through whole
        │  write_snapshot() → 3 pins
        ▼
  pins board (folder locally / Posit Connect in prod)
      cpf_observations · cpf_country_reference · cpf_metadata
        │  read once at startup
        ▼
WB-DECIS/cpf-api                          read-only consumer
  read_snapshot() → Snapshot (pin_store.py:78)
  main.py:43-48 binds _data/_ref/_indicators/_indicator_metadata/_indicator_records
  GET /indicators returns _indicator_records verbatim
```

**The two repos share no code at runtime — only this data contract.** They
deploy independently, which is why the cpf-api side must tolerate a pin
published before the sync change (see the `.get()` note below).

Third consumer to check during the dependency review: **WB-DECIS/cpf-report**
also reads these pins or this API; it was not examined for this plan.

## Part 1 — cpf-data360-sync (upstream, do first)

Branch `feat/indicator-id-in-metadata` off `main`; push and open a PR against
`main`. No designated branch existed for that repo.

**`cpf_sync/indicator_yaml.py`**
- `metadata[short] = {...}` (lines 122-128): add
  `"indicator_id": entry["indicator_id"]`. No new validation needed —
  `_REQUIRED_KEYS` (line 50) already makes the loader raise on a YAML entry
  missing it.
- Line 60: update the `metadata` field comment on `IndicatorSelection`.
- Leave `records.append({...})` (lines 134-141) **unchanged**.

**`tests/test_indicator_yaml.py`**
- `test_metadata_shape_matches_build_indicator_metadata` (lines 44-53) asserts
  `meta == {...}` exactly — **it will fail** unless `indicator_id` is added to
  the expected dict (`"WB_WDI_AG_YLD_CREL_KG"`, per
  `tests/fixtures/enriched_planet.yaml:7`).
- `test_records_have_indicator_endpoint_keys` (lines 75-80) asserts the exact
  record key set and must stay green — records are deliberately untouched.

**`README.md`** (lines 22-28, "The pin contract") — note that
`indicator_metadata` values carry `indicator_id`.

Verified unaffected: `pipeline.assemble_data` reads only `sector` / `full_name`
off metadata (lines 191-197); `build_snapshot_payload` passes `sel.metadata`
through whole (line 214); `cpf-data360-sync.qmd:121` only groups `sel.records`
by sector.

## Part 2 — cpf-api (branch `data360-backend-refactor`)

**`main.py`**
- Line 48 — replace the straight assignment with a projection:

```python
_indicator_records = [
    {**rec, "indicator_id": _indicator_metadata.get(rec["short_name"], {}).get("indicator_id")}
    for rec in _snapshot.records
]
```

  `_indicator_metadata` is bound on line 47, so ordering is fine. The `.get()`
  chaining is deliberate: the repos deploy independently, so a pin published
  *before* the sync PR merges must degrade to `null` rather than raise
  `KeyError` at startup. This preserves the sync job's filtering and the
  existing key order, appending `indicator_id`.
- Lines 120-125 — update the `/indicators` docstring.

**`tests/test_main.py`**
- `main_module` fixture (lines 25-42): add `"indicator_id"` to both entries of
  `indicator_metadata`. Leave the explicit key list that builds `records`
  (lines 38-42) alone, so the test mirrors production — where records arrive
  without the field.
- Add to `TestIndicatorsEndpoint`: every record carries the expected
  `indicator_id`; and metadata lacking the key yields `None`, not a startup
  error.

**Docs** — `README.md:101` (endpoint table) and the `CLAUDE.md` line describing
indicator metadata as `{short_name: {direction, sector, full_name,
sub_category, label}}`.

## Verification

Neither repo has a virtualenv and no deps are installed:

```bash
cd /path/to/cpf-data360-sync && uv venv && . .venv/bin/activate \
  && uv pip install -r requirements.txt -r requirements-dev.txt && pytest -q
cd /path/to/cpf-api && uv venv && . .venv/bin/activate \
  && uv pip install -r requirements.txt -r requirements-dev.txt && pytest -q
```

Targeted: `pytest tests/test_indicator_yaml.py -v` (sync) and
`pytest tests/test_main.py -v` (api).

**End-to-end, offline** (preferred — proves the pin→endpoint path with no
network): write a snapshot whose `indicator_metadata` carries `indicator_id` to
a temp `pins.board_folder`, then:

```bash
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=/tmp/pins uvicorn main:app --port 8000 &
curl -s localhost:8000/indicators | python -m json.tool | head -20
```

Expect `indicator_id` on every record. Re-run against a snapshot *without* the
field in metadata and confirm `null` plus a clean startup.

**End-to-end, live** (needs Data360 + FMR + GitHub raw through the proxy):

```bash
cd cpf-data360-sync
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=./data/pins CPF_MAX_INDICATORS=3 python -m cpf_sync.pipeline
cd cpf-api
CPF_PINS_BOARD=folder CPF_PINS_FOLDER=../cpf-data360-sync/data/pins uvicorn main:app --port 8000
```

## Sequencing

1. Merge the cpf-data360-sync PR.
2. The pins gain the field only once the scheduled Connect render of
   `cpf-data360-sync.qmd` reruns (or the pipeline is run manually).
3. cpf-api can ship in either order — it returns `null` until the republished
   pin carries the field.

## Noted, not in scope

`tests/fixtures/enriched_planet.yaml` in this repo is an orphan: no test
references it, since the YAML loader moved to cpf-data360-sync (which has its
own copy). Worth deleting in a separate cleanup.
