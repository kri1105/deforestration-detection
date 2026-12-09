"""Milestone 6: scheduled monitoring — dedup, cloudy passes, retries, job queue (no network)."""
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.change import OUTSIDE, POSSIBLE_LOSS, STABLE_FOREST, analysis_grid, summarize  # noqa: E402
from pipeline.imagery import CatalogUnavailable  # noqa: E402
from pipeline.monitor import MAX_ATTEMPTS, check_forest, run_job, run_schedule  # noqa: E402
from pipeline.store import Store  # noqa: E402

RING = [[-65.73, -9.22], [-65.71, -9.22], [-65.71, -9.24], [-65.73, -9.24], [-65.73, -9.22]]
TODAY = date(2026, 12, 9)


def obs(d, clear=0.95, sat="S2A"):
    return {"key": f"{d}·{sat}", "date": d, "platform": sat, "ids": [f"{sat}_{d}_T20LKQ"],
            "items": [{"id": f"{sat}_{d}_T20LKQ", "date": d, "mgrs": "20LKQ"}],
            "scene_cloud": 10.0, "observed_frac": 1.0, "_clear": clear}


BASE = dict(obs("2018-06-18"), clear_frac=0.95)


class FakeCatalog:
    def __init__(self, observations):
        self.obs, self.searches, self.measured, self.down = list(observations), 0, [], False

    def observations(self, ring, start, end):
        self.searches += 1
        if self.down:
            raise CatalogUnavailable("HTTP 503")
        return [dict(o) for o in self.obs if start.isoformat() <= o["date"] <= end.isoformat()]

    def measure(self, observations, grid):
        for o in observations:
            self.measured.append(o["date"])
            frac = o.get("_clear", 0.95)
            m = np.zeros((grid.height, grid.width), bool)
            m[: int(round(grid.height * frac))] = True        # top `frac` of the forest is clear
            o["clear"] = m & grid.inside
            o["clear_frac"] = float(o["clear"].sum() / grid.inside.sum())

    def layers(self, o, grid):
        return {"tiles": [], "clouds": None}


class FakeAnalyzer:
    version, min_patch_ha = "fakemodel01", 0.5

    def __init__(self, fail_times=0):
        self.calls, self.fail_times = [], fail_times

    def __call__(self, ring, base, later):
        self.calls.append(later["date"])
        if len(self.calls) <= self.fail_times:
            raise CatalogUnavailable("read timed out")
        g = analysis_grid(ring)
        cls = np.where(g.inside, STABLE_FOREST, OUTSIDE).astype(np.uint8)
        n = 10 * len(self.calls)
        cls[100:100 + n, 100:110] = POSSIBLE_LOSS
        return {"grid": g, "classes": cls, "stats": summarize(cls),
                "dates": {"baseline": base["date"], "later": later["date"]},
                "scenes": {"baseline": base["ids"], "later": later["ids"]},
                "settings": {"min_patch_ha": 0.5, "threshold": 0.71, "model_version": self.version}}


@pytest.fixture
def setup(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("Monitored", RING, 2018)
    st.set_monitor(f["id"], True, baseline=BASE)
    return st, f["id"]


def test_two_runs_on_same_catalog_do_no_duplicate_work(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer()
    r1 = check_forest(st, fid, cat, an, TODAY)
    measured_after_first = len(cat.measured)
    r2 = check_forest(st, fid, cat, an, TODAY)
    assert r1["status"] == "new_result" and r2["status"] == "up_to_date"
    assert an.calls == ["2026-11-23"]                        # one analysis, never redone
    assert len(cat.measured) == measured_after_first         # second run measured nothing
    assert len(st.list_analyses(fid)) == 1


def test_new_usable_scene_creates_exactly_one_analysis(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer()
    check_forest(st, fid, cat, an, TODAY)
    cat.obs += [obs("2026-12-03"), obs("2026-12-08")]        # two new usable passes arrive
    r = check_forest(st, fid, cat, an, TODAY)
    assert r["status"] == "new_result" and r["later_date"] == "2026-12-08"
    assert an.calls == ["2026-11-23", "2026-12-08"]           # newest usable only
    assert len(st.list_analyses(fid)) == 2
    s = st.monitor_state(fid)
    assert s["last_usable"]["later_date"] == "2026-12-08"
    # every monitoring result is cumulative change since the SAME fixed baseline
    for a in st.list_analyses(fid):
        assert a["dates"]["baseline"] == "2018-06-18" and a["source"] == "monitor"


def test_cloudy_scene_does_not_overwrite_last_valid_result(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer()
    check_forest(st, fid, cat, an, TODAY)
    before = st.monitor_state(fid)["last_usable"]
    cat.obs.append(obs("2026-12-08", clear=0.2))             # new pass, mostly cloud
    r = check_forest(st, fid, cat, an, TODAY)
    s = st.monitor_state(fid)
    assert r["status"] == "too_cloudy" and "Keeping the last usable result from 2026-11-23" in r["message"]
    assert s["last_usable"] == before                         # unchanged — no misleading zero
    assert s["latest_acquisition"]["date"] == "2026-12-08"    # tracked separately
    assert any(p["status"] == "too_cloudy" and p["date"] == "2026-12-08" for p in s["passes"].values())
    assert an.calls == ["2026-11-23"] and len(st.list_analyses(fid)) == 1
    n = len(cat.measured)
    assert check_forest(st, fid, cat, an, TODAY)["status"] == "up_to_date"
    assert len(cat.measured) == n                             # the cloudy pass is not re-measured


def test_older_usable_scene_used_when_newest_is_cloudy(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23"), obs("2026-12-08", clear=0.1)]), FakeAnalyzer()
    r = check_forest(st, fid, cat, an, TODAY)
    assert r["status"] == "new_result" and r["later_date"] == "2026-11-23"
    assert st.monitor_state(fid)["latest_acquisition"]["date"] == "2026-12-08"


def test_temporary_failure_is_retried_without_duplicates(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer(fail_times=1)
    r1 = check_forest(st, fid, cat, an, TODAY)
    assert r1["status"] == "failed" and "attempt 1/3" in r1["message"]
    assert st.list_analyses(fid) == []
    r2 = check_forest(st, fid, cat, an, TODAY)
    assert r2["status"] == "new_result"
    r3 = check_forest(st, fid, cat, an, TODAY)
    assert r3["status"] == "up_to_date"
    assert len(st.list_analyses(fid)) == 1 and an.calls == ["2026-11-23"] * 2


def test_gives_up_after_max_attempts(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer(fail_times=99)
    for _ in range(MAX_ATTEMPTS + 2):
        check_forest(st, fid, cat, an, TODAY)
    assert len(an.calls) == MAX_ATTEMPTS
    assert any(p["status"] == "gave_up" for p in st.monitor_state(fid)["passes"].values())


def test_catalog_outage_is_recorded_and_keeps_result(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer()
    check_forest(st, fid, cat, an, TODAY)
    cat.down = True
    r = check_forest(st, fid, cat, an, TODAY)
    s = st.monitor_state(fid)
    assert r["status"] == "error" and s["last_check"]["status"] == "error"
    assert s["last_usable"]["later_date"] == "2026-11-23"


def test_existing_manual_analysis_is_adopted_not_redone(setup):
    st, fid = setup
    an = FakeAnalyzer()
    later = dict(obs("2026-11-23"), clear_frac=0.9)
    res = an(RING, BASE, later)
    st.save_analysis(st.get_forest(fid), RING, res, BASE, later)   # e.g. a crash after saving
    an.calls.clear()
    r = check_forest(st, fid, FakeCatalog([obs("2026-11-23")]), an, TODAY)
    assert r["status"] == "up_to_date" and an.calls == []
    assert st.monitor_state(fid)["last_usable"]["later_date"] == "2026-11-23"


def test_disabled_busy_and_schedule(setup):
    st, fid = setup
    cat, an = FakeCatalog([obs("2026-11-23")]), FakeAnalyzer()
    with st.lock(fid) as got:
        assert got
        # a second, separate lock holder (another process) is refused
        import fcntl
        with open(st.forests_dir / fid / "monitor.lock", "a+") as fh:
            with pytest.raises(OSError):
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    out = run_schedule(st, cat, an, TODAY)
    assert [o["status"] for o in out] == ["new_result"]
    st.set_monitor(fid, False)
    assert run_schedule(st, cat, an, TODAY) == []
    assert check_forest(st, fid, cat, an, TODAY)["status"] == "disabled"
    assert {u["event"] for u in st.usage()} == {"monitor_check"}


def test_job_queue_is_idempotent_and_claimed_once(tmp_path):
    st = Store(tmp_path)
    f = st.save_forest("Q", RING, 2018)
    later = dict(obs("2026-11-23"), clear_frac=0.9)
    job = {"forest_id": f["id"], "ring": RING, "base": BASE, "later": later, "view": {}}
    assert st.enqueue_job("abc123", job) and not st.enqueue_job("abc123", job)
    assert st.job_status("abc123")["state"] == "pending"
    j = st.claim_job()
    assert j["id"] == "abc123" and st.claim_job() is None
    assert st.job_status("abc123")["state"] == "running"
    st.finish_job("abc123", error="boom")
    assert st.job_status("abc123")["state"] == "failed"
    assert st.enqueue_job("abc123", job)                     # retry after failure
    j = st.claim_job()
    aid = run_job(st, j, FakeAnalyzer())
    st.finish_job(j["id"])
    assert st.has_analysis(f["id"], aid) and st.job_status("abc123") is None
    assert not st.enqueue_job(aid, job)                      # analysis exists → nothing to do
