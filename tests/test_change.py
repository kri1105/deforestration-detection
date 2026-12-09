"""Milestone 4 correctness checks for pipeline.change (no network)."""
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile
from rasterio.warp import transform

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.change import (NOT_OBSERVED, OUTSIDE, POSSIBLE_GAIN, POSSIBLE_LOSS, STABLE_FOREST,  # noqa: E402
                             analysis_grid, classify, ha, summarize, to_csv, to_geotiff)

H = W = 60
INSIDE = np.ones((H, W), bool)
CLEAR = np.ones((H, W), bool)


def forest(v=1):
    return np.full((H, W), v, np.uint8)


def test_identical_masks_give_zero_loss():
    m = forest()
    m[:20] = 0
    s = summarize(classify(m, m.copy(), CLEAR, CLEAR, INSIDE, 1))
    assert s["possible_loss_ha"] == 0 and s["possible_gain_ha"] == 0


def test_100_pixel_clearing_is_one_hectare():
    a, b = forest(), forest()
    b[10:20, 10:20] = 0                                   # 10 × 10 px at 10 m
    s = summarize(classify(a, b, CLEAR, CLEAR, INSIDE, 1))
    assert s["possible_loss_ha"] == 1.0
    assert ha(100) == 1.0 and ha(100) / 100 == 0.01       # 1 ha = 0.01 km²
    assert s["loss_patches"] == 1
    assert abs(s["loss_pct_of_baseline_forest_in_comparable_area"] - 100 / (H * W) * 100) < 1e-9


def test_cloud_is_not_observed_not_loss():
    a, b = forest(), forest()
    b[0:15, 0:15] = 0                                     # looks like loss…
    cloud_b = CLEAR.copy()
    cloud_b[0:15, 0:15] = False                           # …but the later date is cloudy there
    cls = classify(a, b, CLEAR, cloud_b, INSIDE, 1)
    assert (cls[0:15, 0:15] == NOT_OBSERVED).all()
    s = summarize(cls)
    assert s["possible_loss_ha"] == 0 and s["not_observed_ha"] == ha(225)


def test_no_data_prediction_is_not_observed():
    a, b = forest(), forest()
    b[5:10, 5:10] = 255
    cls = classify(a, b, CLEAR, CLEAR, INSIDE, 1)
    assert (cls[5:10, 5:10] == NOT_OBSERVED).all()


def test_small_patches_are_folded_back():
    a, b = forest(), forest(0)
    b[:] = 1
    b[0:3, 0:3] = 0                                       # 9 px = 0.09 ha < 0.5 ha
    b[30:40, 30:40] = 0                                   # 100 px = 1 ha
    cls = classify(a, b, CLEAR, CLEAR, INSIDE, 50)
    assert (cls[0:3, 0:3] == STABLE_FOREST).all()
    assert (cls[30:40, 30:40] == POSSIBLE_LOSS).all()
    a2 = forest(0)
    a2[50:52, 50:52] = 0
    b2 = forest(0)
    b2[50:52, 50:52] = 1
    assert (classify(a2, b2, CLEAR, CLEAR, INSIDE, 50)[50:52, 50:52] != POSSIBLE_GAIN).all()


def test_outside_boundary_is_excluded():
    inside = INSIDE.copy()
    inside[:, :10] = False
    a, b = forest(), forest(0)
    cls = classify(a, b, CLEAR, CLEAR, inside, 1)
    assert (cls[:, :10] == OUTSIDE).all()
    assert summarize(cls)["selected_ha"] == ha(H * 50)


def test_grid_and_geotiff_align_with_boundary():
    ring = [[-65.73, -9.22], [-65.67, -9.22], [-65.67, -9.28], [-65.73, -9.28], [-65.73, -9.22]]
    g = analysis_grid(ring)
    assert g.res == 10.0 and g.crs == "EPSG:32720"
    # every boundary vertex falls on/inside the grid extent
    xs, ys = transform("EPSG:4326", g.crs, [p[0] for p in ring], [p[1] for p in ring])
    left, bottom, right, top = g.bounds
    assert all(left <= x <= right for x in xs) and all(bottom <= y <= top for y in ys)
    # area from pixel count matches the geodesic polygon area within 1 %
    from ui.geo import polygon_area_km2
    assert abs(ha(int(g.inside.sum())) / 100 - polygon_area_km2(ring)) / polygon_area_km2(ring) < 0.01
    cls = np.where(g.inside, STABLE_FOREST, OUTSIDE).astype(np.uint8)
    cls[g.inside & (np.arange(g.width)[None, :] < 50)] = POSSIBLE_LOSS
    res = {"grid": g, "classes": cls, "dates": {"baseline": "2018-06-18", "later": "2026-11-23"},
           "scenes": {"baseline": ["A"], "later": ["B"]}, "settings": {"min_patch_ha": 0.5},
           "stats": summarize(cls)}
    with MemoryFile(to_geotiff(res)) as mem, mem.open() as src:
        assert src.crs.to_string() == g.crs and src.transform == g.transform
        assert src.nodata == OUTSIDE and (src.read(1) == cls).all()
        assert src.tags()["later"] == "2026-11-23"
    assert b"possible_loss_ha" in to_csv(res, "test", ring)
