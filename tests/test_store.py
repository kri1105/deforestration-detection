"""Milestone 5: saved forests and analyses reopen with the same dates and totals (no network)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.change import (OUTSIDE, POSSIBLE_LOSS, STABLE_FOREST, analysis_grid, ha,  # noqa: E402
                             loss_patches, summarize)
from pipeline.store import Store, analysis_id, boundary_version  # noqa: E402

RING = [[-65.73, -9.22], [-65.70, -9.22], [-65.70, -9.25], [-65.73, -9.25], [-65.73, -9.22]]


def fake_result():
    g = analysis_grid(RING)
    cls = np.where(g.inside, STABLE_FOREST, OUTSIDE).astype(np.uint8)
    r0, c0 = g.height // 2, g.width // 2
    cls[r0:r0 + 20, c0:c0 + 20] = POSSIBLE_LOSS          # 400 px = 4 ha
    cls[r0 + 40:r0 + 50, c0:c0 + 10] = POSSIBLE_LOSS     # 100 px = 1 ha
    return {"grid": g, "classes": cls, "stats": summarize(cls),
            "dates": {"baseline": "2018-06-18", "later": "2026-11-23"},
            "scenes": {"baseline": ["S2A_A"], "later": ["S2B_B", "S2B_C"]},
            "settings": {"min_patch_ha": 0.5, "threshold": 0.71, "model_version": "abc123def456",
                         "model_created": "2026-12-01", "model_validated": True, "analysed": "2026-12-09T00:00:00"}}


def obs(date, ids):
    return {"key": f"{date}·S2A", "date": date, "platform": "S2A", "ids": ids, "clear_frac": 0.9,
            "observed_frac": 1.0, "scene_cloud": float("nan"),
            "items": [{"id": i, "date": date, "bands": {"B04": "https://x/B04.tif"}, "cloud": float("nan")} for i in ids]}


def test_loss_patches_sorted_with_areas():
    fc = loss_patches(fake_result())
    areas = [f["properties"]["area_ha"] for f in fc["features"]]
    assert areas == [4.0, 1.0]
    p = fc["features"][0]["properties"]
    w, s, e, n = p["bbox"]
    assert p["rank"] == 1 and w <= p["lon"] <= e and s <= p["lat"] <= n
    assert fc["features"][0]["geometry"]["type"] == "MultiPolygon"


def test_save_and_reopen_gives_same_dates_and_totals(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("Test forest", RING, 2018)
    res = fake_result()
    rec = st.save_analysis(f, RING, res, obs("2018-06-18", ["S2A_A"]), obs("2026-11-23", ["S2B_B", "S2B_C"]),
                           view={"before": {"date": "2018-06-18"}})
    assert rec["id"] == analysis_id(RING, ["S2A_A"], ["S2B_C", "S2B_B"], "abc123def456", 0.5)

    # a fresh Store instance = a later session
    again = Store(tmp_path).load_analysis(f["id"], rec["id"])
    assert again["verified"]
    assert again["record"]["dates"] == res["dates"]
    assert again["record"]["scenes"] == res["scenes"]
    assert again["record"]["settings"]["threshold"] == 0.71
    assert again["record"]["settings"]["model_version"] == "abc123def456"
    assert again["record"]["ring"] == [[round(x, 6), round(y, 6)] for x, y in RING]
    assert again["recomputed"]["possible_loss_ha"] == ha(500) == 5.0
    assert (again["result"]["classes"] == res["classes"]).all()
    assert again["result"]["grid"].crs == res["grid"].crs
    assert again["result"]["grid"].transform == res["grid"].transform
    assert len(again["patches"]["features"]) == 2
    # scene items survive, so the analysis can be re-run later
    assert again["record"]["observations"]["later"]["items"][1]["id"] == "S2B_C"

    listed = Store(tmp_path).list_forests()
    assert [x["id"] for x in listed] == [f["id"]]
    assert listed[0]["analyses"][0]["stats"]["possible_loss_ha"] == 5.0
    assert listed[0]["latest_analysis"] == rec["id"]


def test_same_inputs_do_not_duplicate(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("F", RING, 2018)
    for _ in range(2):
        st.save_analysis(f, RING, fake_result(), obs("2018-06-18", ["A"]), obs("2026-11-23", ["B"]))
    assert len(st.list_analyses(f["id"])) == 1


def test_tampered_raster_is_not_verified(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("F", RING, 2018)
    rec = st.save_analysis(f, RING, fake_result(), obs("2018-06-18", ["A"]), obs("2026-11-23", ["B"]))
    import json
    p = st.analysis_path(f["id"], rec["id"])
    j = json.loads(p.read_text())
    j["stats"]["possible_loss_ha"] = 99.0
    p.write_text(json.dumps(j))
    assert not st.load_analysis(f["id"], rec["id"])["verified"]


def test_boundary_edit_keeps_forest_but_changes_version(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("F", RING, 2018)
    moved = [[x + 0.001, y] for x, y in RING]
    f2 = st.save_forest("F renamed", moved, 2019, fid=f["id"])
    assert f2["id"] == f["id"] and f2["boundary_version"] != f["boundary_version"]
    assert f2["boundary_version"] == boundary_version(moved)
    assert st.get_forest(f["id"])["name"] == "F renamed"
    st.delete_forest(f["id"])
    assert st.list_forests() == []


def test_unsafe_ids_rejected(tmp_path):
    st = Store(tmp_path)
    for bad in ("../x", "", "a/b"):
        assert st.get_forest(bad) is None
        try:
            st.delete_forest(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
