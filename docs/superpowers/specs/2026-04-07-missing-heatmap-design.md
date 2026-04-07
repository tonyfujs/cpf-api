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
    indicator_short: str,
) -> bytes:
    """Return PNG bytes of a country×year data-availability heatmap."""
```

### Behaviour

1. **Filter** `data` to rows where `indicator_short == indicator_short`.
2. **Validate**: if the filtered DataFrame is empty, raise
   `ValueError(f"Indicator '{indicator_short}' has no observations")`.
   The endpoint maps this to HTTP 404.
3. **Year axis**: a contiguous integer range
   `range(filtered.year.min(), filtered.year.max() + 1)`. Years with no
   observations *anywhere* in the indicator's data still appear as
   columns of grey.
4. **Country axis**: every row of `ref`, sorted by `region` then
   `country_name`. Countries with zero observations for the indicator
   still appear as all-grey rows. A parallel list of `(region_label,
   start_index, end_index)` tuples is built for region grouping.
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
   - Y-ticks: country names, font size scaled to fit (~6pt).
   - Region grouping: `ax.axhline(y=boundary - 0.5, color="black", lw=0.5)`
     between region blocks; region label drawn in the left margin via
     `ax.text(-0.5, midpoint, region_label, ha="right", va="center")`.
   - Title: `f"Data availability — {indicator_short}"`.
   - Figure size: `figsize=(max(8, n_years * 0.15), max(10, n_countries * 0.12))`.
7. **Serialise**: `fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)`
   into a `BytesIO`, `plt.close(fig)`, return `buf.getvalue()`.

### Purity guarantees

- No reads from disk.
- No reads from module-level globals.
- `plt.close(fig)` is called on every code path (including the error
  path) to prevent figure leaks across requests.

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

No new dev dependencies. `matplotlib` defaults to the `Agg` backend
under server processes; `viz.py` will explicitly call
`matplotlib.use("Agg")` at import time as a safety net.

## Testing

### `tests/test_viz.py` (new)

Pure-function tests against `render_missing_heatmap` using the existing
synthetic fixtures from `conftest.py`:

| Test | Assertion |
|---|---|
| `test_render_returns_png_bytes` | Result is `bytes`, starts with `b"\x89PNG\r\n\x1a\n"` |
| `test_render_unknown_indicator_raises` | Indicator not present in `data` → `ValueError` with the indicator name in the message |
| `test_render_single_observation` | Fixture with one country/year having data renders without error |
| `test_render_all_missing_in_ref` | Reference countries that have zero observations for the indicator still produce a valid PNG (all-grey rows present) |
| `test_render_closes_figures` | Before/after `plt.get_fignums()` is unchanged (no leaked figures) |

### `tests/test_main.py` (additions)

| Test | Assertion |
|---|---|
| `test_missing_heatmap_returns_png` | `GET /missing-heatmap?indicator=<known>` → 200, `content-type: image/png`, body starts with PNG signature |
| `test_missing_heatmap_unknown_indicator` | Unknown indicator → 404 with descriptive detail |
| `test_missing_heatmap_no_observations` | Configured indicator that has zero rows in the patched `_data` → 404 |

The endpoint tests reuse the existing `client` fixture pattern with
`unittest.mock.patch` on `_data`, `_ref`, and `_indicators`.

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

## Out of scope

- Configurable colour scheme via query parameter.
- Returning the raw presence matrix as JSON.
- Supporting multiple indicators in one request.
- Persisting rendered images to disk or a CDN.

These can be added later without changing the function signature
(`render_missing_heatmap` would gain optional kwargs).
