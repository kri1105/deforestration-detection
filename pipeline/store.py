"""Saved forests and analyses on local disk.

    workspace/forests/<forest_id>/forest.json                 name, boundary, baseline year,
                                                              monitoring opt-in + fixed baseline
    workspace/forests/<forest_id>/monitor.json                monitoring state (pipeline.monitor)
    workspace/forests/<forest_id>/analyses/<analysis_id>/
        change.tif        class raster (the source of truth for every total)
        patches.geojson   possible-loss patches, largest first
        analysis.json     boundary, dates, scene IDs, model version, threshold, settings,
                          totals, and what the comparison maps need to reopen

An analysis id is a hash of (boundary version, both scene-ID sets, model version, settings),
so the same inputs always map to the same analysis: re-running replaces it instead of
creating a duplicate. analysis.json is written last, so a half-written analysis is never
listed. On reopening, totals are recomputed from change.tif and checked against the saved
ones.

    workspace/jobs/{pending,running,failed}/<analysis_id>.json   background detection queue
    workspace/usage.jsonl                                         one line per run / check
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:                     # Windows: locks degrade to no-ops
    fcntl = None

import numpy as np
import rasterio

from pipeline.change import OUTSIDE, loss_patches, summarize, to_geotiff
from pipeline.imagery import Grid

FORMAT_VERSION = 1
DEFAULT_ROOT = Path(os.environ.get("FORESTWATCH_HOME")
                    or Path(__file__).resolve().parent.parent / "workspace")
OBS_FIELDS = ("key", "date", "platform", "ids", "items", "clear_frac", "observed_frac", "scene_cloud")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def norm_ring(ring) -> list:
    return [[round(float(x), 6), round(float(y), 6)] for x, y in ring]


def boundary_version(ring) -> str:
    return _sha(norm_ring(ring))[:12]


def checkpoint_version(path) -> str | None:
    """Content hash of a checkpoint file: identifies the exact weights + threshold."""
    path = Path(path)
    if not path.exists():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def analysis_id(ring, base_ids, later_ids, model_version, min_patch_ha) -> str:
    return _sha({"boundary": boundary_version(ring), "baseline": sorted(base_ids), "later": sorted(later_ids),
                 "model": model_version, "min_patch_ha": float(min_patch_ha)})[:16]


def _clean(obj):
    """JSON-safe copy: NaN/inf → None, numpy scalars → Python."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, np.generic):
        obj = obj.item()
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def _write_json(path: Path, obj) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(_clean(obj), indent=1))
    os.replace(tmp, path)


def _write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def stats_match(a: dict, b: dict, tol: float = 1e-6) -> bool:
    for k, v in a.items():
        w = b.get(k)
        if v is None or w is None:
            if v is not w:
                return False
        elif abs(float(v) - float(w)) > tol * max(1.0, abs(float(v))):
            return False
    return set(a) == set(b)


class Store:
    def __init__(self, root: str | Path = DEFAULT_ROOT):
        self.root = Path(root)
        self.forests_dir = self.root / "forests"

    # --- paths -------------------------------------------------------------
    def _fdir(self, fid: str) -> Path:
        if not _ID.match(fid or ""):
            raise ValueError(f"Bad forest id {fid!r}")
        return self.forests_dir / fid

    def _adir(self, fid: str, aid: str) -> Path:
        if not _ID.match(aid or ""):
            raise ValueError(f"Bad analysis id {aid!r}")
        return self._fdir(fid) / "analyses" / aid

    def analysis_path(self, fid: str, aid: str, name: str = "analysis.json") -> Path:
        return self._adir(fid, aid) / name

    # --- forests -----------------------------------------------------------
    def list_forests(self) -> list[dict]:
        out = []
        if self.forests_dir.exists():
            for d in self.forests_dir.iterdir():
                f = self.get_forest(d.name) if _ID.match(d.name) else None
                if f:
                    f["analyses"] = self.list_analyses(f["id"])
                    out.append(f)
        return sorted(out, key=lambda f: f.get("updated", ""), reverse=True)

    def get_forest(self, fid: str) -> dict | None:
        try:
            return json.loads((self._fdir(fid) / "forest.json").read_text())
        except (OSError, ValueError):
            return None

    def save_forest(self, name: str, ring, baseline_year: int, fid: str | None = None) -> dict:
        f = self.get_forest(fid) if fid else None
        if f is None:
            slug = re.sub(r"[^a-z0-9]+", "-", (name or "forest").lower()).strip("-")[:32] or "forest"
            f = {"format_version": FORMAT_VERSION, "id": f"{slug}-{uuid.uuid4().hex[:6]}", "created": _now()}
        f.update(name=(name or "").strip() or "Untitled forest", ring=norm_ring(ring),
                 boundary_version=boundary_version(ring), baseline_year=int(baseline_year), updated=_now())
        d = self._fdir(f["id"])
        d.mkdir(parents=True, exist_ok=True)
        _write_json(d / "forest.json", f)
        return f

    def delete_forest(self, fid: str) -> None:
        shutil.rmtree(self._fdir(fid), ignore_errors=True)

    # --- analyses ----------------------------------------------------------
    def list_analyses(self, fid: str) -> list[dict]:
        """Light records (no map layers / scene items), newest first."""
        adir = self._fdir(fid) / "analyses"
        out = []
        if adir.exists():
            for d in adir.iterdir():
                try:
                    rec = json.loads((d / "analysis.json").read_text())
                except (OSError, ValueError):
                    continue                     # incomplete or corrupt: never listed
                out.append({k: rec[k] for k in ("id", "created", "dates", "scenes", "stats", "settings",
                                                "boundary_version", "forest_name", "source") if k in rec})
        return sorted(out, key=lambda r: r["created"], reverse=True)

    def has_analysis(self, fid: str | None, aid: str) -> bool:
        return bool(fid) and self.analysis_path(fid, aid).exists()

    def save_analysis(self, forest: dict, ring, result: dict, base_obs: dict, later_obs: dict,
                      view: dict | None = None, source: str = "manual") -> dict:
        """source: "manual" (user-chosen pair) or "monitor" (scheduled check against the
        forest's fixed baseline: cumulative change since that baseline date)."""
        s = result["settings"]
        aid = analysis_id(ring, base_obs["ids"], later_obs["ids"], s.get("model_version"), s["min_patch_ha"])
        d = self._adir(forest["id"], aid)
        d.mkdir(parents=True, exist_ok=True)
        _write_bytes(d / "change.tif", to_geotiff(result))
        _write_json(d / "patches.geojson", loss_patches(result))
        rec = {
            "format_version": FORMAT_VERSION, "id": aid, "forest_id": forest["id"],
            "forest_name": forest["name"], "created": _now(), "source": source,
            "ring": norm_ring(ring), "boundary_version": boundary_version(ring),
            "dates": result["dates"], "scenes": result["scenes"], "settings": s, "stats": result["stats"],
            "observations": {"baseline": {k: base_obs.get(k) for k in OBS_FIELDS},
                             "later": {k: later_obs.get(k) for k in OBS_FIELDS}},
            "view": view or {}, "files": {"change": "change.tif", "patches": "patches.geojson"},
        }
        _write_json(d / "analysis.json", rec)                  # commit marker: written last
        cur = self.get_forest(forest["id"]) or dict(forest)     # re-read: never clobber newer settings
        cur.pop("analyses", None)
        cur.update(updated=_now(), latest_analysis=aid)
        _write_json(self._fdir(forest["id"]) / "forest.json", cur)
        return rec

    def load_analysis(self, fid: str, aid: str) -> dict:
        """{"record", "result", "patches", "verified"}; totals are recomputed from change.tif."""
        d = self._adir(fid, aid)
        rec = json.loads((d / "analysis.json").read_text())
        with rasterio.open(d / "change.tif") as src:
            classes = src.read(1)
            res = float(src.transform.a)
            grid = Grid(src.crs.to_string(), src.transform, src.width, src.height, res, classes != OUTSIDE)
        recomputed = summarize(classes, res)
        result = {"grid": grid, "classes": classes, "stats": rec["stats"], "settings": rec["settings"],
                  "dates": rec["dates"], "scenes": rec["scenes"]}
        try:
            patches = json.loads((d / "patches.geojson").read_text())
        except (OSError, ValueError):
            patches = loss_patches(result)
        return {"record": rec, "result": result, "patches": patches,
                "verified": stats_match(rec["stats"], recomputed), "recomputed": recomputed}

    def delete_analysis(self, fid: str, aid: str) -> None:
        shutil.rmtree(self._adir(fid, aid), ignore_errors=True)

    # --- monitoring --------------------------------------------------------
    def set_monitor(self, fid: str, enabled: bool, baseline: dict | None = None) -> dict:
        """Opt a forest in/out of scheduled checks. `baseline` (an observation) is the fixed
        date every new observation is compared against; it is kept when re-enabling."""
        f = self.get_forest(fid)
        if f is None:
            raise KeyError(fid)
        mon = dict(f.get("monitor") or {})
        if baseline is not None:
            if mon.get("baseline", {}).get("key") != baseline.get("key"):
                self.save_monitor_state(fid, {})              # new baseline → fresh history
            mon["baseline"] = {k: baseline.get(k) for k in OBS_FIELDS}
        if enabled and not mon.get("baseline"):
            raise ValueError("Monitoring needs a fixed baseline observation")
        mon.update(enabled=bool(enabled), changed=_now())
        f["monitor"] = mon
        _write_json(self._fdir(fid) / "forest.json", f)
        return f

    def monitored_forests(self) -> list[dict]:
        return [f for f in self.list_forests() if (f.get("monitor") or {}).get("enabled")]

    def monitor_state(self, fid: str) -> dict:
        try:
            return json.loads((self._fdir(fid) / "monitor.json").read_text())
        except (OSError, ValueError):
            return {}

    def save_monitor_state(self, fid: str, state: dict) -> None:
        _write_json(self._fdir(fid) / "monitor.json", state)

    @contextlib.contextmanager
    def lock(self, fid: str):
        """Exclusive, non-blocking per-forest lock. Yields False if another process holds it."""
        path = self._fdir(fid) / "monitor.lock"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a+") as fh:
            got = True
            if fcntl:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    got = False
            try:
                yield got
            finally:
                if fcntl and got:
                    fcntl.flock(fh, fcntl.LOCK_UN)

    # --- usage log ---------------------------------------------------------
    def log_usage(self, event: str, **fields) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        line = json.dumps(_clean({"at": _now(), "event": event, **fields}))
        with open(self.root / "usage.jsonl", "a") as fh:
            fh.write(line + "\n")

    def usage(self, since_iso: str | None = None) -> list[dict]:
        try:
            rows = [json.loads(x) for x in (self.root / "usage.jsonl").read_text().splitlines() if x.strip()]
        except (OSError, ValueError):
            return []
        return [r for r in rows if not since_iso or r["at"] >= since_iso]

    # --- background job queue ------------------------------------------------
    # pending → running (atomic rename = claim) → removed on success / moved to failed.
    def _jdir(self, state: str) -> Path:
        d = self.root / "jobs" / state
        d.mkdir(parents=True, exist_ok=True)
        return d

    def job_status(self, aid: str) -> dict | None:
        for state in ("running", "pending", "failed"):
            p = self._jdir(state) / f"{aid}.json"
            try:
                return dict(json.loads(p.read_text()), state=state)
            except (OSError, ValueError):
                continue
        return None

    def enqueue_job(self, aid: str, job: dict) -> bool:
        """Idempotent: False if the analysis exists or the job is already queued/running."""
        if not _ID.match(aid) or self.has_analysis(job.get("forest_id"), aid):
            return False
        st = self.job_status(aid)
        if st and st["state"] in ("pending", "running"):
            return False
        with contextlib.suppress(FileNotFoundError):
            (self._jdir("failed") / f"{aid}.json").unlink()      # retry of a failed job
        _write_json(self._jdir("pending") / f"{aid}.json", dict(job, id=aid, queued=_now()))
        return True

    def claim_job(self) -> dict | None:
        for p in sorted(self._jdir("pending").glob("*.json"), key=lambda q: q.stat().st_mtime):
            dst = self._jdir("running") / p.name
            try:
                os.rename(p, dst)                     # atomic: only one worker wins
            except FileNotFoundError:
                continue
            os.utime(dst)
            return json.loads(dst.read_text())
        return None

    def finish_job(self, aid: str, error: str | None = None) -> None:
        src = self._jdir("running") / f"{aid}.json"
        if error is None:
            with contextlib.suppress(FileNotFoundError):
                src.unlink()
            return
        try:
            job = json.loads(src.read_text())
        except (OSError, ValueError):
            job = {"id": aid}
        _write_json(self._jdir("failed") / f"{aid}.json", dict(job, error=error, failed=_now()))
        with contextlib.suppress(FileNotFoundError):
            src.unlink()

    def requeue_stale(self, older_than_s: float = 3600) -> int:
        """Jobs left 'running' by a crashed worker go back to pending."""
        n = 0
        for p in self._jdir("running").glob("*.json"):
            if time.time() - p.stat().st_mtime > older_than_s:
                with contextlib.suppress(FileNotFoundError):
                    os.rename(p, self._jdir("pending") / p.name)
                    n += 1
        return n
