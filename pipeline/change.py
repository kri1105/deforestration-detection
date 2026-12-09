"""Forest change between two dated Sentinel-2 observations of one forest boundary.

Both dates are read onto ONE 10 m grid in the forest's UTM zone (pipeline.imagery
.make_grid), so pixel (r, c) is the same ground on both dates and every pixel is
exactly 10 m × 10 m = 100 m²: 100 pixels = 1 ha = 0.01 km².

Each pixel inside the boundary gets one class:
  NOT_OBSERVED       cloud / shadow / no data on either date (never counted as non-forest)
  STABLE_FOREST      forest on both dates
  POSSIBLE_LOSS      forest → not forest
  POSSIBLE_GAIN      not forest → forest
  STABLE_NONFOREST   not forest on both dates
Loss and gain patches smaller than the minimum patch are treated as noise and folded
back into the stable class of the baseline date. Results are *possible* change: imagery
alone does not establish cause.
"""
from __future__ import annotations

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np
from rasterio.io import MemoryFile
from scipy import ndimage

from pipeline.imagery import Grid, make_grid, mask_overlay
from pipeline.s2 import NODATA_SCALED, read_clear_mask, read_scaled_reflectance

ANALYSIS_RES_M = 10.0
OUTSIDE, NOT_OBSERVED, STABLE_FOREST, POSSIBLE_LOSS, POSSIBLE_GAIN, STABLE_NONFOREST = 255, 0, 1, 2, 3, 4
CLASS_NAMES = {NOT_OBSERVED: "not observed", STABLE_FOREST: "stable forest", POSSIBLE_LOSS: "possible loss",
               POSSIBLE_GAIN: "possible gain", STABLE_NONFOREST: "stable non-forest"}
COLORS = {NOT_OBSERVED: (148, 163, 184), STABLE_FOREST: (22, 101, 52), POSSIBLE_LOSS: (255, 106, 43),
          POSSIBLE_GAIN: (56, 189, 248), STABLE_NONFOREST: (120, 113, 108)}


def ha(pixels: int, res: float = ANALYSIS_RES_M) -> float:
    return float(pixels) * res * res / 10_000.0


def analysis_grid(ring) -> Grid:
    return make_grid(ring, res=ANALYSIS_RES_M)


def observation_inputs(obs: dict, grid: Grid):
    """Mosaic all tiles of one observation: per pixel, prefer a tile that sees it clearly."""
    refl = np.full((4, grid.height, grid.width), NODATA_SCALED, np.int16)
    clear = np.zeros((grid.height, grid.width), bool)
    with ThreadPoolExecutor(2 * len(obs["items"])) as ex:   # all tiles' bands + SCL at once
        refls = [ex.submit(read_scaled_reflectance, it, grid) for it in obs["items"]]
        clears = [ex.submit(read_clear_mask, it, grid) for it in obs["items"]]
        reads = [(fr.result(), fc.result()) for fr, fc in zip(refls, clears)]
    for r, c in reads:
        c = c & (r != NODATA_SCALED).all(0)
        take = c & ~clear                                    # first clear view wins
        fill = (refl == NODATA_SCALED).all(0) & (r != NODATA_SCALED).all(0) & ~take
        refl[:, take | fill] = r[:, take | fill]
        clear |= c
    return refl, clear


def classify(forest_a, forest_b, clear_a, clear_b, inside, min_patch_px):
    """Pure function on aligned uint8 masks (1 forest, 0 not, 255 no data) → class raster."""
    comparable = inside & clear_a & clear_b & (forest_a != 255) & (forest_b != 255)
    fa, fb = comparable & (forest_a == 1), comparable & (forest_b == 1)
    cls = np.full(inside.shape, OUTSIDE, np.uint8)
    cls[inside] = NOT_OBSERVED
    cls[fa & fb] = STABLE_FOREST
    cls[comparable & ~fa & ~fb] = STABLE_NONFOREST
    loss, gain = fa & ~fb, ~fa & fb & comparable
    struct = np.ones((3, 3), bool)                           # 8-connected patches
    for mask, keep_cls, fold_cls in ((loss, POSSIBLE_LOSS, STABLE_FOREST), (gain, POSSIBLE_GAIN, STABLE_NONFOREST)):
        lab, n = ndimage.label(mask, structure=struct)
        if n:
            sizes = np.bincount(lab.ravel())
            big = sizes >= min_patch_px
            big[0] = False
            kept = big[lab]
            cls[kept] = keep_cls
            cls[mask & ~kept] = fold_cls
    return cls


def summarize(cls: np.ndarray, res: float = ANALYSIS_RES_M) -> dict:
    count = {k: int((cls == k).sum()) for k in CLASS_NAMES}
    inside = sum(count.values())
    comparable = inside - count[NOT_OBSERVED]
    base_forest = count[STABLE_FOREST] + count[POSSIBLE_LOSS]
    later_forest = count[STABLE_FOREST] + count[POSSIBLE_GAIN]
    loss_patches = ndimage.label(cls == POSSIBLE_LOSS, structure=np.ones((3, 3), bool))[1]
    return {
        "selected_ha": ha(inside, res),
        "comparable_ha": ha(comparable, res),
        "not_observed_ha": ha(count[NOT_OBSERVED], res),
        "baseline_forest_ha": ha(base_forest, res),
        "later_forest_ha": ha(later_forest, res),
        "possible_loss_ha": ha(count[POSSIBLE_LOSS], res),
        "possible_gain_ha": ha(count[POSSIBLE_GAIN], res),
        "stable_forest_ha": ha(count[STABLE_FOREST], res),
        "stable_nonforest_ha": ha(count[STABLE_NONFOREST], res),
        # Denominator named explicitly: baseline forest inside the comparable area.
        "loss_pct_of_baseline_forest_in_comparable_area": (count[POSSIBLE_LOSS] / base_forest * 100) if base_forest else None,
        "loss_patches": int(loss_patches),
        "pixel_size_m": res,
    }


def run_change(ring, base: dict, later: dict, model, min_patch_ha=0.5, progress=lambda msg, f: None,
               model_version: str | None = None) -> dict:
    grid = analysis_grid(ring)
    progress(f"Retrieving {base['date']} and {later['date']} imagery", 0.10)
    with ThreadPoolExecutor(2) as ex:
        fa, fb = ex.submit(observation_inputs, base, grid), ex.submit(observation_inputs, later, grid)
        (ra, ca), (rb, cb) = fa.result(), fb.result()
    progress("Predicting forest masks", 0.60)
    pa = model.predict_mask(ra)
    pb = model.predict_mask(rb)
    progress("Calculating statistics", 0.90)
    min_px = max(1, int(round(min_patch_ha * 10_000 / (grid.res * grid.res))))
    cls = classify(pa, pb, ca, cb, grid.inside, min_px)
    return {
        "grid": grid, "classes": cls, "stats": summarize(cls, grid.res),
        "settings": {"min_patch_ha": min_patch_ha, "threshold": model.threshold,
                     "model_version": model_version, "model_created": model.meta.get("created"),
                     "model_validated": bool(model.meta.get("evaluation", {}).get("validated")),
                     "analysed": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "dates": {"baseline": base["date"], "later": later["date"]},
        "scenes": {"baseline": base["ids"], "later": later["ids"]},
    }


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
def change_overlay(result) -> dict:
    """Loss (orange) and gain (blue) as a transparent PNG in EPSG:4326 for the map."""
    cls = result["classes"]
    loss = mask_overlay(cls == POSSIBLE_LOSS, result["grid"], rgba=(*COLORS[POSSIBLE_LOSS], 235))
    gain = mask_overlay(cls == POSSIBLE_GAIN, result["grid"], rgba=(*COLORS[POSSIBLE_GAIN], 220))
    return {"loss": loss, "gain": gain}


def loss_patches(result, max_features: int | None = None) -> dict:
    """Possible-loss patches as a GeoJSON FeatureCollection (EPSG:4326), largest first.

    Each feature: rank (1 = largest), area_ha, centroid lon/lat and bbox [w, s, e, n].
    Patches are 8-connected, exactly as counted by `summarize`."""
    from rasterio.features import shapes
    from rasterio.warp import transform as warp_xy, transform_bounds, transform_geom

    cls, g = result["classes"], result["grid"]
    lab, n = ndimage.label(cls == POSSIBLE_LOSS, structure=np.ones((3, 3), bool))
    fc = {"type": "FeatureCollection", "features": []}
    if not n:
        return fc
    sizes = np.bincount(lab.ravel())[1:]
    order = np.argsort(-sizes, kind="stable")[:max_features] + 1          # label ids, largest first
    rank = {int(lid): i + 1 for i, lid in enumerate(order)}
    polys: dict[int, list] = {}
    for geom, v in shapes(lab.astype(np.int32), mask=lab > 0, connectivity=8, transform=g.transform):
        if int(v) in rank:
            polys.setdefault(int(v), []).append(geom["coordinates"])
    centers = ndimage.center_of_mass(np.ones_like(lab), lab, [int(x) for x in order])
    boxes = ndimage.find_objects(lab)
    cx = [g.transform.c + (c + 0.5) * g.res for _, c in centers]
    cy = [g.transform.f - (r + 0.5) * g.res for r, _ in centers]
    lons, lats = warp_xy(g.crs, "EPSG:4326", cx, cy)
    for i, lid in enumerate(order):
        rs, cs = boxes[lid - 1]
        left, top = g.transform.c + cs.start * g.res, g.transform.f - rs.start * g.res
        right, bottom = g.transform.c + cs.stop * g.res, g.transform.f - rs.stop * g.res
        bbox = transform_bounds(g.crs, "EPSG:4326", left, bottom, right, top)
        geom = transform_geom(g.crs, "EPSG:4326", {"type": "MultiPolygon", "coordinates": polys[int(lid)]},
                              precision=6)
        fc["features"].append({"type": "Feature", "geometry": geom, "properties": {
            "rank": rank[int(lid)], "area_ha": round(ha(int(sizes[lid - 1]), g.res), 4),
            "lon": round(lons[i], 6), "lat": round(lats[i], 6), "bbox": [round(b, 6) for b in bbox]}})
    return fc


def to_geotiff(result) -> bytes:
    g = result["grid"]
    profile = {"driver": "GTiff", "dtype": "uint8", "count": 1, "width": g.width, "height": g.height,
               "crs": g.crs, "transform": g.transform, "nodata": OUTSIDE, "compress": "deflate"}
    with MemoryFile() as mem:
        with mem.open(**profile) as dst:
            dst.write_colormap(1, {k: (*v, 255) for k, v in COLORS.items()})   # before pixels: no GDAL warning
            dst.write(result["classes"], 1)
            dst.update_tags(1, **{f"class_{k}": v for k, v in CLASS_NAMES.items()}, outside=str(OUTSIDE))
            dst.update_tags(baseline=result["dates"]["baseline"], later=result["dates"]["later"],
                            baseline_scenes=",".join(result["scenes"]["baseline"]),
                            later_scenes=",".join(result["scenes"]["later"]),
                            **{k: str(v) for k, v in result["settings"].items()})
        return mem.read()


def to_csv(result, name: str, ring) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["field", "value"])
    w.writerow(["forest_name", name])
    w.writerow(["boundary_lonlat", ";".join(f"{x:.6f} {y:.6f}" for x, y in ring)])
    for k in ("baseline", "later"):
        w.writerow([f"{k}_date", result["dates"][k]])
        w.writerow([f"{k}_scenes", " ".join(result["scenes"][k])])
    for k, v in result["stats"].items():
        w.writerow([k, "" if v is None else (f"{v:.4f}" if isinstance(v, float) else v)])
    for k, v in result["settings"].items():
        w.writerow([k, v])
    w.writerow(["note", "Possible forest loss from imagery alone; cause is not established."])
    return buf.getvalue().encode()
