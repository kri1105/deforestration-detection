"""Background worker: scheduled forest checks + queued detection jobs.

    python -m tools.worker --once                 check every monitored forest now, drain the queue, exit
                                                  (for cron / launchd / a cloud scheduler)
    python -m tools.worker                        run forever: drain the queue every few seconds and
                                                  check each monitored forest when it is due
    python -m tools.worker --once --forest <id>   check one forest
    python -m tools.worker --status               print monitoring state and the last 24 h of usage

Checks and jobs are deduplicated in pipeline.monitor / pipeline.store, so overlapping runs
(a cron run while the loop is also running) never repeat work.
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline.monitor import ModelAnalyzer, PlanetaryComputerCatalog, check_forest, run_job, run_schedule
from pipeline.store import DEFAULT_ROOT, Store

CHECKPOINT = Path(__file__).resolve().parent.parent / "models" / "checkpoint" / "forest_unet.pt"
log = logging.getLogger("worker")
_stop = False


def _due(store: Store, f: dict, interval_h: float) -> bool:
    last = (store.monitor_state(f["id"]).get("last_check") or {}).get("at")
    if not last:
        return True
    return datetime.now(timezone.utc) - datetime.fromisoformat(last) >= timedelta(hours=interval_h)


def drain_jobs(store: Store, analyzer) -> int:
    n = 0
    while not _stop and (job := store.claim_job()):
        log.info("job %s: %s → %s", job["id"], job["base"]["date"], job["later"]["date"])
        try:
            aid = run_job(store, job, analyzer)
        except Exception as e:                     # noqa: BLE001 — record and move on
            log.exception("job %s failed", job["id"])
            store.finish_job(job["id"], error=f"{type(e).__name__}: {e}"[:500])
            store.log_usage("detection", mode="worker", status="failed", job=job["id"], error=str(e)[:300])
        else:
            store.finish_job(job["id"])
            log.info("job %s → analysis %s", job["id"], aid)
        n += 1
    return n


def status(store: Store) -> None:
    for f in store.list_forests():
        mon = f.get("monitor") or {}
        st = store.monitor_state(f["id"])
        print(f"{f['name']}  [{f['id']}]  monitoring {'ON' if mon.get('enabled') else 'off'}"
              + (f" · baseline {mon['baseline']['date']}" if mon.get("baseline") else ""))
        for k in ("last_check", "latest_acquisition", "last_usable"):
            if st.get(k):
                print(f"    {k:<19} {json.dumps({x: v for x, v in st[k].items() if x != 'ids'})}")
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    rows = store.usage(since)
    by = {}
    for r in rows:
        by.setdefault((r["event"], r.get("status", r.get("mode", ""))), []).append(r.get("seconds") or 0)
    print("\nUsage, last 24 h:" if rows else "\nNo usage in the last 24 h.")
    for (ev, s), secs in sorted(by.items()):
        print(f"    {ev:<14} {s:<14} {len(secs):>4} runs · {sum(secs):,.0f} s")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--forest")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--interval-hours", type=float, default=24.0, help="per-forest check interval (loop mode)")
    ap.add_argument("--poll-seconds", type=float, default=3.0)
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--device")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store = Store(a.root)
    if a.status:
        return status(store)
    if not CHECKPOINT.exists():
        raise SystemExit("No checkpoint at models/checkpoint/forest_unet.pt — train and evaluate first.")
    catalog, analyzer = PlanetaryComputerCatalog(), ModelAnalyzer(CHECKPOINT, device=a.device)
    log.info("model %s · workspace %s", analyzer.version, store.root)
    store.requeue_stale()

    if a.once:
        if a.forest:
            results = [dict(check_forest(store, a.forest, catalog, analyzer), forest_id=a.forest)]
        else:
            results = run_schedule(store, catalog, analyzer)
        for r in results:
            log.info("%s: %s — %s", r.get("forest_name", r["forest_id"]), r["status"], r["message"])
        drain_jobs(store, analyzer)
        return

    def _sig(*_):
        global _stop
        _stop = True
    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)
    last_sweep = 0.0
    while not _stop:
        drain_jobs(store, analyzer)
        if time.time() - last_sweep > 60:             # scheduled checks: look once a minute for due forests
            last_sweep = time.time()
            store.requeue_stale()
            for f in store.monitored_forests():
                if _stop:
                    break
                if _due(store, f, a.interval_hours):
                    r = check_forest(store, f["id"], catalog, analyzer)
                    log.info("%s: %s — %s", f["name"], r["status"], r["message"])
                    drain_jobs(store, analyzer)        # interactive jobs never wait behind many forests
        time.sleep(a.poll_seconds)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
