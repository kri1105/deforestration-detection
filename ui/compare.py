"""Before/after comparison workspace: one Leaflet component holding two linked maps.

Panning, zooming, layer toggles and opacity all live in the browser, so they never
trigger a Streamlit rerun (and never rerun inference).
"""
import json

# Until Milestone 2 wires in dated Sentinel-2 observations, both panes show the same
# undated navigation basemap. The labels say so explicitly.
BASEMAP = {
    "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "attribution": "Imagery © Esri, Maxar, Earthstar Geographics",
}

_TEMPLATE = r"""
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;500&family=JetBrains+Mono:wght@400;500&display=swap">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
:root{--line:rgba(180,255,210,.14);--line2:rgba(180,255,210,.3);--text:#e9f1ec;--muted:#7f948a;--green:#4ade80;--loss:#ff6a2b;--demo:#facc15;
      --mono:'JetBrains Mono',ui-monospace,monospace;--sans:'Inter Tight',system-ui,sans-serif}
html,body{margin:0;height:100%;background:#050706;color:var(--text);font-family:var(--sans)}
#app{display:flex;flex-direction:column;height:100%;border:1px dashed var(--line2)}
.bar{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;padding:10px 12px;border-bottom:1px dashed var(--line);
     font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;color:var(--muted);text-transform:uppercase}
.bar .grp{display:flex;gap:10px;align-items:center}
.bar label{display:flex;gap:6px;align-items:center;cursor:pointer;color:var(--text)}
.bar input[type=checkbox]{accent-color:#4ade80}
.bar input[type=range]{accent-color:#4ade80;width:110px}
button{font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;text-transform:uppercase;background:transparent;
       color:var(--text);border:1px dashed var(--line2);padding:6px 10px;cursor:pointer}
button:hover{border-color:var(--green);color:var(--green)}
.narrow{display:none}
.maps{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line);min-height:0}
.pane{position:relative;background:#000;min-height:0}
.pane>div.map{position:absolute;inset:0}
.chip{position:absolute;left:10px;top:10px;z-index:500;font-family:var(--mono);font-size:10.5px;letter-spacing:.12em;
      background:rgba(5,7,6,.85);border:1px solid var(--line2);padding:6px 9px;line-height:1.55;pointer-events:none}
.chip b{color:var(--text);font-weight:500}.chip span{color:var(--muted)}
.chip .demo{color:var(--demo)}
.legend{position:absolute;right:10px;bottom:24px;z-index:500;font-family:var(--mono);font-size:10px;letter-spacing:.1em;
      background:rgba(5,7,6,.85);border:1px solid var(--line2);padding:7px 9px;line-height:1.8;color:var(--muted)}
.sw{display:inline-block;width:10px;height:10px;margin-right:6px;vertical-align:-1px}
.leaflet-container{background:#000;font-family:var(--sans)}
.leaflet-control-attribution{background:rgba(5,7,6,.7)!important;color:#8a9a92!important;font-size:9px}
.leaflet-control-attribution a{color:#a7b8af!important}
.leaflet-bar a{background:#0a0f0c;color:var(--text);border-color:var(--line)!important}
.cursor{position:absolute;width:14px;height:14px;margin:-7px 0 0 -7px;z-index:600;pointer-events:none;display:none}
.cursor:before,.cursor:after{content:"";position:absolute;background:#fff;box-shadow:0 0 3px #000}
.cursor:before{left:6px;top:0;width:2px;height:14px}.cursor:after{top:6px;left:0;height:2px;width:14px}
@media(max-width:760px){
  .maps{grid-template-columns:1fr}.pane.hide{display:none}.narrow{display:inline-block}
}
</style></head><body>
<div id="app">
  <div class="bar">
    <div class="grp"><button id="fit">Fit to boundary</button><button id="swap" class="narrow">Show: After</button></div>
    <div class="grp">Layers
      <label><input type="checkbox" id="lb" checked>Boundary</label>
      <label id="lol"><input type="checkbox" id="lo" checked>Change overlay</label>
    </div>
    <div class="grp" id="opg">Opacity <input type="range" id="op" min="0" max="100" value="65"></div>
    <div class="grp"><label><input type="checkbox" id="sync" checked>Link views</label></div>
  </div>
  <div class="maps">
    <div class="pane" id="pb"><div class="map" id="mb"></div>
      <div class="chip"><b>BEFORE</b> <span>· __BEFORE_LABEL__</span></div><div class="cursor" id="cb"></div></div>
    <div class="pane" id="pa"><div class="map" id="ma"></div>
      <div class="chip"><b>AFTER</b> <span>· __AFTER_LABEL__</span><br><span class="__OVERLAY_CLASS__">__OVERLAY_LABEL__</span></div>
      <div class="cursor" id="ca"></div>
      <div class="legend" id="leg"><span class="sw" style="border:1.5px dashed #4ade80"></span>BOUNDARY<br>__LEGEND__</div></div>
  </div>
</div>
<script>
(function(){
  const D = __DATA__;
  const tile = () => L.tileLayer(D.basemap.url, {maxZoom: 19, maxNativeZoom: 18, attribution: D.basemap.attribution});
  const opts = {zoomControl: true, attributionControl: true, zoomSnap: 0.25, preferCanvas: false};
  const mb = L.map('mb', opts), ma = L.map('ma', opts);
  tile().addTo(mb); tile().addTo(ma);

  const bStyle = {color: '#4ade80', weight: 2, dashArray: '6 5', fill: false};
  const ring = {type: 'Feature', geometry: {type: 'Polygon', coordinates: [D.ring]}};
  const bb = L.geoJSON(ring, {style: bStyle}).addTo(mb);
  const ba = L.geoJSON(ring, {style: bStyle}).addTo(ma);

  let ov = null;
  if (D.overlay) {
    ov = L.geoJSON(D.overlay, {style: {color: '#ff6a2b', weight: 1, fillColor: '#ff6a2b', fillOpacity: .65, opacity: .9}}).addTo(ma);
  } else {
    document.getElementById('lol').style.display = 'none';
    document.getElementById('opg').style.display = 'none';
  }

  const bounds = bb.getBounds();
  const fit = () => { mb.fitBounds(bounds, {padding: [30, 30]}); if (!syncOn()) ma.fitBounds(bounds, {padding: [30, 30]}); };

  // --- linked viewports ---
  const syncOn = () => document.getElementById('sync').checked;
  let lock = false;
  function link(src, dst) {
    src.on('move zoom', () => {
      if (lock || !syncOn()) return;
      lock = true; dst.setView(src.getCenter(), src.getZoom(), {animate: false}); lock = false;
    });
  }
  link(mb, ma); link(ma, mb);
  document.getElementById('sync').onchange = () => { if (syncOn()) ma.setView(mb.getCenter(), mb.getZoom(), {animate: false}); };

  // --- mirrored cursor so the same spot is easy to find on both dates ---
  function mirror(src, dst, el) {
    src.on('mousemove', e => { if (!syncOn()) return; const p = dst.latLngToContainerPoint(e.latlng);
      el.style.display = 'block'; el.style.left = p.x + 'px'; el.style.top = p.y + 'px'; });
    src.on('mouseout', () => { el.style.display = 'none'; });
  }
  mirror(mb, ma, document.getElementById('ca')); mirror(ma, mb, document.getElementById('cb'));

  // --- layers ---
  document.getElementById('lb').onchange = e => { [[mb, bb], [ma, ba]].forEach(([m, l]) => e.target.checked ? l.addTo(m) : m.removeLayer(l)); };
  if (ov) {
    document.getElementById('lo').onchange = e => e.target.checked ? ov.addTo(ma) : ma.removeLayer(ov);
    document.getElementById('op').oninput = e => { const v = e.target.value / 100; ov.setStyle({fillOpacity: v, opacity: Math.min(1, v + .25)}); };
  }
  document.getElementById('fit').onclick = fit;

  // --- narrow screens: toggle Before/After at the same position ---
  let showing = 'before';
  const pb = document.getElementById('pb'), pa = document.getElementById('pa'), sw = document.getElementById('swap');
  function applyNarrow() {
    const narrow = matchMedia('(max-width:760px)').matches;
    pb.classList.toggle('hide', narrow && showing === 'after');
    pa.classList.toggle('hide', narrow && showing === 'before');
    sw.textContent = 'Show: ' + (showing === 'before' ? 'After' : 'Before');
    setTimeout(() => { mb.invalidateSize(); ma.invalidateSize(); }, 0);
  }
  sw.onclick = () => {
    const from = showing === 'before' ? mb : ma, to = showing === 'before' ? ma : mb;
    showing = showing === 'before' ? 'after' : 'before';
    applyNarrow(); setTimeout(() => to.setView(from.getCenter(), from.getZoom(), {animate: false}), 10);
  };
  addEventListener('resize', applyNarrow);
  applyNarrow();
  fit();
})();
</script></body></html>
"""


def _js(obj) -> str:
    return json.dumps(obj).replace("</", "<\\/")


def build_compare_html(ring, overlay=None, overlay_ha=None) -> str:
    data = {"ring": ring, "overlay": overlay, "basemap": BASEMAP}
    if overlay is not None:
        overlay_class = "demo"
        overlay_label = f"DEMO OVERLAY · ILLUSTRATIVE ≈ {overlay_ha:,.0f} HA · NOT MODEL OUTPUT"
        legend = '<span class="sw" style="background:#ff6a2b"></span>DEMO CLEARING'
    else:
        overlay_class = ""
        overlay_label = "NO DETECTION RUN"
        legend = ""
    return (
        _TEMPLATE.replace("__DATA__", _js(data))
        .replace("__BEFORE_LABEL__", "UNDATED BASEMAP (PLACEHOLDER)")
        .replace("__AFTER_LABEL__", "UNDATED BASEMAP (PLACEHOLDER)")
        .replace("__OVERLAY_CLASS__", overlay_class)
        .replace("__OVERLAY_LABEL__", overlay_label)
        .replace("__LEGEND__", legend)
    )
