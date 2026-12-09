"""ForestWatch Orbital — globe-based forest change monitor (Release A · Milestone 1).

View 1 (globe):   "Where do I want to look?"  rotate Earth, search, draw/edit a boundary.
View 2 (compare): "What changed here?"        synchronized before/after maps of the same boundary.
"""
import html
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from ui.compare import build_compare_html
from ui.geo import DEMO_FOREST, MAX_KM2, demo_clearing, open_ring, validate_ring
from ui.theme import CSS, topbar

st.set_page_config(page_title="ForestWatch Orbital", page_icon="🌳", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(CSS, unsafe_allow_html=True)

_globe = components.declare_component(
    "forest_globe", path=str(Path(__file__).parent / "components" / "globe")
)

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
ss = st.session_state
for k, v in {
    "view": "globe",     # "globe" | "compare"
    "ring": None,        # closed [[lon, lat], ...] ring of the current selection
    "is_demo": False,    # True only while the bundled demo boundary is unedited
    "sync_id": 0,        # bumped when Python changes the selection (demo / clear)
    "fly": False,
    "last_t": None,      # timestamp of the last value received from the globe
    "forest_name": "",
}.items():
    ss.setdefault(k, v)


def set_name(name):
    # The widget key is wiped whenever the widget isn't rendered (compare view),
    # so the canonical name lives in `forest_name`.
    ss.forest_name = ss.name_input = name


def on_name_change():
    ss.forest_name = ss.name_input


def use_demo():
    ss.ring = DEMO_FOREST["ring"]
    set_name(DEMO_FOREST["name"])
    ss.is_demo, ss.fly = True, True
    ss.sync_id += 1


def clear_selection():
    ss.ring, ss.is_demo, ss.fly = None, False, False
    set_name("")
    ss.sync_id += 1


def open_compare():
    ss.view = "compare"


def back_to_globe():
    ss.view, ss.fly = "globe", False
    ss.sync_id += 1          # globe remounts; re-apply the preserved selection


def stats_html(cells):
    body = "".join(f"<div><small>{k}</small><b class='{c}'>{v}</b></div>" for k, v, c in cells)
    return f'<div class="stats">{body}</div>'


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
            ss.is_demo = False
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
        else:
            st.markdown('<div class="headline">Forest <b>selected.</b></div>', unsafe_allow_html=True)
            if "name_input" not in ss:
                ss.name_input = ss.forest_name
            st.text_input("Forest name", key="name_input", on_change=on_name_change,
                          placeholder="e.g. Jaru reserve, east block")
            badge = '<span class="badge ok">VALID</span>' if ok else '<span class="badge err">INVALID</span>'
            demo = ' <span class="badge demo">DEMO</span>' if ss.is_demo else ""
            st.markdown(badge + demo + f'<div class="msg">{html.escape(msg)}</div>', unsafe_allow_html=True)
            st.markdown(stats_html([
                ("Area", f"{area * 100:,.0f} ha", ""),
                ("Area", f"{area:,.2f} km²", ""),
                ("Vertices", f"{n_vertices}", ""),
                ("Limit", f"{MAX_KM2:.0f} km²", "na"),
            ]), unsafe_allow_html=True)
            st.button("Open comparison →", type="primary", on_click=open_compare,
                      disabled=not ok, use_container_width=True)
            c1, c2 = st.columns(2)
            c1.button("Clear", on_click=clear_selection, use_container_width=True)
            c2.button("Demo forest", on_click=use_demo, use_container_width=True)
            st.markdown(
                '<div class="note">Find imagery (dated Sentinel-2 observations) arrives in '
                'Milestone 2. Until then the comparison shows an undated navigation basemap.</div>',
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------------
# View 2 — comparison workspace
# ---------------------------------------------------------------------------
def compare_view():
    ok, msg, area = validate_ring(ss.ring) if ss.ring else (False, "No selection.", 0.0)
    if not ok:
        ss.view = "globe"
        st.rerun()

    name = ss.forest_name.strip() or "Untitled forest"
    st.markdown(topbar(3, html.escape(name.upper())), unsafe_allow_html=True)

    overlay, overlay_ha = (demo_clearing(ss.ring) if ss.is_demo else (None, None))
    left, right = st.columns([3.1, 1.15], gap="large")

    with left:
        components.html(build_compare_html(ss.ring, overlay, overlay_ha), height=640)

    with right:
        st.button("← Back to globe", on_click=back_to_globe, use_container_width=True)
        st.markdown('<div class="kicker" style="margin-top:14px">[ 03 ] Compare the evidence</div>',
                    unsafe_allow_html=True)
        demo = ' <span class="badge demo">DEMO</span>' if ss.is_demo else ""
        st.markdown(f'<div class="headline">{html.escape(name)}{demo}</div>', unsafe_allow_html=True)
        st.markdown(stats_html([
            ("Selected area", f"{area * 100:,.0f} ha", ""),
            ("Comparable area", "needs imagery", "na"),
            ("Possible loss", "not run", "na"),
            ("Not observed", "—", "na"),
        ]), unsafe_allow_html=True)
        st.markdown(
            '<ul class="stages">'
            '<li class="done"><span>Boundary saved</span><span>✓</span></li>'
            '<li><span>Retrieve imagery</span><span>M2</span></li>'
            '<li><span>Align dates</span><span>M4</span></li>'
            '<li><span>Predict masks</span><span>M3</span></li>'
            '<li><span>Calculate statistics</span><span>M4</span></li>'
            '</ul>',
            unsafe_allow_html=True,
        )
        st.button("Start detection", type="primary", disabled=True, use_container_width=True,
                  help="Enabled once a validated model checkpoint exists (Milestone 3).")
        note = ("The orange shapes are an illustrative demo overlay, not model output. "
                if ss.is_demo else "")
        st.markdown(
            f'<div class="note">{note}Both panes currently show the same undated basemap, '
            'so they are not evidence of change. Dated Sentinel-2 observations replace '
            'them in Milestone 2.</div>',
            unsafe_allow_html=True,
        )


if ss.view == "compare":
    compare_view()
else:
    globe_view()
