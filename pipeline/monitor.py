"""Scheduled monitoring of saved forests (Milestone 6).

For each opted-in forest, `check_forest` searches the catalog for new Sentinel-2
observations and compares the newest usable one with the forest's FIXED baseline. Every
result is *cumulative change since the baseline date*; results from different checks are
never added together.

monitor.json keeps three things separately:
  last_check          when the catalog was last checked and what happened
  latest_acquisition  the newest observation found (whether or not it was usable)
  last_usable         the newest analysis that was actually produced (date + totals)
plus a ledger of every (observation → job key) already handled, so work is never repeated:

  job key = pipeline.store.analysis_id(boundary, baseline scenes, later scenes, model, settings)

  analysed     an analysis exists for this key                     → never redone
  too_cloudy   shared clear view with the baseline below MIN_SHARED → recorded, never redone,
               and the previous usable result stays as it is (no misleading zero)
  failed       temporary error (catalog, network)                   → retried on later checks
  gave_up      failed MAX_ATTEMPTS times                            → not retried
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone

from pipeline.imagery import MIN_SHARED, CatalogUnavailable, make_grid, shared_clear
from pipeline.store import Store, analysis_id, boundary_version

LOOKBACK_DAYS = 120       # catalog window searched on each check
MAX_ATTEMPTS = 3
TRANSIENT = (CatalogUnavailable, OSError, TimeoutError, ConnectionError)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Real catalog + analyzer (tests substitute fakes with the same methods)
# ---------------------------------------------------------------------------
class PlanetaryComputerCatalog:
    def observations(self, ring, start: date, end: date) -> list[dict]:
        from pipeline.imagery import group_observations, search_items
        return group_observations(search_items(ring, start, end, 80, "properties.datetime", "desc", 24))

    def measure(self, observations: list[dict], grid) -> None:
        import rasterio
        from pipeline.imagery import measure_observations
        try:
            measure_observations(observations, grid)
        except rasterio.errors.RasterioIOError as e:
            raise CatalogUnavailable(f"Could not read Sentinel-2 data: {e}") from e

    def layers(self, obs: dict, grid) -> dict:
        """Map layers for the comparison view; tiles are optional (re-fetched on open)."""
        from pipeline.imagery import mask_overlay, tile_url
        try:
            tiles = [tile_url(it) for it in obs["items"]]
        except CatalogUnavailable:
            tiles = []
        return {"tiles": tiles, "clouds": mask_overlay(grid.inside & ~obs["clear"], grid)}


class ModelAnalyzer:
    """Runs pipeline.change.run_change with the current checkpoint (loaded on first use)."""

    def __init__(self, checkpoint, min_patch_ha: float = 0.5, device: str | None = None):
        from pipeline.store import checkpoint_version
        self.checkpoint, self.min_patch_ha, self.device = checkpoint, min_patch_ha, device
        self.version = checkpoint_version(checkpoint)
        self._model = None

    def __call__(self, ring, base: dict, later: dict) -> dict:
        from pipeline.change import run_change
        if self._model is None:
            from src.inference import ForestModel
            from src.training import pick_device
            self._model = ForestModel.load(self.checkpoint, device=self.device or pick_device())
        return run_change(ring, base, later, self._model, min_patch_ha=self.min_patch_ha,
                          model_version=self.version)


# ---------------------------------------------------------------------------
# One check of one forest
# ---------------------------------------------------------------------------
def _side(o: dict, layers: dict) -> dict:
    return {"date": o["date"], "platform": o["platform"], "clear": f"{o['clear_frac']:.0%}",
            "tiles_label": ", ".join(it.get("mgrs", "") for it in o["items"]),
            "tiles": layers.get("tiles", []), "clouds": layers.get("clouds")}


def check_forest(store: Store, fid: str, catalog, analyzer, today: date | None = None,
                 lookback_days: int = LOOKBACK_DAYS) -> dict:
    """Check one forest once. Returns {"status", "message", ...}; also written to monitor.json."""
    today = today or datetime.now(timezone.utc).date()
    forest = store.get_forest(fid)
    mon = (forest or {}).get("monitor") or {}
    if not forest or not mon.get("enabled"):
        return {"status": "disabled", "message": "Monitoring is off for this forest."}
    with store.lock(fid) as got:
        if not got:
            return {"status": "busy", "message": "Another check of this forest is running."}
        return _check_locked(store, forest, catalog, analyzer, today, lookback_days)


def _check_locked(store, forest, catalog, analyzer, today, lookback_days) -> dict:
    fid, ring, base = forest["id"], forest["ring"], forest["monitor"]["baseline"]
    bver = boundary_version(ring)
    state = store.monitor_state(fid)
    ledger = state.setdefault("passes", {})
    t0 = time.time()

    def finish(status, message, **extra):
        state["last_check"] = {"at": _now(), "status": status, "message": message, **extra}
        store.save_monitor_state(fid, state)
        store.log_usage("monitor_check", forest_id=fid, status=status, seconds=round(time.time() - t0, 1),
                        **{k: v for k, v in extra.items() if k in ("analysis_id", "later_date")})
        return dict(state["last_check"])

    # The last usable result only counts for the current boundary (an edited boundary starts over).
    last = state.get("last_usable")
    last_date = last["later_date"] if last and last.get("boundary_version") == bver else base["date"]

    try:
        obs = catalog.observations(ring, max(date.fromisoformat(base["date"]) + timedelta(days=1),
                                             today - timedelta(days=lookback_days)), today)
    except TRANSIENT as e:
        return finish("error", f"Catalog unavailable: {e}")
    obs = [o for o in obs if o["date"] > base["date"]]
    if obs:
        newest = max(obs, key=lambda o: o["date"])
        state["latest_acquisition"] = {"date": newest["date"], "platform": newest["platform"],
                                       "ids": newest["ids"], "found": _now()}

    def key(o):
        return analysis_id(ring, base["ids"], o["ids"], analyzer.version, analyzer.min_patch_ha)

    todo = []
    for o in sorted((o for o in obs if o["date"] > last_date), key=lambda o: o["date"], reverse=True):
        k = key(o)
        rec = ledger.get(k)
        if store.has_analysis(fid, k):                     # done before (maybe by hand, or a crash
            if not rec or rec.get("status") != "analysed":  # after saving): adopt, never redo
                ledger[k] = {"status": "analysed", "date": o["date"], "ids": o["ids"], "analysis_id": k,
                             "updated": _now()}
                _set_last_usable(state, store, fid, k, o, bver)
            break                                           # an analysis at least this new exists
        if rec and (rec["status"] in ("too_cloudy", "gave_up", "analysed")):
            continue
        todo.append((o, k))

    if not todo:
        if not obs:
            return finish("no_new_scenes", f"No observations after {base['date']} in the last {lookback_days} days.")
        return finish("up_to_date", "No new observations since the last check.")

    grid = make_grid(ring)
    base_m = dict(base)
    try:
        catalog.measure([base_m] + [o for o, _ in todo], grid)
    except TRANSIENT as e:
        return finish("error", f"Could not measure clear coverage: {e}")

    cloudy = []
    for o, k in todo:                                      # newest first
        shared = shared_clear(base_m, o, grid)
        entry = {"date": o["date"], "platform": o["platform"], "ids": o["ids"], "shared": round(shared, 4),
                 "clear_frac": round(o["clear_frac"], 4), "updated": _now()}
        if shared < MIN_SHARED:
            ledger[k] = dict(entry, status="too_cloudy")
            cloudy.append(o["date"])
            continue
        attempts = ledger.get(k, {}).get("attempts", 0) + 1
        try:
            result = analyzer(ring, base, o)
            views = {"before": _side(base_m, catalog.layers(base_m, grid)), "after": _side(o, catalog.layers(o, grid))}
            rec = store.save_analysis(forest, ring, result, base, o, view=views, source="monitor")
        except TRANSIENT as e:
            ledger[k] = dict(entry, status="failed" if attempts < MAX_ATTEMPTS else "gave_up",
                             attempts=attempts, error=str(e)[:300])
            kept = _kept(state)
            return finish("failed", f"Analysis of {o['date']} failed (attempt {attempts}/{MAX_ATTEMPTS}): {e}. "
                                    + kept, later_date=o["date"])
        ledger[k] = dict(entry, status="analysed", attempts=attempts, analysis_id=rec["id"])
        _set_last_usable(state, store, fid, rec["id"], o, bver, rec["stats"])
        return finish("new_result", f"New result for {o['date']} (cumulative change since {base['date']}).",
                      analysis_id=rec["id"], later_date=o["date"])

    return finish("too_cloudy", f"New observation{'s' if len(cloudy) > 1 else ''} {', '.join(cloudy)} too cloudy "
                                f"(shared clear view < {MIN_SHARED:.0%}). " + _kept(state))


def _kept(state) -> str:
    last = state.get("last_usable")
    return (f"Keeping the last usable result from {last['later_date']}." if last
            else "No usable result yet.")


def _set_last_usable(state, store, fid, aid, o, bver, stats=None):
    if stats is None:
        try:
            stats = store.load_analysis(fid, aid)["record"]["stats"]
        except (OSError, ValueError, KeyError):
            stats = {}
    state["last_usable"] = {"analysis_id": aid, "later_date": o["date"], "boundary_version": bver,
                            "possible_loss_ha": stats.get("possible_loss_ha"),
                            "comparable_ha": stats.get("comparable_ha"), "at": _now()}


def run_schedule(store: Store, catalog, analyzer, today: date | None = None) -> list[dict]:
    """One pass over every opted-in forest."""
    out = []
    for f in store.monitored_forests():
        try:
            r = check_forest(store, f["id"], catalog, analyzer, today)
        except Exception as e:                      # noqa: BLE001 — one bad forest never stops the rest
            r = {"status": "error", "message": f"{type(e).__name__}: {e}"}
            store.log_usage("monitor_check", forest_id=f["id"], status="error", error=str(e)[:300])
        out.append(dict(r, forest_id=f["id"], forest_name=f["name"]))
    return out


def run_job(store: Store, job: dict, analyzer) -> str:
    """Run one queued interactive detection (from the app in background mode). Returns analysis id."""
    forest = store.get_forest(job["forest_id"])
    if forest is None:
        raise KeyError(f"Forest {job['forest_id']} no longer exists")
    t0 = time.time()
    result = analyzer(job["ring"], job["base"], job["later"])
    rec = store.save_analysis(forest, job["ring"], result, job["base"], job["later"], view=job.get("view"))
    store.log_usage("detection", forest_id=forest["id"], analysis_id=rec["id"], mode="worker",
                    seconds=round(time.time() - t0, 1), area_ha=rec["stats"]["selected_ha"])
    return rec["id"]
