"""Build the labelled forest dataset from Sentinel-2 L2A + ESA WorldCover 2021.

    python -m tools.build_dataset                 # all regions (resumable)
    python -m tools.build_dataset --only tai_ci   # one region

Writes data/regions/<name>.npz with
    refl   int16 [4, H, W]  scaled reflectance (pipeline.s2), NODATA_SCALED where invalid
    label  uint8 [H, W]     1 forest · 0 not forest · 255 ignore (cloud, shadow, no data)
and, for TEST regions only, evaluation extras:
    unchanged_refl / unchanged_clear  a second clear 2021 date (≥ 14 days apart)
    y0_refl/y0_clear/y0_trees, y1_*   a 2018 and a 2023 date with Impact Observatory
                                      annual land cover "Trees" for the same years
plus data/regions/<name>.json with provenance (scene IDs, dates, processing baselines).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
from affine import Affine
from rasterio.enums import Resampling
from rasterio.warp import transform, transform_bounds

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.imagery import Grid, _read_into_grid, search_items, stac_search  # noqa: E402
from pipeline.s2 import NODATA_SCALED, read_clear_mask, read_scaled_reflectance  # noqa: E402
from tools.regions import FOREST_CLASSES, IGNORE, LABEL_YEARS, REGIONS, WINDOW_PX  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "regions"
MIN_CLEAR = 0.80
MIN_VALID = 0.98
CHANGE_YEARS = (2018, 2023)
IO_TREES = 2


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def grid_at(lon, lat, epsg, size_px=WINDOW_PX, res=10.0) -> Grid:
    crs = f"EPSG:{epsg}"
    xs, ys = transform("EPSG:4326", crs, [lon], [lat])
    half = size_px * res / 2
    left = round((xs[0] - half) / res) * res
    top = round((ys[0] + half) / res) * res
    return Grid(crs, Affine(res, 0, left, 0, -res, top), size_px, size_px, res,
                np.ones((size_px, size_px), bool))


def box(lon, lat, d=0.07):
    return [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]


def clear_scene(lon, lat, year, grid=None, exclude=(), min_gap_from=None):
    """Clearest scene of `year` fully covering the window. Returns (item, grid, refl, clear)."""
    items = search_items(box(lon, lat), date(year, 1, 1), date(year, 12, 31), 25,
                         "properties.eo:cloud_cover", "asc", 20)
    for it in items:
        if it["id"] in exclude or len(it["bands"]) < 4:
            continue
        if min_gap_from and abs((date.fromisoformat(it["date"]) - min_gap_from).days) < 14:
            continue
        g = grid or grid_at(lon, lat, it["epsg"])
        clear = read_clear_mask(it, g)
        if clear.mean() < MIN_CLEAR:
            continue
        refl = read_scaled_reflectance(it, g)
        if (refl != NODATA_SCALED).all(0).mean() < MIN_VALID:
            continue
        return it, g, refl, clear
    return None


def read_landcover(collection, year, grid: Grid, asset) -> np.ndarray:
    bounds = transform_bounds(grid.crs, "EPSG:4326", *grid.bounds, densify_pts=21)
    w, s, e, n = bounds
    feats = stac_search({"collections": [collection],
                         "bbox": [w, s, e, n],
                         "datetime": f"{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z", "limit": 10})
    out = np.zeros((grid.height, grid.width), np.uint8)
    for f in feats:
        part = _read_into_grid(f["assets"][asset]["href"], grid, [1], Resampling.nearest,
                               collection=collection)[0]
        empty = out == 0
        out[empty] = part[empty]
    return out


def meta_of(it):
    return {"id": it["id"], "date": it["date"], "platform": it["platform"],
            "baseline": it["baseline"], "epsg": it["epsg"], "scene_cloud": it["cloud"]}


def build_region(name, lon, lat, split, force=False):
    npz, js = OUT / f"{name}.npz", OUT / f"{name}.json"
    if js.exists() and not force and json.loads(js.read_text()).get("status") == "ok":
        return json.loads(js.read_text())
    t0 = time.time()
    # Image and label years must match: WorldCover exists for 2021 (v200) and 2020 (v100).
    found, label_year = None, None
    for year in LABEL_YEARS:
        found = clear_scene(lon, lat, year)
        if found:
            label_year = year
            break
    if not found:
        meta = {"name": name, "split": split, "status": "skipped",
                "reason": f"no scene ≥{MIN_CLEAR:.0%} clear covering the window in {LABEL_YEARS}"}
        js.write_text(json.dumps(meta, indent=2))
        log(f"SKIP {name}: {meta['reason']}")
        return meta
    it, grid, refl, clear = found
    wc = read_landcover("esa-worldcover", label_year, grid, "map")
    valid = (refl != NODATA_SCALED).all(0)
    label = np.where(np.isin(wc, FOREST_CLASSES), 1, 0).astype(np.uint8)
    label[(wc == 0) | ~clear | ~valid] = IGNORE
    arrays = {"refl": refl, "label": label}
    meta = {"name": name, "split": split, "status": "ok", "lon": lon, "lat": lat,
            "crs": grid.crs, "transform": list(grid.transform)[:6], "size": WINDOW_PX,
            "scene": meta_of(it), "label_year": label_year,
            "label_source": f"ESA WorldCover {label_year} {'v200' if label_year == 2021 else 'v100'}",
            "forest_frac": float((label == 1).sum() / max(1, (label != IGNORE).sum())),
            "ignore_frac": float((label == IGNORE).mean())}

    if split == "test":
        extra = {}
        u = clear_scene(lon, lat, label_year, grid=grid, exclude={it["id"]},
                        min_gap_from=date.fromisoformat(it["date"]))
        if u:
            arrays.update(unchanged_refl=u[2], unchanged_clear=u[3])
            extra["unchanged"] = meta_of(u[0])
        for tag, year in zip(("y0", "y1"), CHANGE_YEARS):
            c = clear_scene(lon, lat, year, grid=grid)
            if not c:
                continue
            trees = read_landcover("io-lulc-annual-v02", year, grid, "data")
            arrays.update({f"{tag}_refl": c[2], f"{tag}_clear": c[3],
                           f"{tag}_trees": np.where(trees == 0, IGNORE, trees == IO_TREES).astype(np.uint8)})
            extra[tag] = {**meta_of(c[0]), "year": year, "reference": f"Impact Observatory LULC {year} (Trees)"}
        meta["eval"] = extra

    np.savez_compressed(npz, **arrays)
    js.write_text(json.dumps(meta, indent=2))
    log(f"OK   {name:20} {split:5} {it['date']} forest {meta['forest_frac']:.0%} "
        f"ignore {meta['ignore_frac']:.0%} extras {sorted(meta.get('eval', {}))} ({time.time() - t0:.0f}s)")
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    regions = [r for r in REGIONS if not a.only or r[0] in a.only]
    log(f"building {len(regions)} regions → {OUT}")

    def run(r):
        try:
            return build_region(*r, force=a.force)
        except Exception as e:   # noqa: BLE001 — one bad region must not stop the rest
            log(f"FAIL {r[0]}: {type(e).__name__}: {e}")
            return {"name": r[0], "split": r[3], "status": "failed", "reason": str(e)}

    with ThreadPoolExecutor(a.workers) as ex:
        metas = list(ex.map(run, regions))
    summary = {s: sum(1 for m in metas if m.get("split") == s and m.get("status") == "ok")
               for s in ("train", "val", "test")}
    log(f"done: {summary}; skipped/failed: {[m['name'] for m in metas if m.get('status') != 'ok']}")


if __name__ == "__main__":
    main()
