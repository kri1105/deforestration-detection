"""Before/after comparison workspace: one Leaflet component holding two linked maps.

Each pane shows the *specific dated Sentinel-2 observation* chosen for that side (all of
its tiles), never the navigation basemap unless the user switches that layer on.
Panning, zooming, layer toggles and opacity all live in the browser, so they never
trigger a Streamlit rerun (and never rerun any analysis).
"""
import json

BASEMAP = {
    "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "attribution": "Undated basemap © Esri, Maxar, Earthstar Geographics",
}

_TEMPLATE = r"""
<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;500&family=JetBrains+Mono:wght@400;500&display=swap">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
:root{--line:rgba(180,255,210,.14);--line2:rgba(180,255,210,.3);--text:#e9f1ec;--muted:#7f948a;--green:#4ade80;--loss:#ff6a2b;
      --mono:'JetBrains Mono',ui-monospace,monospace;--sans:'Inter Tight',system-ui,sans-serif}
html,body{margin:0;height:100%;background:#050706;color:var(--text);font-family:var(--sans)}
#app{display:flex;flex-direction:column;height:100%;border:1px dashed var(--line2);box-sizing:border-box}
.bar{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;padding:10px 12px;border-bottom:1px dashed var(--line);
     font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;color:var(--muted);text-transform:uppercase}
.bar .grp{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.bar label{display:flex;gap:6px;align-items:center;cursor:pointer;color:var(--text)}
.bar input[type=checkbox]{accent-color:#4ade80}
.bar input[type=range]{accent-color:#4ade80;width:100px}
button{font-family:var(--mono);font-size:10.5px;letter-spacing:.13em;text-transform:uppercase;background:transparent;
       color:var(--text);border:1px dashed var(--line2);padding:6px 10px;cursor:pointer}
button:hover{border-color:var(--green);color:var(--green)}
.narrow{display:none}
.plabel{color:var(--text);min-width:150px;text-align:center}
.plabel i{font-style:normal;color:var(--loss)}
.keys{font-size:9.5px;color:var(--muted);opacity:.8}
.maps{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line);min-height:0}
.pane{position:relative;background:#000;min-height:0}
.pane>div.map{position:absolute;inset:0}
.chip{position:absolute;left:10px;top:10px;z-index:500;font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;
      background:rgba(5,7,6,.86);border:1px solid var(--line2);padding:7px 10px;line-height:1.6;pointer-events:none;max-width:calc(100% - 40px)}
.chip b{color:var(--text);font-weight:500}.chip span{color:var(--muted)}.chip i{font-style:normal;color:var(--green)}
.legend{position:absolute;right:10px;bottom:24px;z-index:500;font-family:var(--mono);font-size:10px;letter-spacing:.1em;
      background:rgba(5,7,6,.86);border:1px solid var(--line2);padding:7px 9px;line-height:1.8;color:var(--muted)}
.sw{display:inline-block;width:10px;height:10px;margin-right:6px;vertical-align:-1px}
.leaflet-container{background:#000;font-family:var(--sans)}
.leaflet-control-attribution{background:rgba(5,7,6,.75)!important;color:#8a9a92!important;font-size:9px;max-width:70%}
.leaflet-control-attribution a{color:#a7b8af!important}
.leaflet-bar a{background:#0a0f0c;color:var(--text);border-color:var(--line)!important}
.cursor{position:absolute;width:14px;height:14px;margin:-7px 0 0 -7px;z-index:600;pointer-events:none;display:none}
.cursor:before,.cursor:after{content:"";position:absolute;background:#fff;box-shadow:0 0 3px #000}
.cursor:before{left:6px;top:0;width:2px;height:14px}.cursor:after{top:6px;left:0;height:2px;width:14px}
@media(max-width:760px){.maps{grid-template-columns:1fr}.pane.hide{display:none}.narrow{display:inline-block}}
</style></head><body>
<div id="app">
  <div class="bar">
    <div class="grp"><button id="fit">Fit to boundary</button><button id="swap" class="narrow">Show: After</button></div>
    <div class="grp">Layers
      <label><input type="checkbox" id="lb" checked>Boundary</label>
      <label id="lchl"><input type="checkbox" id="lch" checked>Possible loss / gain</label>
      <label><input type="checkbox" id="lc" checked>Not clear</label>
      <label><input type="checkbox" id="lm">Undated basemap</label>
    </div>
    <div class="grp">Opacity <input type="range" id="op" min="0" max="100" value="55"></div>
    <div class="grp" id="pnav">Loss patch <button id="pprev" title="Previous patch ( [ )">‹</button>
      <span id="plabel" class="plabel">click a patch</span><button id="pnext" title="Next patch ( ] )">›</button></div>
    <div class="grp"><label><input type="checkbox" id="sync" checked>Link views</label>
      <span class="keys" id="keys">Keys: O overlay · [ ] patches</span></div>
  </div>
  <div class="maps">
    <div class="pane" id="pb"><div class="map" id="mb"></div><div class="chip" id="chb"></div><div class="cursor" id="cb"></div></div>
    <div class="pane" id="pa"><div class="map" id="ma"></div><div class="chip" id="cha"></div><div class="cursor" id="ca"></div>
      <div class="legend"><span class="sw" style="border:1.5px dashed #4ade80"></span>BOUNDARY<br>
        <span id="legch"><span class="sw" style="background:#ff6a2b"></span>POSSIBLE LOSS<br>
        <span class="sw" style="background:#38bdf8"></span>POSSIBLE GAIN<br></span>
        <span class="sw" style="background:rgba(226,232,240,.75)"></span>CLOUD / SHADOW / NO DATA</div></div>
  </div>
</div>
<script>
(function(){
  const D = __DATA__;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  // Zoom buttons top-right so they never cover the date chip (top-left).
  const opts = {zoomControl: false, attributionControl: true, zoomSnap: 0.25, minZoom: 6, maxZoom: 18};
  const mb = L.map('mb', opts), ma = L.map('ma', opts);
  const sides = [[mb, D.before, 'BEFORE', 'chb'], [ma, D.after, 'AFTER', 'cha']];
  const ring = {type: 'Feature', geometry: {type: 'Polygon', coordinates: [D.ring]}};
  const bStyle = {color: '#4ade80', weight: 2, dashArray: '6 5', fill: false};
  const L_ = {base: [], bound: [], cloud: [], change: []};

  sides.forEach(([m, obs, label, chipId]) => {
    m.createPane('basemap'); m.getPane('basemap').style.zIndex = 150;
    L_.base.push(L.tileLayer(D.basemap.url, {pane: 'basemap', maxNativeZoom: 18, attribution: D.basemap.attribution}));
    obs.tiles.forEach(url => L.tileLayer(url, {maxNativeZoom: 17, attribution: D.attribution}).addTo(m));
    L.control.zoom({position: 'topright'}).addTo(m);
    L_.cloud.push(obs.clouds ? L.imageOverlay(obs.clouds.url, obs.clouds.bounds, {opacity: .55, interactive: false}).addTo(m) : null);
    // The change overlay sits on BOTH dates so a suspected clearing can be checked against each image.
    L_.change.push(D.change ? L.layerGroup([D.change.loss, D.change.gain].map(o =>
      L.imageOverlay(o.url, o.bounds, {opacity: .85, interactive: false}))).addTo(m) : null);
    L_.bound.push(L.geoJSON(ring, {style: bStyle}).addTo(m));
    document.getElementById(chipId).innerHTML =
      `<b>${label}</b> <span>·</span> <b>${esc(obs.date)}</b> <span>· ${esc(obs.platform)} L2A</span><br>` +
      `<span>CLEAR IN FOREST</span> <i>${esc(obs.clear)}</i> <span>· TILES ${esc(obs.tiles_label)}</span>`;
  });

  const bounds = L_.bound[0].getBounds();
  const syncOn = () => document.getElementById('sync').checked;
  const fit = () => { mb.fitBounds(bounds, {padding: [30, 30]}); if (!syncOn()) ma.fitBounds(bounds, {padding: [30, 30]}); };

  // --- linked viewports ---
  let lock = false;
  function link(src, dst) {
    src.on('move zoom', () => {
      if (lock || !syncOn()) return;
      lock = true; dst.setView(src.getCenter(), src.getZoom(), {animate: false}); lock = false;
    });
  }
  link(mb, ma); link(ma, mb);
  document.getElementById('sync').onchange = () => { if (syncOn()) ma.setView(mb.getCenter(), mb.getZoom(), {animate: false}); };

  // --- mirrored cursor: the same ground position on both dates ---
  function mirror(src, dst, el) {
    src.on('mousemove', e => { if (!syncOn()) return; const p = dst.latLngToContainerPoint(e.latlng);
      el.style.display = 'block'; el.style.left = p.x + 'px'; el.style.top = p.y + 'px'; });
    src.on('mouseout', () => { el.style.display = 'none'; });
  }
  mirror(mb, ma, document.getElementById('ca')); mirror(ma, mb, document.getElementById('cb'));

  // --- layers ---
  const maps = [mb, ma];
  const toggle = (arr, on) => arr.forEach((l, i) => { if (!l) return; on ? l.addTo(maps[i]) : maps[i].removeLayer(l); });
  document.getElementById('lb').onchange = e => toggle(L_.bound, e.target.checked);
  document.getElementById('lc').onchange = e => toggle(L_.cloud, e.target.checked);
  document.getElementById('lm').onchange = e => toggle(L_.base, e.target.checked);
  document.getElementById('lch').onchange = e => toggle(L_.change, e.target.checked);
  // Opacity drives the change overlay when there is one, otherwise the cloud layer.
  const opTarget = () => D.change ? L_.change.flatMap(g => g ? g.getLayers() : []) : L_.cloud.filter(Boolean);
  if (D.change) document.getElementById('op').value = 85;
  else { document.getElementById('lchl').style.display = 'none'; document.getElementById('legch').style.display = 'none'; }
  document.getElementById('op').oninput = e => opTarget().forEach(l => l.setOpacity(e.target.value / 100));
  document.getElementById('fit').onclick = fit;

  // --- possible-loss patches: click one, or step through them largest first ---
  const P = (D.patches && D.patches.features) || [];
  const total = D.patch_total || P.length;
  const plabel = document.getElementById('plabel');
  const selLayers = [null, null];
  let sel = -1;
  const fmtHa = v => v >= 100 ? Math.round(v).toLocaleString() : v.toFixed(1);
  function select(i, zoom) {
    if (!P.length) return;
    sel = (i + P.length) % P.length;
    const f = P[sel], p = f.properties;
    maps.forEach((m, k) => {
      if (selLayers[k]) m.removeLayer(selLayers[k]);
      // A white outline that stays when the orange overlay is hidden, so the evidence underneath can be read.
      selLayers[k] = L.geoJSON(f, {style: {color: '#ffffff', weight: 2, dashArray: '4 3', fill: false},
                                   interactive: false}).addTo(m);
    });
    plabel.innerHTML = `#${p.rank}/${total} · <i>${fmtHa(p.area_ha)} ha</i> · ${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}`;
    if (zoom) {
      const [w, s, e, n] = p.bbox, b = [[s, w], [n, e]];
      mb.fitBounds(b, {padding: [70, 70], maxZoom: 16});
      if (!syncOn()) ma.fitBounds(b, {padding: [70, 70], maxZoom: 16});
    }
  }
  if (P.length) {
    maps.forEach(m => L.geoJSON({type: 'FeatureCollection', features: P}, {
      style: {stroke: false, fill: true, fillOpacity: 0},
      onEachFeature: (f, l) => l.on('click', () => select(f.properties.rank - 1, false)),
    }).addTo(m));
    document.getElementById('pprev').onclick = () => select(sel < 0 ? P.length - 1 : sel - 1, true);
    document.getElementById('pnext').onclick = () => select(sel + 1, true);
  } else {
    document.getElementById('pnav').style.display = 'none';
  }
  const lch = document.getElementById('lch');
  addEventListener('keydown', e => {
    if (e.target.tagName === 'INPUT' && e.target.type !== 'checkbox') return;
    if (e.key === 'o' || e.key === 'O') { if (D.change) { lch.checked = !lch.checked; toggle(L_.change, lch.checked); } }
    else if (e.key === ']' && P.length) select(sel + 1, true);
    else if (e.key === '[' && P.length) select(sel < 0 ? P.length - 1 : sel - 1, true);
  });
  if (!D.change) document.getElementById('keys').style.display = 'none';

  // --- narrow screens: one pane, toggle Before/After at the same position ---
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


MAX_MAP_PATCHES = 400      # largest patches made clickable; every patch is still in the export


def build_compare_html(ring, before: dict, after: dict, attribution: str, change: dict | None = None,
                       patches: dict | None = None) -> str:
    """before/after: {date, platform, clear, tiles_label, tiles: [xyz urls], clouds: {url, bounds}}
    change: {"loss": {url, bounds}, "gain": {url, bounds}} from pipeline.change.change_overlay, or None.
    patches: possible-loss FeatureCollection from pipeline.change.loss_patches (largest first)."""
    feats = (patches or {}).get("features", [])
    data = {"ring": ring, "before": before, "after": after, "basemap": BASEMAP,
            "attribution": attribution, "change": change,
            "patches": {"type": "FeatureCollection", "features": feats[:MAX_MAP_PATCHES]} if change else None,
            "patch_total": len(feats)}
    return _TEMPLATE.replace("__DATA__", _js(data))
