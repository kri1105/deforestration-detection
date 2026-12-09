"""ForestWatch Orbital — globe-based forest change monitor (Milestones 1–5).

View 1 (globe):   "Where do I want to look?"  rotate Earth, search, draw/edit a boundary.
View 2 (imagery): choose two dated Sentinel-2 observations by clear coverage in the forest.
View 3 (compare): "What changed here?"        synchronized before/after maps, detection, export.
Sidebar:          saved forests and their results (workspace/), reopened with the same
                  dates, scenes and totals.
"""
import hashlib
import html
import json
import os
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path

import streamlit as st
import yaml
import streamlit.components.v1 as components

from pipeline.imagery import (ATTRIBUTION, MIN_SHARED, CatalogUnavailable, find_imagery,
                              mask_overlay, render_preview, shared_clear, tile_url)
from pipeline.store import OBS_FIELDS, Store, analysis_id, boundary_version, checkpoint_version
from ui.compare import build_compare_html
from ui.geo import DEMO_FOREST, MAX_KM2, open_ring, polygon_area_km2, validate_ring
from ui.theme import CSS, topbar

st.set_page_config(page_title="ForestWatch Orbital", page_icon="🌳", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(CSS, unsafe_allow_html=True)

_globe = components.declare_component(
    "forest_globe", path=str(Path(__file__).parent / "components" / "globe")
)

try:
    CFG = yaml.safe_load((Path(__file__).parent / "config.yaml").read_text()) or {}
except (OSError, yaml.YAMLError):
    CFG = {}
LIMITS, MONITORING = CFG.get("limits") or {}, CFG.get("monitoring") or {}
BACKGROUND = os.environ.get("FORESTWATCH_BACKGROUND", str(LIMITS.get("background_jobs", False))).lower() \
    in ("1", "true", "yes")

TODAY = datetime.now(timezone.utc).date()
DEFAULT_BASELINE_YEAR = TODAY.year - 5
YEARS = list(range(TODAY.year - 1, 2016, -1))   # Sentinel-2 L2A on Planetary Computer

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
ss = st.session_state
for k, v in {
    "view": "globe",            # "globe" | "imagery" | "compare"
    "ring": None,               # closed [[lon, lat], ...] ring of the current selection
    "is_demo": False,
    "sync_id": 0,               # bumped when Python changes the selection (demo / clear)
    "fly": False,
    "last_t": None,             # timestamp of the last value received from the globe
    "forest_name": "",
    "baseline_year": DEFAULT_BASELINE_YEAR,
    "pair": None,               # {"sig": ..., "base": obs_key, "later": obs_key}
    "forest_id": None,          # saved forest this selection belongs to (None = unsaved)
    "opened": None,             # {"fid", "aid"}: a saved result reopened from the sidebar
    "confirm_del": None,        # forest id awaiting delete confirmation
    "run_log": [],              # start times of this session's detection runs (rate limit)
    "pending_aid": None,        # background job a reopened result is waiting for
}.items():
    ss.setdefault(k, v)


# ---------------------------------------------------------------------------
# Cached pipeline calls (exceptions such as CatalogUnavailable are never cached)
# ---------------------------------------------------------------------------
STORE = Store()
STATUS: dict = {}               # filled by the active view, shown in the sidebar


def ring_key(ring):
    return tuple(tuple(round(c, 6) for c in p) for p in ring)


@st.cache_data(ttl=6 * 3600, max_entries=16, show_spinner=False)
def cached_find(ring_t, year, today_iso):
    return find_imagery([list(p) for p in ring_t], year, date.fromisoformat(today_iso))


def _obs(result, key):
    return next((o for o in result["baseline"] + result["recent"] if o["key"] == key), None)


@st.cache_data(ttl=6 * 3600, max_entries=64, show_spinner=False)
def cached_preview(ring_t, year, today_iso, key):
    r = cached_find(ring_t, year, today_iso)
    return render_preview(_obs(r, key), r["grid"], [list(p) for p in ring_t])


@st.cache_data(ttl=6 * 3600, max_entries=64, show_spinner=False)
def cached_layers(ring_t, year, today_iso, key):
    r = cached_find(ring_t, year, today_iso)
    o, g = _obs(r, key), r["grid"]
    return {"tiles": [tile_url(it) for it in o["items"]],
            "clouds": mask_overlay(g.inside & ~o["clear"], g)}


def search_sig():
    return (ring_key(ss.ring), ss.baseline_year, TODAY.isoformat())


EVAL_JSON = Path(__file__).parent / "models" / "checkpoint" / "eval.json"
CHECKPOINT = Path(__file__).parent / "models" / "checkpoint" / "forest_unet.pt"


def model_status():
    """Read the evaluation summary written by tools/evaluate.py (no torch import)."""
    try:
        if not CHECKPOINT.exists():
            return None
        ev = json.loads(EVAL_JSON.read_text())
        if ev.get("checkpoint_file") != CHECKPOINT.name or ev.get("checkpoint_mtime") != CHECKPOINT.stat().st_mtime:
            return None          # summary belongs to a different / older checkpoint
        return ev
    except Exception:            # noqa: BLE001 — missing/corrupt summary = no validated model
        return None


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def set_name(name):
    # Widget keys are wiped whenever the widget isn't rendered, so the canonical
    # value lives in a plain session key and the widget is re-seeded from it.
    ss.forest_name = ss.name_input = name


def on_name_change():
    ss.forest_name = ss.name_input


def use_demo():
    ss.forest_id, ss.opened, ss.pair = None, None, None
    ss.ring = DEMO_FOREST["ring"]
    set_name(DEMO_FOREST["name"])
    ss.baseline_year = DEMO_FOREST["baseline_year"]
    ss.pop("year_input", None)
    ss.is_demo, ss.fly = True, True
    ss.sync_id += 1


def clear_selection():
    ss.ring, ss.is_demo, ss.fly, ss.pair = None, False, False, None
    ss.forest_id, ss.opened = None, None
    set_name("")
    ss.sync_id += 1


def goto(view):
    def _go():
        ss.view = view
        if view != "compare":
            ss.opened = None     # leaving a reopened result returns to live imagery
        if view == "globe":
            ss.fly = False
            ss.sync_id += 1      # the globe remounts; re-apply the preserved selection
    return _go


def on_year_change():
    ss.baseline_year = ss.year_input


def on_pick(side):
    def _pick():
        ss.pair[side] = ss[f"keys_{side}"][ss[f"sel_{side}"]]
    return _pick


def save_forest(as_new=False):
    def _save():
        f = STORE.save_forest(ss.forest_name, ss.ring, ss.baseline_year,
                              fid=None if as_new else ss.forest_id)
        ss.forest_id = f["id"]
        set_name(f["name"])
    return _save


def open_forest(fid):
    def _open():
        f = STORE.get_forest(fid)
        if not f:
            return
        ss.ring = f["ring"]
        set_name(f["name"])
        ss.baseline_year = f["baseline_year"]
        ss.pop("year_input", None)
        ss.forest_id, ss.is_demo, ss.pair, ss.opened = fid, False, None, None
        ss.view, ss.fly = "globe", True
        ss.sync_id += 1
    return _open


def open_analysis(fid, aid):
    def _open():
        a = load_saved(fid, aid)
        if not a:
            return
        rec, f = a["record"], STORE.get_forest(fid)
        ss.ring = rec["ring"]
        set_name(f["name"] if f else rec.get("forest_name", ""))
        ss.baseline_year = int(rec["dates"]["baseline"][:4])
        ss.pop("year_input", None)
        ss.forest_id, ss.is_demo, ss.pair = fid, False, None
        ss.opened = {"fid": fid, "aid": aid}
        ss.view = "compare"
    return _open


def ask_delete(fid):
    def _ask():
        ss.confirm_del = fid
    return _ask


def delete_forest(fid):
    def _del():
        STORE.delete_forest(fid)
        ss.confirm_del = None
        if ss.forest_id == fid:
            ss.forest_id = None
        if ss.opened and ss.opened["fid"] == fid:
            ss.opened, ss.view = None, "globe"
    return _del


def cancel_delete():
    ss.confirm_del = None


# ---------------------------------------------------------------------------
# Small HTML helpers
# ---------------------------------------------------------------------------
def stats_html(cells):
    body = "".join(f"<div><small>{k}</small><b class='{c}'>{v}</b></div>" for k, v, c in cells)
    return f'<div class="stats">{body}</div>'


def banner(kind, text):
    icon = {"ok": "●", "warn": "▲", "err": "■"}[kind]
    color = {"ok": "var(--green)", "warn": "#facc15", "err": "var(--loss)"}[kind]
    st.markdown(f'<div class="banner {kind}"><span style="color:{color}">{icon}</span>'
                f'<span>{html.escape(text)}</span></div>', unsafe_allow_html=True)


def note(text):
    st.markdown(f'<div class="note">{text}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# View 1 — globe
# ---------------------------------------------------------------------------
def globe_view():
    has_sel = bool(ss.ring and len(open_ring(ss.ring)) >= 3)
    st.markdown(topbar(2 if has_sel else 1), unsafe_allow_html=True)
    left, right = st.columns([3.1, 1.15], gap="large")

    with left:
        val = _globe(polygon=ss.ring, sync_id=ss.sync_id, fly=ss.fly, key="globe", default=None)
        ss.fly = False
        if isinstance(val, dict) and val.get("t") != ss.last_t:
            ss.last_t = val.get("t")
            ring = val.get("ring") or []
            ss.ring = ring if len(ring) >= 4 else None
            ss.is_demo, ss.pair, ss.opened = False, None, None
            st.rerun()       # refresh the side panel with the new boundary

    with right:
        ok, msg, area = validate_ring(ss.ring) if ss.ring else (False, "", 0.0)
        n_vertices = len(open_ring(ss.ring)) if ss.ring else 0

        st.markdown('<div class="kicker">[ 01 ] Explore · [ 02 ] Select</div>', unsafe_allow_html=True)
        if not ss.ring:
            st.markdown('<div class="headline">Where do you<br>want to <b>look?</b></div>', unsafe_allow_html=True)
            st.markdown(
                '<div class="sub">Rotate and zoom the Earth, search a place, then press '
                '<b>Draw boundary</b> and click around a forest. Moving the globe never '
                'downloads imagery or runs a model.</div>',
                unsafe_allow_html=True,
            )
            st.button("Try demo forest", type="primary", on_click=use_demo, use_container_width=True)
            STATUS.update(state="No boundary")
            return

        st.markdown('<div class="headline">Forest <b>selected.</b></div>', unsafe_allow_html=True)
        if "name_input" not in ss:
            ss.name_input = ss.forest_name
        st.text_input("Forest name", key="name_input", on_change=on_name_change,
                      placeholder="e.g. Jaru reserve, east block")
        badge = '<span class="badge ok">VALID</span>' if ok else '<span class="badge err">INVALID</span>'
        demo = ' <span class="badge demo">DEMO</span>' if ss.is_demo else ""
        saved = STORE.get_forest(ss.forest_id) if ss.forest_id else None
        if saved:
            same = saved["boundary_version"] == boundary_version(ss.ring) and saved["name"] == ss.forest_name.strip()
            demo += ' <span class="badge ok">SAVED</span>' if same else ' <span class="badge demo">EDITED · NOT SAVED</span>'
        st.markdown(badge + demo + f'<div class="msg">{html.escape(msg)}</div>', unsafe_allow_html=True)
        st.markdown(stats_html([
            ("Area", f"{area * 100:,.0f} ha", ""),
            ("Area", f"{area:,.2f} km²", ""),
            ("Vertices", f"{n_vertices}", ""),
            ("Limit", f"{MAX_KM2:,.0f} km²", "na"),
        ]), unsafe_allow_html=True)
        st.button("Find imagery →", type="primary", on_click=goto("imagery"),
                  disabled=not ok, use_container_width=True)
        if saved:
            c1, c2 = st.columns(2)
            c1.button("Save changes", on_click=save_forest(), disabled=not ok, use_container_width=True)
            c2.button("Save as new", on_click=save_forest(as_new=True), disabled=not ok, use_container_width=True)
        else:
            st.button("Save forest", on_click=save_forest(), disabled=not ok, use_container_width=True)
        c1, c2 = st.columns(2)
        c1.button("Clear", on_click=clear_selection, use_container_width=True)
        c2.button("Demo forest", on_click=use_demo, use_container_width=True)
        STATUS.update(state="Boundary drawn" if ok else "Boundary invalid")
        note("Finds dated Sentinel-2 observations of this forest and measures how much of it "
             "each one sees clearly. Nothing is downloaded until you press the button.")


# ---------------------------------------------------------------------------
# View 2 — choose two observations
# ---------------------------------------------------------------------------
def obs_label(o, other=None, grid=None):
    s = f"{o['date']} · {o['platform']} · clear {o['clear_frac']:.0%}"
    if other is not None:
        s += f" · shared {shared_clear(o, other, grid):.0%}"
    if o["observed_frac"] < 0.995:
        s += f" · partial tile {o['observed_frac']:.0%}"
    return s


def obs_card(side, title, options, result, other=None):
    grid = result["grid"]
    by_key = {o["key"]: o for o in options}
    # Labels are the selectbox values (they change when the other side changes, e.g.
    # "shared 90%"), so keep a label → key map and re-seed from the canonical pair.
    labels = {o["key"]: obs_label(o, other, grid) if other else obs_label(o) for o in options}
    ss[f"keys_{side}"] = {v: k for k, v in labels.items()}
    if ss.get(f"sel_{side}") not in ss[f"keys_{side}"]:
        ss[f"sel_{side}"] = labels[ss.pair[side]]
    st.markdown(f'<div class="card-h">{title}</div>', unsafe_allow_html=True)
    st.selectbox("Observation", list(labels.values()), key=f"sel_{side}", on_change=on_pick(side))
    o = by_key[ss.pair[side]]
    try:
        with st.spinner("Rendering preview from the scene itself…"):
            st.image(cached_preview(*search_sig(), o["key"]), use_column_width=True,
                     caption=f"{o['date']} · true colour · forest outlined, outside dimmed")
    except Exception as e:     # noqa: BLE001 — the preview must never break the page
        banner("err", f"Preview unavailable: {e}")
    st.markdown(stats_html([
        ("Clear in forest", f"{o['clear_frac']:.0%}", "" if o["clear_frac"] >= 0.6 else "loss"),
        ("Tile coverage", f"{o['observed_frac']:.0%}", "" if o["observed_frac"] >= 0.995 else "loss"),
        ("Scene cloud (whole tile)", f"{o['scene_cloud']:.0f}%", "na"),
        ("Tiles", f"{len(o['items'])}", "na"),
    ]), unsafe_allow_html=True)
    st.markdown('<div class="ids">' + "<br>".join(html.escape(i) for i in o["ids"]) + "</div>",
                unsafe_allow_html=True)
    return o


def imagery_view():
    ok, _, area = validate_ring(ss.ring) if ss.ring else (False, "", 0.0)
    if not ok:
        ss.view = "globe"
        st.rerun()
    name = ss.forest_name.strip() or "Untitled forest"
    st.markdown(topbar(3, html.escape(name.upper())), unsafe_allow_html=True)
    left, right = st.columns([3.1, 1.15], gap="large")

    with right:
        st.button("← Back to globe", on_click=goto("globe"), use_container_width=True)
        st.markdown('<div class="kicker" style="margin-top:14px">[ 03 ] Choose two observations</div>',
                    unsafe_allow_html=True)
        demo = ' <span class="badge demo">DEMO</span>' if ss.is_demo else ""
        st.markdown(f'<div class="headline">{html.escape(name)}{demo}</div>', unsafe_allow_html=True)
        st.markdown(stats_html([("Area", f"{area * 100:,.0f} ha", ""), ("Area", f"{area:,.2f} km²", "")]),
                    unsafe_allow_html=True)
        if "year_input" not in ss:
            ss.year_input = ss.baseline_year
        st.selectbox("Baseline year", YEARS, key="year_input", on_change=on_year_change)
        note("Later observations are searched in the last 180 days. Baseline candidates are the "
             "least cloudy scenes of the chosen year.")

    with left:
        try:
            with st.spinner("Searching the Sentinel-2 catalog and measuring clear coverage inside the forest…"):
                r = cached_find(*search_sig())
        except CatalogUnavailable as e:
            banner("err", f"Catalog unavailable — {e}")
            st.button("Retry", type="primary", on_click=lambda: None)
            return

        if r["status"] == "no_scenes":
            banner("err", r["message"] + " Try another baseline year.")
            return

        # (Re)seed the chosen pair whenever the search itself changes.
        sig = search_sig()
        if not ss.pair or ss.pair.get("sig") != sig:
            sug = r["suggestion"]
            if sug:
                base_k, later_k = sug[0], sug[1]
            else:   # nothing usable: start from the clearest of each window
                base_k = max(r["baseline"], key=lambda o: o["clear_frac"])["key"]
                later_k = max(r["recent"], key=lambda o: o["clear_frac"])["key"]
            ss.pair = {"sig": sig, "base": base_k, "later": later_k}
            ss.pop("sel_base", None)
            ss.pop("sel_later", None)

        kind = {"ok": "ok", "low_shared": "warn", "too_cloudy": "err"}[r["status"]]
        banner(kind, r["message"])

        c1, c2 = st.columns(2, gap="medium")
        with c1:
            base = obs_card("base", f"Baseline · <b>{ss.baseline_year}</b>", r["baseline"], r)
        with c2:
            later = obs_card("later", "Later · <b>last 180 days</b>", r["recent"], r, other=base)

        grid = r["grid"]
        shared = shared_clear(base, later, grid)
        st.markdown('<div class="kicker" style="margin-top:18px">Shared clear view of the forest</div>',
                    unsafe_allow_html=True)
        st.markdown(stats_html([
            ("Comparable on both dates", f"{shared:.0%} · {shared * area * 100:,.0f} ha",
             "" if shared >= MIN_SHARED else "loss"),
            ("Not comparable", f"{1 - shared:.0%} · {(1 - shared) * area * 100:,.0f} ha", "na"),
        ]), unsafe_allow_html=True)
        note("Clear coverage comes from Sentinel-2's own scene classification (cloud, cloud shadow "
             "and unclassified pixels are excluded, plus a 60 m buffer). It can still miss thin haze "
             "and small clouds — check the previews before trusting a date.")

    usable = base["observed_frac"] > 0 and later["observed_frac"] > 0 and shared > 0
    STATUS.update(base=base, later=later, state="Choosing dates" if usable else "No shared clear view")
    with right:    # appended after the left column is built, once the pair is known
        st.button("Compare these dates →", type="primary", on_click=goto("compare"),
                  disabled=not usable, use_container_width=True)
        if not usable:
            st.caption("These two observations share no clear view of the forest.")


# ---------------------------------------------------------------------------
# View 3 — comparison workspace + detection
# ---------------------------------------------------------------------------
MAX_ANALYSIS_KM2 = 2_500.0   # 10 m analysis holds both dates in memory: ~25 M px per date
MIN_PATCH_HA = 0.5


@st.cache_resource(show_spinner=False)
def get_model(checkpoint_mtime):
    """Loaded once per checkpoint file; torch is imported only when detection is used."""
    from src.inference import ForestModel
    from src.training import pick_device
    return ForestModel.load(CHECKPOINT, device=pick_device())


@st.cache_data(show_spinner=False)
def _model_version(checkpoint_mtime):
    return checkpoint_version(CHECKPOINT)


def model_version():
    return _model_version(CHECKPOINT.stat().st_mtime) if CHECKPOINT.exists() else None


@st.cache_resource(max_entries=6, show_spinner=False)
def _load_saved(fid, aid, mtime):
    from pipeline.change import change_overlay
    a = STORE.load_analysis(fid, aid)
    a["overlay"] = change_overlay(a["result"])
    return a


def load_saved(fid, aid):
    """A saved analysis (read-only, cached until its files change) or None."""
    if not (fid and aid and STORE.has_analysis(fid, aid)):
        return None
    return _load_saved(fid, aid, STORE.analysis_path(fid, aid).stat().st_mtime)


def session_tag():
    """Short anonymous id for the usage log (never the user's identity)."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        return hashlib.sha1(get_script_run_ctx().session_id.encode()).hexdigest()[:8]
    except Exception:            # noqa: BLE001
        return "-"


@st.cache_resource(show_spinner=False)
def detection_slots():
    """Process-wide cap on simultaneous inline runs (shared by every browser session)."""
    return threading.BoundedSemaphore(max(1, int(LIMITS.get("max_concurrent_detections", 1))))


def rate_limited():
    now = time.time()
    ss.run_log = [t for t in ss.run_log if now - t < 3600]
    limit = int(LIMITS.get("detections_per_hour_per_session", 12))
    return len(ss.run_log) >= limit, limit


def current_forest() -> dict:
    """The forest being analysed, saved first if needed (a reopened result keeps its forest as is)."""
    forest = STORE.get_forest(ss.forest_id) if (ss.opened and ss.forest_id) else None
    if forest is None:
        forest = STORE.save_forest(ss.forest_name, ss.ring, ss.baseline_year, fid=ss.forest_id)
        ss.forest_id = forest["id"]
        set_name(forest["name"])
    return forest


def obs_record(o):
    return {k: o.get(k) for k in OBS_FIELDS}


def run_detection(base, later, views) -> bool:
    """Inline: run, then save. Background mode: queue for the worker. Returns True if started."""
    limited, limit = rate_limited()
    if limited:
        banner("warn", f"Limit reached: {limit} detection runs per hour per session. Try again later.")
        return False
    forest = current_forest()
    mv = model_version()
    if BACKGROUND:
        aid = analysis_id(ss.ring, base["ids"], later["ids"], mv, MIN_PATCH_HA)
        STORE.enqueue_job(aid, {"forest_id": forest["id"], "ring": ss.ring, "base": obs_record(base),
                                "later": obs_record(later), "view": views, "min_patch_ha": MIN_PATCH_HA,
                                "model_version": mv, "session": session_tag()})
        ss.run_log.append(time.time())
        if ss.opened:
            ss.pending_aid = aid
        return True

    slots = detection_slots()
    if not slots.acquire(blocking=False):
        banner("warn", "Another detection is running on this server. Try again in a minute.")
        return False
    try:
        from pipeline.change import run_change
        t0 = time.time()
        ss.run_log.append(t0)
        bar = st.progress(0.0, text="Loading model…")
        model = get_model(CHECKPOINT.stat().st_mtime)
        result = run_change(ss.ring, base, later, model, min_patch_ha=MIN_PATCH_HA, model_version=mv,
                            progress=lambda msg, f: bar.progress(f, text=msg + "…"))
        bar.progress(0.95, text="Saving result…")
        rec = STORE.save_analysis(forest, ss.ring, result, base, later, view=views)
        STORE.log_usage("detection", mode="inline", forest_id=forest["id"], analysis_id=rec["id"],
                        seconds=round(time.time() - t0, 1), area_ha=rec["stats"]["selected_ha"],
                        session=session_tag())
        bar.progress(1.0, text="Done")
    finally:
        slots.release()
    if ss.opened:
        ss.opened = {"fid": forest["id"], "aid": rec["id"]}
    return True


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def cached_tile_urls(items_json):
    return [tile_url(it) for it in json.loads(items_json)]


def monitor_analyzer():
    from pipeline.monitor import ModelAnalyzer
    an = ModelAnalyzer(CHECKPOINT, min_patch_ha=MIN_PATCH_HA)
    an._model = get_model(CHECKPOINT.stat().st_mtime)      # reuse the model already in memory
    return an


def enable_monitoring(base):
    def _on():
        f = current_forest()
        STORE.set_monitor(f["id"], True, baseline=obs_record(base))
    return _on


def disable_monitoring(fid):
    def _off():
        STORE.set_monitor(fid, False)
    return _off


def latest_status(mst):
    """Plain-language status of the newest acquisition (usable or not)."""
    la = mst.get("latest_acquisition")
    if not la:
        return None
    p = next((p for p in (mst.get("passes") or {}).values() if p["date"] == la["date"]), None)
    lu = mst.get("last_usable") or {}
    if p and p["status"] == "too_cloudy":
        return f"{la['date']} · too cloudy ({p['shared']:.0%} shared clear)"
    if p and p["status"] in ("failed", "gave_up"):
        return f"{la['date']} · analysis {'failed' if p['status'] == 'failed' else 'gave up'}"
    if lu.get("later_date") == la["date"]:
        return f"{la['date']} · analysed"
    return f"{la['date']} · not analysed yet"


def fmt_ha(v):
    return f"{v:,.1f} ha" if v < 10_000 else f"{v:,.0f} ha"


def compare_view():
    if ss.opened and ss.pending_aid and STORE.has_analysis(ss.opened["fid"], ss.pending_aid):
        ss.opened, ss.pending_aid = {"fid": ss.opened["fid"], "aid": ss.pending_aid}, None   # job finished
    saved = load_saved(ss.opened["fid"], ss.opened["aid"]) if ss.opened else None
    if ss.opened and not saved:          # deleted or unreadable
        ss.opened = None
    ok, _, area = validate_ring(ss.ring) if ss.ring else (False, "", 0.0)
    if not saved and (not ok or not ss.pair or ss.pair.get("sig") != search_sig()):
        ss.view = "imagery" if ok else "globe"
        st.rerun()

    name = ss.forest_name.strip() or "Untitled forest"
    st.markdown(topbar(4, html.escape(name.upper())), unsafe_allow_html=True)
    left, right = st.columns([3.1, 1.15], gap="large")
    mv = model_version()

    def side(o, layers):
        return {"date": o["date"], "platform": o["platform"], "clear": f"{o['clear_frac']:.0%}",
                "tiles_label": ", ".join(it.get("mgrs", "") for it in o["items"]),
                "tiles": layers["tiles"], "clouds": layers["clouds"]}

    if saved:
        # A reopened result: dates, scenes and map layers come from the saved analysis,
        # not from a new catalog search (which may return different scenes today).
        rec = saved["record"]
        base, later = rec["observations"]["baseline"], rec["observations"]["later"]
        views = {k: dict(v) for k, v in (rec.get("view") or {}).items()}
        for k, o in (("before", base), ("after", later)):
            v = views.setdefault(k, {"date": o["date"], "platform": o["platform"], "clear": f"{o['clear_frac']:.0%}",
                                     "tiles_label": ", ".join(it.get("mgrs", "") for it in o["items"]),
                                     "tiles": [], "clouds": None})
            if not v.get("tiles"):                 # e.g. tile service was down when the worker saved it
                try:
                    v["tiles"] = cached_tile_urls(json.dumps(o["items"]))
                except CatalogUnavailable:
                    pass
        area = polygon_area_km2(ss.ring)
        current, shared = saved, None
        expected = ss.pending_aid
    else:
        try:
            r = cached_find(*search_sig())
            base, later = _obs(r, ss.pair["base"]), _obs(r, ss.pair["later"])
            with st.spinner("Preparing dated imagery layers…"):
                views = {"before": side(base, cached_layers(*search_sig(), base["key"])),
                         "after": side(later, cached_layers(*search_sig(), later["key"]))}
        except CatalogUnavailable as e:
            with left:
                banner("err", f"Imagery service unavailable — {e}")
                st.button("Retry", type="primary", on_click=lambda: None)
            with right:
                st.button("← Back to observations", on_click=goto("imagery"), use_container_width=True)
            return
        shared = shared_clear(base, later, r["grid"])
        # Same boundary + scenes + model + settings → the same saved analysis (never a duplicate).
        aid = analysis_id(ss.ring, base["ids"], later["ids"], mv, MIN_PATCH_HA) if mv else None
        current = load_saved(ss.forest_id, aid)
        expected = None if current else aid
    job = STORE.job_status(expected) if (BACKGROUND and expected) else None
    if job and job["state"] in ("pending", "running"):
        STATUS["poll"] = True                      # refresh until the worker finishes

    with left:
        components.html(build_compare_html(
            ss.ring, views["before"], views["after"], ATTRIBUTION,
            current["overlay"] if current else None, current["patches"] if current else None), height=660)

    result = current["result"] if current else None
    rmv = result["settings"].get("model_version") if result else None
    if job and job["state"] in ("pending", "running"):
        state = "Queued for worker" if job["state"] == "pending" else "Running in worker"
    elif not current:
        state = "Ready to detect"
    elif not current["verified"]:
        state = "Saved · totals do NOT match raster"
    elif rmv != mv:
        state = "Saved · made with an older model"
    else:
        state = "Saved · totals verified"
    STATUS.update(base=base, later=later, state=state, aid=current["record"]["id"] if current else None)

    with right:
        c1, c2 = st.columns(2)
        c1.button("← Dates", on_click=goto("imagery"), use_container_width=True)
        c2.button("Globe", on_click=goto("globe"), use_container_width=True)
        st.markdown('<div class="kicker" style="margin-top:14px">[ 04 ] Compare the evidence</div>',
                    unsafe_allow_html=True)
        badges = ' <span class="badge demo">DEMO</span>' if ss.is_demo else ""
        if current:
            badges += (' <span class="badge ok">SAVED · VERIFIED</span>' if current["verified"]
                       else ' <span class="badge err">TOTALS MISMATCH</span>')
            if current["record"].get("source") == "monitor":
                badges += f' <span class="badge demo">MONITOR · SINCE {html.escape(base["date"])}</span>'
        if job and job["state"] == "failed":
            banner("err", f"Background detection failed: {job.get('error', 'unknown error')}")
        st.markdown(f'<div class="headline">{html.escape(name)}{badges}</div>', unsafe_allow_html=True)
        if current and not current["verified"]:
            banner("err", "The saved totals differ from the saved change raster — re-run detection.")
        if current and rmv != mv:
            banner("warn", f"Made with model {rmv or 'unknown'}; the current model is {mv or 'missing'}. "
                           "Re-run to update.")

        t_data, t_scenes, t_export, t_mon = st.tabs(["Data", "Scenes", "Export", "Monitor"])

        with t_data:
            if current:
                s = result["stats"]
                pct = s["loss_pct_of_baseline_forest_in_comparable_area"]
                st.markdown(stats_html([
                    ("Baseline", base["date"], ""),
                    ("Later", later["date"], ""),
                    ("Baseline forest", fmt_ha(s["baseline_forest_ha"]), ""),
                    ("Later forest", fmt_ha(s["later_forest_ha"]), ""),
                    ("Possible loss", fmt_ha(s["possible_loss_ha"]), "loss"),
                    ("Possible gain", fmt_ha(s["possible_gain_ha"]), ""),
                    ("Comparable", fmt_ha(s["comparable_ha"]), ""),
                    ("Not observed", fmt_ha(s["not_observed_ha"]), "na"),
                    ("Loss / baseline forest", "—" if pct is None else f"{pct:.1f}%", "loss"),
                    ("Loss patches", f"{s['loss_patches']:,}", ""),
                ]), unsafe_allow_html=True)
                if current["record"].get("source") == "monitor":
                    st.caption(f"Cumulative change since the fixed baseline {base['date']}. Results from "
                               "different checks overlap — never add them together.")
                st.caption(f"Patches ≥ {result['settings']['min_patch_ha']} ha. Forest totals and loss % are "
                           "inside the area clear on both dates. Select a patch on the map with ‹ › or a click; "
                           "press O to hide the overlay and check both images.")
            else:
                st.markdown(stats_html([
                    ("Baseline", base["date"], ""),
                    ("Later", later["date"], ""),
                    ("Selected area", fmt_ha(area * 100), ""),
                    ("Comparable", fmt_ha(shared * area * 100), "" if shared >= MIN_SHARED else "loss"),
                    ("Possible loss", "not run", "na"),
                    ("Not observed", fmt_ha((1 - shared) * area * 100), "na"),
                ]), unsafe_allow_html=True)

            done, tick = ("done", "✓") if current else ("", "—")
            if job and job["state"] in ("pending", "running"):
                banner("warn", ("Queued — waiting for the background worker" if job["state"] == "pending"
                                else "Running in the background worker") + ". This page refreshes by itself.")
            st.markdown(
                '<ul class="stages">'
                '<li class="done"><span>Boundary</span><span>✓</span></li>'
                '<li class="done"><span>Retrieve imagery</span><span>✓</span></li>'
                f'<li class="{done}"><span>Align dates (10 m UTM grid)</span><span>{tick}</span></li>'
                f'<li class="{done}"><span>Predict forest masks</span><span>{tick}</span></li>'
                f'<li class="{done}"><span>Calculate statistics</span><span>{tick}</span></li>'
                f'<li class="{done}"><span>Save result</span><span>{tick}</span></li>'
                '</ul>', unsafe_allow_html=True)

            ev = model_status()
            disabled, reason = False, None
            if not CHECKPOINT.exists():
                disabled, reason = True, ("No trained model yet. Run: python -m tools.build_dataset, "
                                          "python train.py, python -m tools.evaluate")
            elif area > MAX_ANALYSIS_KM2:
                disabled, reason = True, (f"Detection runs on forests up to {MAX_ANALYSIS_KM2:,.0f} km² "
                                          f"(this one is {area:,.0f} km²). Draw a smaller boundary.")
            if ev and ev.get("validated"):
                o = ev["test_overall"]
                st.markdown(
                    '<span class="badge ok">MODEL VALIDATED</span>'
                    f'<div class="msg">Test IoU forest {o["iou_forest"]:.2f} · non-forest {o["iou_nonforest"]:.2f} · '
                    f'false loss on unchanged pairs {ev["unchanged_false_loss_rate"]:.1%}. '
                    'Scope: tropical moist forest — see models/checkpoint/MODEL_CARD.md.</div>',
                    unsafe_allow_html=True)
            elif CHECKPOINT.exists():
                why = "failed its acceptance checks" if ev else "has not been evaluated yet"
                st.markdown(f'<span class="badge err">MODEL NOT VALIDATED</span>'
                            f'<div class="msg">The checkpoint {why}. Results are experimental — '
                            'inspect every patch against both images.</div>', unsafe_allow_html=True)
            busy = bool(job and job["state"] in ("pending", "running"))
            if reason:
                st.caption(reason)
            label = ("Re-run detection" if current else
                     "Retry detection" if job and job["state"] == "failed" else "Start detection")
            if st.button(label, type="primary", disabled=disabled or busy, use_container_width=True, help=reason):
                try:
                    started = run_detection(base, later, views)
                except CatalogUnavailable as e:
                    banner("err", f"Imagery service unavailable — {e}")
                else:
                    if started:
                        st.rerun()
            if BACKGROUND:
                st.caption("Detection runs in the background worker (python -m tools.worker).")

        with t_scenes:
            for title, o in (("Baseline", base), ("Later", later)):
                st.markdown(f'<div class="card-h">{title} · <b>{html.escape(o["date"])}</b> · '
                            f'{html.escape(o["platform"])} L2A · clear in forest {o["clear_frac"]:.0%}</div>'
                            '<div class="ids">' + "<br>".join(html.escape(i) for i in o["ids"]) + "</div>",
                            unsafe_allow_html=True)
                st.write("")
            if current:
                se, rec = result["settings"], current["record"]
                rows = [("Analysis", rec["id"]), ("Boundary version", rec["boundary_version"]),
                        ("Model version", se.get("model_version") or "—"), ("Model trained", se.get("model_created") or "—"),
                        ("Threshold", f"{se['threshold']:.2f}"), ("Min patch", f"{se['min_patch_ha']} ha"),
                        ("Analysed (UTC)", se.get("analysed", "—")), ("Pixel", f"{result['stats']['pixel_size_m']:.0f} m UTM")]
                st.markdown('<table class="kv">' + "".join(
                    f"<tr><td>{k}</td><td>{html.escape(str(v))}</td></tr>" for k, v in rows) + "</table>",
                    unsafe_allow_html=True)

        with t_export:
            if current:
                from pipeline.change import to_csv
                rec = current["record"]
                slug = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_") or "forest"
                stem = f"{slug}_{base['date']}_{later['date']}"
                tif = STORE.analysis_path(rec["forest_id"], rec["id"], "change.tif").read_bytes()
                st.download_button("Change mask · GeoTIFF", tif, f"{stem}_change.tif", "image/tiff",
                                   use_container_width=True)
                st.download_button("Summary · CSV", to_csv(result, name, rec["ring"]), f"{stem}_summary.csv",
                                   "text/csv", use_container_width=True)
                st.download_button("Loss patches · GeoJSON", json.dumps(current["patches"]),
                                   f"{stem}_loss_patches.geojson", "application/geo+json", use_container_width=True)
                note("The GeoTIFF is the saved class raster (0 not observed · 1 stable forest · 2 possible loss · "
                     "3 possible gain · 4 stable non-forest · 255 outside), tagged with dates, scene IDs, model "
                     "version and threshold. Saved under <code>workspace/forests/"
                     f"{html.escape(rec['forest_id'])}/analyses/{html.escape(rec['id'])}/</code>.")
            else:
                st.caption("Run detection to export a change mask, summary and loss patches.")

        with t_mon:
            monitor_panel(base, saved is not None)

        note("Both panes show the actual dated Sentinel-2 L2A scenes. Grey marks cloud, shadow or missing "
             "data; orange is <b>possible</b> forest loss and blue possible gain — imagery alone does not "
             "establish the cause.")


def monitor_panel(base, reopened):
    f = STORE.get_forest(ss.forest_id) if ss.forest_id else None
    mon = (f or {}).get("monitor") or {}
    if not mon.get("enabled"):
        st.markdown('<span class="badge">MONITORING OFF</span>', unsafe_allow_html=True)
        note(f"Monitoring checks the Sentinel-2 catalog for this forest every "
             f"{MONITORING.get('check_interval_hours', 24):g} h and compares the newest clear observation with a "
             f"<b>fixed baseline</b> — here {html.escape(base['date'])}. Each result is cumulative change since "
             "that date. Cloudy passes are recorded and never replace the last usable result.")
        st.button(f"Monitor from {base['date']}", type="primary", on_click=enable_monitoring(base),
                  disabled=not CHECKPOINT.exists(), use_container_width=True)
        if mon.get("baseline"):
            st.caption(f"Previously monitored from {mon['baseline']['date']}.")
        return

    mst = STORE.monitor_state(f["id"])
    lc, lu = mst.get("last_check") or {}, mst.get("last_usable") or {}
    st.markdown(f'<span class="badge ok">MONITORING ON</span> <span class="badge">BASELINE '
                f'{html.escape(mon["baseline"]["date"])}</span>', unsafe_allow_html=True)
    rows = [
        ("Last checked", f"{lc['at'][:16].replace('T', ' ')} UTC · {lc['status'].replace('_', ' ')}" if lc else "not yet"),
        ("Latest acquisition", latest_status(mst) or "—"),
        ("Last usable result", f"{lu['later_date']} · {fmt_ha(lu['possible_loss_ha'])} possible loss"
         if lu.get("possible_loss_ha") is not None else "none yet"),
    ]
    st.markdown('<table class="kv">' + "".join(f"<tr><td>{k}</td><td>{html.escape(v)}</td></tr>" for k, v in rows)
                + "</table>", unsafe_allow_html=True)
    if lc.get("message"):
        st.caption(lc["message"])
    if lu.get("analysis_id") and STORE.has_analysis(f["id"], lu["analysis_id"]):
        if not (ss.opened and ss.opened["aid"] == lu["analysis_id"]):
            st.button("Open last usable result", on_click=open_analysis(f["id"], lu["analysis_id"]),
                      use_container_width=True)
    if not reopened and mon["baseline"].get("key") != base.get("key"):
        st.caption(f"This view's baseline ({base['date']}) differs from the monitoring baseline.")
        st.button(f"Use {base['date']} as monitoring baseline", on_click=enable_monitoring(base),
                  use_container_width=True)
    c1, c2 = st.columns(2)
    if not BACKGROUND and c1.button("Check now", use_container_width=True):
        limited, limit = rate_limited()
        if limited:
            banner("warn", f"Limit reached: {limit} runs per hour per session.")
        else:
            from pipeline.monitor import PlanetaryComputerCatalog, check_forest
            ss.run_log.append(time.time())
            with st.spinner("Checking the catalog for new observations…"):
                check_forest(STORE, f["id"], PlanetaryComputerCatalog(), monitor_analyzer(),
                             lookback_days=int(MONITORING.get("lookback_days", 120)))
            st.rerun()
    c2.button("Stop monitoring", on_click=disable_monitoring(f["id"]), use_container_width=True)
    if BACKGROUND:
        st.caption("Checks run in the background worker.")


# ---------------------------------------------------------------------------
# Sidebar — saved forests and the current processing state
# ---------------------------------------------------------------------------
def sidebar():
    with st.sidebar:
        st.markdown('<div class="side-brand"><i></i>WORKSPACE</div>', unsafe_allow_html=True)

        st.markdown('<div class="kicker">Current</div>', unsafe_allow_html=True)
        if ss.ring:
            name = ss.forest_name.strip() or "Untitled forest"
            saved = "saved" if ss.forest_id else "not saved"
            rows = [f'<div class="cur-name">{html.escape(name)} <span>· {saved}</span></div>']
            for label, key in (("Baseline", "base"), ("Later", "later")):
                o = STATUS.get(key)
                if o:
                    rows.append(f'<div class="cur-row"><small>{label}</small><b>{html.escape(o["date"])}</b> '
                                f'<span>{html.escape(o["platform"])} · clear {o["clear_frac"]:.0%}</span></div>'
                                '<div class="ids">' + "<br>".join(html.escape(i) for i in o["ids"]) + "</div>")
            rows.append(f'<div class="cur-row"><small>State</small><b class="state">'
                        f'{html.escape(STATUS.get("state", "—"))}</b></div>')
            st.markdown('<div class="cur">' + "".join(rows) + "</div>", unsafe_allow_html=True)
        else:
            st.caption("No forest selected.")

        forests = STORE.list_forests()
        st.markdown(f'<div class="kicker" style="margin-top:18px">Saved forests · {len(forests)}</div>',
                    unsafe_allow_html=True)
        if not forests:
            note("Nothing saved yet. Save a boundary on the globe — detection results are saved "
                 "automatically and can be reopened here later.")
        for f in forests:
            fid, n = f["id"], len(f["analyses"])
            here = fid == ss.forest_id
            mon = f.get("monitor") or {}
            watching = bool(mon.get("enabled"))
            with st.expander(("● " if here else "") + f"{f['name']} · {n} result{'s' if n != 1 else ''}"
                             + (" · monitored" if watching else ""), expanded=here):
                st.markdown(f'<div class="msg">{polygon_area_km2(f["ring"]) * 100:,.0f} ha · baseline year '
                            f'{f["baseline_year"]} · updated {f["updated"][:10]}</div>', unsafe_allow_html=True)
                if watching:
                    mst = STORE.monitor_state(fid)
                    lc, lu = mst.get("last_check") or {}, mst.get("last_usable") or {}
                    lines = [f'<b>MONITORING</b> · since {html.escape(mon["baseline"]["date"])}',
                             "checked " + (f"{lc['at'][:16].replace('T', ' ')} · {lc['status'].replace('_', ' ')}"
                                           if lc else "not yet")]
                    if latest_status(mst):
                        lines.append("latest " + html.escape(latest_status(mst)))
                    if lu.get("possible_loss_ha") is not None:
                        lines.append(f'last usable {lu["later_date"]} · <span class="l">'
                                     f'{fmt_ha(lu["possible_loss_ha"])}</span> cumulative')
                    st.markdown('<div class="mon">' + "<br>".join(lines) + "</div>", unsafe_allow_html=True)
                st.button("Open boundary", key=f"of_{fid}", on_click=open_forest(fid), use_container_width=True)
                for a in f["analyses"][:10]:
                    s, d = a["stats"], a["dates"]
                    viewing = here and ss.view == "compare" and STATUS.get("aid") == a["id"]
                    pct = s.get("loss_pct_of_baseline_forest_in_comparable_area")
                    st.markdown(
                        f'<div class="res{" on" if viewing else ""}"><b>{d["baseline"]} → {d["later"]}</b>'
                        f'{" <i>monitor</i>" if a.get("source") == "monitor" else ""}<br>'
                        f'<span class="l">{fmt_ha(s["possible_loss_ha"])}</span> possible loss'
                        f'{"" if pct is None else f" · {pct:.0f}%"} · {s["comparable_ha"]:,.0f} ha comparable</div>',
                        unsafe_allow_html=True)
                    st.button("Viewing" if viewing else "Open result", key=f"oa_{fid}_{a['id']}",
                              on_click=open_analysis(fid, a["id"]), disabled=viewing, use_container_width=True)
                if ss.confirm_del == fid:
                    st.caption(f"Delete “{f['name']}” and its {n} saved result{'s' if n != 1 else ''}?")
                    c1, c2 = st.columns(2)
                    c1.button("Delete", key=f"dy_{fid}", type="primary", on_click=delete_forest(fid),
                              use_container_width=True)
                    c2.button("Cancel", key=f"dn_{fid}", on_click=cancel_delete, use_container_width=True)
                else:
                    st.button("Delete forest", key=f"df_{fid}", on_click=ask_delete(fid), use_container_width=True)


if ss.view == "compare":
    compare_view()
elif ss.view == "imagery":
    imagery_view()
else:
    globe_view()
sidebar()
if STATUS.get("poll"):           # a background job is queued/running for this view
    time.sleep(3)
    st.rerun()
