# Missing-data heatmap endpoint

**Date:** 2026-04-07
**Status:** Approved for implementation

## Goal

Add a quick visual diagnostic for assessing data coverage of a single
indicator across all reference countries and years. The result is a PNG
heatmap with countries on the y-axis (grouped by region), years on the
x-axis, blue squares where an observation exists, and grey squares where
the observation is missing.

## Non-goals

- Interactivity (zoom, hover, tooltips). The endpoint returns a static PNG.
- Multi-indicator views or comparisons across indicators.
- Client-side rendering. The image is rasterised on the server.
- Caching. Each request re-renders.

## Architecture

A new module `src/viz.py` holds a single pure function that takes the
existing in-memory DataFrames plus an indicator name and returns PNG
bytes. `main.py` adds a thin endpoint that calls it and returns
`Response(content=..., media_type="image/png")`.

This preserves the existing 3-layer separation:

- `viz.py` is pure (no FastAPI, no file I/O, no global state).
- `main.py` remains a thin HTTP wrapper.
- No changes to `data_inputs.py`, `utils.py`, or `analysis.py`.

```
src/
  viz.py        # NEW – pure rendering, returns PNG bytes
main.py         # +1 endpoint, +1 import
requirements.txt  # +matplotlib
```

## `src/viz.py`

```python
def render_missing_heatmap(
    data: pd.DataFrame,
    ref: pd.DataFrame,
    indicator: str,
) -> bytes:
    """Return PNG bytes of a country×year data-availability heatmap."""
```

The parameter is named `indicator` (not `indicator_short`) to avoid
shadowing the `indicator_short` column name inside the filter
expression.

### Schema notes

- `data` columns used: `indicator_short`, `country_code`, `year`. The
  `country` column on `data` is **not** used; country labels come from
  `ref["country_name"]`.
- `ref` columns used: `country_code`, `country_name`, `region_code`,
  `region`. Sort and group by `region_code` (compact 3-letter
  abbreviation, e.g. `LCN`); display the same `region_code` as the
  group label in the left margin so labels remain readable.
- The `indicator` query parameter is **case-sensitive** and must match
  the canonical `short_name` exactly. `load_raw_data()` already
  normalises `data["indicator_short"]` to canonical casing via
  `_INDICATOR_SHORT_CANONICAL`, and `_indicators` is built from the
  catalogue, so an exact-match check is sufficient.

### Behaviour

1. **Filter and clean**:
   `filtered = data[(data["indicator_short"] == indicator) & data["year"].notna()]`.
   Dropping NaN years up front guarantees the year axis is well-defined
   even though `load_raw_data()` coerces invalid years to NaN.
2. **Validate**: if `filtered` is empty *after* the NaN drop, raise
   `ValueError(f"Indicator '{indicator}' has no observations")`.
   The endpoint maps this to HTTP 404.
3. **Year axis**: a contiguous integer range
   `range(int(filtered.year.min()), int(filtered.year.max()) + 1)`.
   Years with no observations *anywhere* in the indicator's data still
   appear as columns of grey.
4. **Country axis**: every row of `ref`, sorted by `region_code` then
   `country_name`. Countries with zero observations for the indicator
   still appear as all-grey rows. A parallel list of
   `(region_code, start_index, end_index)` tuples is built for region
   grouping.
5. **Presence matrix**: a 2-D `numpy.ndarray` of shape
   `(n_countries, n_years)` and dtype `int8`. `1` where an observation
   exists, `0` where it does not. Build via:
   - pivot the filtered data to a wide `country_code × year` boolean
     frame,
   - reindex against the full country and year axes (fill `False`),
   - cast to int8.
6. **Render with matplotlib** (`Agg` backend, no GUI):
   - Two-colour `ListedColormap(["#cccccc", "#1f77b4"])` — grey for
     missing, blue for present.
   - `ax.imshow(matrix, aspect="auto", cmap=cmap, interpolation="nearest")`.
   - X-ticks: every 5 years, rotated 45°.
   - Y-ticks: country names from `ref["country_name"]`, font size
     scaled to fit (~6pt).
   - Region grouping: `ax.axhline(y=boundary - 0.5, color="black", lw=0.5)`
     between region blocks; `region_code` drawn in the left margin via
     `ax.text(-0.5, midpoint, region_code, ha="right", va="center")`.
   - Title: `f"Data availability — {indicator}"`.
   - Figure size: `figsize=(max(8, n_years * 0.15), max(10, n_countries * 0.12))`.
7. **Serialise**: `fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)`
   into a `BytesIO`, `plt.close(fig)` (in a `finally` block so it
   always runs), return `buf.getvalue()`.

### Purity guarantees

`render_missing_heatmap` *the function* is pure:

- No reads from disk.
- No reads from `main.py`'s module-level globals.
- `plt.close(fig)` is called on every code path (in a `finally` block)
  to prevent figure leaks across requests.

`viz.py` *the module* has one intentional, idempotent import-time side
effect: `matplotlib.use("Agg")` is called before `pyplot` is imported,
to guarantee the headless backend is selected even when uvicorn workers
were started without `MPLBACKEND` set.

## Endpoint in `main.py`

```python
from fastapi import Response
from src.viz import render_missing_heatmap

@app.get("/missing-heatmap")
def missing_heatmap(
    indicator: str = Query(
        ..., description="Indicator short name, e.g. 'cereal_yield'"
    ),
):
    if indicator not in _indicators:
        raise HTTPException(
            status_code=404,
            detail=f"Indicator '{indicator}' not found.",
        )
    try:
        png_bytes = render_missing_heatmap(_data, _ref, indicator)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Internal error: {exc}"
        ) from exc
    return Response(content=png_bytes, media_type="image/png")
```

The membership check uses `_indicators` (the YAML-driven selection),
which matches how the rest of the API defines "valid indicator". The
`ValueError` branch covers the secondary case where the indicator is
configured but happens to have zero observations in the loaded dataset.

## Dependencies

Add to `requirements.txt`:

```
matplotlib>=3.8
```

No additions to `requirements-dev.txt` — tests only inspect the PNG
header bytes and figure-leak counts, not pixel content. `matplotlib`
defaults to the `Agg` backend under server processes; `viz.py`
explicitly calls `matplotlib.use("Agg")` at import time as a safety
net.

## Testing

### Fixture additions to `tests/conftest.py`

The existing `sample_ref` and `analysis_ref` fixtures only define
`country_code, country_name, region, income_group` — they do **not**
include `region_code`, which `viz.py` uses for sorting and the left
margin label. Two changes are needed:

1. **Extend `sample_ref` and `analysis_ref`** to also carry a
   `region_code` column (e.g. `"R1"`, `"R2"`). This is backward
   compatible — no existing test asserts the column list.
2. **Add a new `viz_sample_ref` fixture** that includes one extra
   reference country (e.g. `"DDD"` / `"Delta"`) that is *not* present
   in `sample_data`. This exercises the "all-grey row" path in
   `test_render_all_missing_in_ref`.

### `tests/test_viz.py` (new)

Pure-function tests against `render_missing_heatmap` using the
extended synthetic fixtures from `conftest.py`:

| Test | Assertion |
|---|---|
| `test_render_returns_png_bytes` | Result is `bytes`, starts with `b"\x89PNG\r\n\x1a\n"` |
| `test_render_indicator_with_no_observations_raises` | Indicator with zero rows in `data` → `ValueError` with the indicator name in the message |
| `test_render_indicator_with_only_nan_years_raises` | Indicator whose only rows have NaN years → same `ValueError` (covered by the post-NaN-drop empty check) |
| `test_render_single_observation` | Fixture with one country/year having data renders without error |
| `test_render_all_missing_in_ref` | Reference countries that have zero observations for the indicator still produce a valid PNG (all-grey rows present) |
| `test_render_closes_figures` | `len(plt.get_fignums())` captured before and after a render call is unchanged (delta-based, not absolute) |

### `tests/test_main.py` (additions)

| Test | Assertion |
|---|---|
| `test_missing_heatmap_returns_png` | `GET /missing-heatmap?indicator=<known>` → 200, `content-type: image/png`, body starts with PNG signature |
| `test_missing_heatmap_unknown_indicator` | Unknown indicator → 404 with descriptive detail |
| `test_missing_heatmap_no_observations` | Configured indicator that has zero rows in the patched `_data` → 404 |

The endpoint tests reuse the existing `client` fixture pattern with
`unittest.mock.patch` on `_data`, `_ref`, and `_indicators`. For
`test_missing_heatmap_no_observations`, the override strategy is:
patch `_indicators` to include a placeholder name (e.g.
`"placeholder_ind"`) **and** patch `_data` to an empty DataFrame with
the canonical 9 columns from `load_raw_data()`. The endpoint passes
the `_indicators` membership check, calls `render_missing_heatmap`,
which raises `ValueError`, which is mapped to 404.

## Edge cases and decisions

1. **Indicator configured but absent from data → 404, not 500.** The
   `ValueError` from `render_missing_heatmap` is caught and remapped.
2. **Single year of data.** The year axis has length 1; `imshow` still
   renders a 1-column heatmap. No special-casing.
3. **Reference countries with zero data for the indicator.** These
   appear as all-grey rows by design — that's the diagnostic value.
4. **Figure leaks.** Every request creates a new `Figure`; `plt.close`
   is called unconditionally so long-running uvicorn processes do not
   accumulate memory.
5. **Concurrency.** matplotlib's `Agg` backend is not thread-safe across
   the *same* `Figure`, but each request creates its own figure, so
   concurrent requests are safe.
6. **NaN years in `data`.** `load_raw_data()` coerces invalid years to
   NaN; these rows are dropped in step 1 of the behaviour above so they
   never reach `min()`/`max()` on the year axis.

## Out of scope

- Configurable colour scheme via query parameter.
- Returning the raw presence matrix as JSON.
- Supporting multiple indicators in one request.
- Persisting rendered images to disk or a CDN.

These can be added later without changing the function signature
(`render_missing_heatmap` would gain optional kwargs).
