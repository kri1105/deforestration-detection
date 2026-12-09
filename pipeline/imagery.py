"""Dated Sentinel-2 L2A observations from Microsoft Planetary Computer.

Pure Python (no Streamlit, no torch) so the UI, the scheduled monitor and tests can
share it. Only small raster windows over the selected forest are read, on a coarse
"coverage grid" (≤ MAX_GRID_PX on a side), so finding imagery stays fast even for
large selections. Full-resolution reads are left to the analysis step (Milestone 4).

Terminology
  item         one STAC item = one MGRS tile on one date.
  observation  all items acquired by the same satellite on the same UTC date; a forest
               that straddles tiles is covered by several items of one observation.
  observed     inside the forest and inside the tile footprint with data (SCL != 0).
  clear        observed and not cloud / cloud shadow / cirrus / defective (SCL classes).
  shared clear clear on BOTH dates: the only pixels a later comparison can use.
"""
from __future__ import annotations

import base64
import io
import math
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import rasterio
import requests
from affine import Affine
from PIL import Image, ImageDraw
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.warp import calculate_default_transform, reproject, transform_bounds, transform_geom
from rasterio.windows import Window, from_bounds

STAC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS_TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-2-l2a"
COLLECTION = "sentinel-2-l2a"
ATTRIBUTION = "Contains modified Copernicus Sentinel data, processed by ESA · via Microsoft Planetary Computer"

# Sentinel-2 Scene Classification (SCL) classes counted as a clear view of the ground.
#  2 dark area · 4 vegetation · 5 bare soil · 6 water · 11 snow/ice
# Excluded: 0 no data · 1 saturated/defective · 3 cloud shadow · 7 unclassified
#           (mostly cloud edges in the tropics) · 8/9 cloud · 10 cirrus
SCL_CLEAR = (2, 4, 5, 6, 11)
SCL_CLOUDY = (3, 7, 8, 9, 10)
# SCL misses the soft edges of small cumulus clouds; pixels this close to a cloud or
# shadow are not counted as clear either.
CLOUD_BUFFER_M = 60.0

MAX_GRID_PX = 512          # coverage grid size cap (pixels per side)
MIN_GRID_RES = 20.0        # metres — native SCL resolution
MIN_SHARED = 0.60          # a pair below this shared-clear fraction is flagged
MIN_USABLE = 0.20          # an observation below this clear fraction is "too cloudy"

GDAL_ENV = dict(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
    GDAL_HTTP_MERGE_CONSECUTIVE_RANGES="YES",
    GDAL_HTTP_MULTIPLEX="YES",
    GDAL_HTTP_MAX_RETRY="3",
    GDAL_HTTP_RETRY_DELAY="1",
    VSI_CACHE="TRUE",
)


# reproject() between in-memory arrays always receives explicit transforms; GDAL's
# "no geotransform" warning for the anonymous MEM datasets is spurious.
warnings.filterwarnings("ignore", category=rasterio.errors.NotGeoreferencedWarning)


class CatalogUnavailable(RuntimeError):
    """The STAC catalog, token service or tile service could not be reached."""


# ---------------------------------------------------------------------------
# Catalog access
# ---------------------------------------------------------------------------
_token_lock = threading.Lock()
_tokens: dict = {}     # collection -> (token, expires)


def _sas_token(collection: str = COLLECTION) -> str:
    with _token_lock:
        tok, exp = _tokens.get(collection, (None, 0.0))
        if tok and time.time() < exp - 300:
            return tok
        try:
            r = requests.get(SAS_TOKEN.rsplit("/", 1)[0] + f"/{collection}", timeout=20)
            r.raise_for_status()
            tok = r.json()["token"]
        except (requests.RequestException, ValueError, KeyError) as e:
            raise CatalogUnavailable(f"Could not obtain a data-access token: {e}") from e
        _tokens[collection] = (tok, time.time() + 45 * 60)   # tokens last ~1 h; refresh early
        return tok


def _signed(href: str, collection: str = COLLECTION) -> str:
    return f"/vsicurl/{href}?{_sas_token(collection)}"


def stac_search(body: dict, timeout: int = 45) -> list[dict]:
    """Raw STAC item search (any collection)."""
    try:
        r = requests.post(STAC_SEARCH, json=body, timeout=timeout)
        r.raise_for_status()
        return r.json().get("features", [])
    except (requests.RequestException, ValueError) as e:
        raise CatalogUnavailable(f"Catalog search failed: {e}") from e


def _polygon(ring) -> dict:
    return {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}


def search_items(ring, start: date, end: date, max_cloud: float, sort_field: str,
                 direction: str, limit: int) -> list[dict]:
    body = {
        "collections": [COLLECTION],
        "intersects": _polygon(ring),
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": max_cloud}},
        "sortby": [{"field": sort_field, "direction": direction}],
        "limit": limit,
    }
    feats = stac_search(body)
    items = []
    for f in feats:
        p, a = f["properties"], f["assets"]
        if "SCL" not in a or "visual" not in a:
            continue
        items.append({
            "id": f["id"],
            "datetime": p["datetime"],
            "date": p["datetime"][:10],
            "platform": p.get("platform", "sentinel-2").upper().replace("SENTINEL-", "S"),
            "cloud": float(p.get("eo:cloud_cover", float("nan"))),
            "mgrs": p.get("s2:mgrs_tile", ""),
            "scl": a["SCL"]["href"],
            "visual": a["visual"]["href"],
            "tilejson": a.get("tilejson", {}).get("href"),
            "baseline": p.get("s2:processing_baseline", ""),
            "epsg": p.get("proj:epsg"),
            "bands": {b: a[b]["href"] for b in ("B02", "B03", "B04", "B08") if b in a},
        })
    return items


def group_observations(items: list[dict]) -> list[dict]:
    """Merge items from the same satellite and UTC date into one observation."""
    groups: dict[str, dict] = {}
    for it in items:
        key = f"{it['date']}·{it['platform']}"
        g = groups.setdefault(key, {"key": key, "date": it["date"], "platform": it["platform"], "items": []})
        if all(x["id"] != it["id"] for x in g["items"]):
            g["items"].append(it)
    for g in groups.values():
        g["scene_cloud"] = float(np.nanmean([i["cloud"] for i in g["items"]]))
        g["ids"] = [i["id"] for i in g["items"]]
    return sorted(groups.values(), key=lambda g: g["date"], reverse=True)


# ---------------------------------------------------------------------------
# Coverage grid
# ---------------------------------------------------------------------------
@dataclass
class Grid:
    crs: str
    transform: Affine
    width: int
    height: int
    res: float
    inside: np.ndarray          # bool mask of pixels inside the forest boundary

    @property
    def bounds(self):
        left, top = self.transform.c, self.transform.f
        return left, top - self.height * self.res, left + self.width * self.res, top


def make_grid(ring, max_px: int = MAX_GRID_PX, res: float | None = None) -> Grid:
    """UTM grid covering the ring. `res` fixes the pixel size (e.g. 10 m for analysis);
    otherwise it is chosen so the grid is at most `max_px` on a side."""
    lons = [p[0] for p in ring]
    lats = [p[1] for p in ring]
    lon_c, lat_c = (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2
    zone = int((lon_c + 180) // 6) + 1
    crs = f"EPSG:{(32600 if lat_c >= 0 else 32700) + zone}"
    geom = transform_geom("EPSG:4326", crs, _polygon(ring))
    xs = [c[0] for c in geom["coordinates"][0]]
    ys = [c[1] for c in geom["coordinates"][0]]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    res = float(res) if res else max(MIN_GRID_RES, math.ceil(span / max_px))
    left = math.floor(min(xs) / res) * res
    top = math.ceil(max(ys) / res) * res
    width = max(1, math.ceil((max(xs) - left) / res))
    height = max(1, math.ceil((top - min(ys)) / res))
    transform = Affine(res, 0, left, 0, -res, top)
    inside = geometry_mask([geom], (height, width), transform, invert=True)
    return Grid(crs, transform, width, height, float(res), inside)


def _read_into_grid(href: str, grid: Grid, bands: list[int], resampling: Resampling,
                    dtype="uint8", collection: str = COLLECTION) -> np.ndarray:
    """Read only the window covering the grid, at roughly grid resolution, and warp it
    onto the grid. Pixels outside the item's footprint stay 0 (= no data)."""
    out = np.zeros((len(bands), grid.height, grid.width), dtype=dtype)
    with rasterio.Env(**GDAL_ENV), rasterio.open(_signed(href, collection)) as src:
        b = transform_bounds(grid.crs, src.crs, *grid.bounds, densify_pts=21)
        w = from_bounds(*b, transform=src.transform)
        c0, r0 = max(0, math.floor(w.col_off)), max(0, math.floor(w.row_off))
        c1 = min(src.width, math.ceil(w.col_off + w.width))
        r1 = min(src.height, math.ceil(w.row_off + w.height))
        if c1 <= c0 or r1 <= r0:
            return out                                  # forest is outside this tile
        win = Window(c0, r0, c1 - c0, r1 - r0)
        src_res_m = src.res[0] * (111_320.0 if src.crs.is_geographic else 1.0)
        factor = max(1.0, grid.res / src_res_m)         # never upsample on read
        oh, ow = max(1, round(win.height / factor)), max(1, round(win.width / factor))
        arr = src.read(bands, window=win, out_shape=(len(bands), oh, ow), resampling=resampling)
        src_tf = src.window_transform(win) * Affine.scale(win.width / ow, win.height / oh)
        for i in range(len(bands)):
            reproject(arr[i], out[i], src_transform=src_tf, src_crs=src.crs, src_nodata=0,
                      dst_transform=grid.transform, dst_crs=grid.crs, dst_nodata=0,
                      resampling=resampling)
    return out


# ---------------------------------------------------------------------------
# Measuring observations
# ---------------------------------------------------------------------------
def measure_observations(observations: list[dict], grid: Grid, workers: int = 8) -> None:
    """Attach observed/clear masks and fractions (relative to the forest) in place."""
    tasks = [(o, it) for o in observations for it in o["items"]]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(lambda t: _read_into_grid(t[1]["scl"], grid, [1], Resampling.nearest)[0], tasks))
    n_inside = max(1, int(grid.inside.sum()))
    for o in observations:
        o["observed"] = np.zeros((grid.height, grid.width), bool)
        o["clear"] = np.zeros((grid.height, grid.width), bool)
    buffer_px = int(round(CLOUD_BUFFER_M / grid.res))
    for (o, _), scl in zip(tasks, results):
        o["observed"] |= scl != 0
        o["clear"] |= np.isin(scl, SCL_CLEAR) & ~_dilate(np.isin(scl, SCL_CLOUDY), buffer_px)
    for o in observations:
        o["observed"] &= grid.inside
        o["clear"] &= grid.inside
        o["observed_frac"] = float(o["observed"].sum() / n_inside)
        o["clear_frac"] = float(o["clear"].sum() / n_inside)


def _dilate(mask: np.ndarray, r: int) -> np.ndarray:
    """Binary dilation with a (2r+1)² square, numpy only."""
    if r <= 0 or not mask.any():
        return mask
    p = np.pad(mask, r)
    out = np.zeros_like(mask)
    h, w = mask.shape
    for dy in range(2 * r + 1):
        for dx in range(2 * r + 1):
            out |= p[dy:dy + h, dx:dx + w]
    return out


def shared_clear(a: dict, b: dict, grid: Grid) -> float:
    return float((a["clear"] & b["clear"]).sum() / max(1, int(grid.inside.sum())))


def suggest_pair(baseline: list[dict], recent: list[dict], grid: Grid):
    """Latest usable recent observation, paired with the baseline that shares the most
    clear forest with it. Returns (baseline_key, later_key, shared) or None."""
    base_ok = [b for b in baseline if b["clear_frac"] >= MIN_USABLE]
    rec_ok = sorted([r for r in recent if r["clear_frac"] >= MIN_USABLE], key=lambda r: r["date"], reverse=True)
    best = None
    for r in rec_ok:
        for b in base_ok:
            s = shared_clear(b, r, grid)
            if best is None or s > best[2]:
                best = (b["key"], r["key"], s)
        if best and best[2] >= MIN_SHARED:
            return best            # newest recent date that reaches the threshold
    return best


def find_imagery(ring, baseline_year: int, today: date, recent_days: int = 180,
                 per_window: int = 16) -> dict:
    """Search both windows, measure clear coverage inside the forest and suggest a pair.

    status: "ok" | "low_shared" | "too_cloudy" | "no_scenes"
    Raises CatalogUnavailable when the catalog cannot be reached (never cached as a result).
    """
    recent_items = search_items(ring, today - timedelta(days=recent_days), today, 80,
                                "properties.datetime", "desc", per_window)
    base_items = search_items(ring, date(baseline_year, 1, 1), date(baseline_year, 12, 31), 50,
                              "properties.eo:cloud_cover", "asc", per_window)
    result = {"grid": None, "baseline": [], "recent": [], "suggestion": None,
              "baseline_year": baseline_year, "recent_days": recent_days, "today": today.isoformat()}
    if not recent_items or not base_items:
        which = []
        if not base_items:
            which.append(f"in {baseline_year}")
        if not recent_items:
            which.append(f"in the last {recent_days} days")
        result.update(status="no_scenes",
                      message="No Sentinel-2 scenes intersect this forest " + " or ".join(which) + ".")
        return result

    grid = make_grid(ring)
    baseline = group_observations(base_items)
    recent = group_observations(recent_items)
    try:
        measure_observations(baseline + recent, grid)
    except rasterio.errors.RasterioIOError as e:
        raise CatalogUnavailable(f"Could not read Sentinel-2 data: {e}") from e

    result.update(grid=grid, baseline=baseline, recent=recent)
    sug = suggest_pair(baseline, recent, grid)
    result["suggestion"] = sug
    if sug is None:
        best_b = max((b["clear_frac"] for b in baseline), default=0)
        best_r = max((r["clear_frac"] for r in recent), default=0)
        result.update(status="too_cloudy", message=(
            f"Every observation is too cloudy over this forest (best clear view: "
            f"{best_b:.0%} in {baseline_year}, {best_r:.0%} recently)."))
    elif sug[2] < MIN_SHARED:
        result.update(status="low_shared", message=(
            f"The best pair only shares {sug[2]:.0%} clear forest — the two dates see "
            f"different parts of it. Change detection would cover {sug[2]:.0%} of the area."))
    else:
        result.update(status="ok", message=f"Suggested pair shares {sug[2]:.0%} clear forest.")
    return result


# ---------------------------------------------------------------------------
# Previews and map layers
# ---------------------------------------------------------------------------
def render_preview(obs: dict, grid: Grid, ring) -> Image.Image:
    """True-colour preview of the forest on the coverage grid, from the observation's
    own 'visual' asset (not the basemap). Outside the boundary is dimmed."""
    rgb = np.zeros((3, grid.height, grid.width), np.uint8)
    for it in obs["items"]:
        part = _read_into_grid(it["visual"], grid, [1, 2, 3], Resampling.bilinear)
        empty = rgb.sum(0) == 0
        rgb[:, empty] = part[:, empty]
    img = np.moveaxis(rgb, 0, -1).astype(np.float32)
    img[~grid.inside] *= 0.35
    im = Image.fromarray(img.clip(0, 255).astype(np.uint8))
    geom = transform_geom("EPSG:4326", grid.crs, _polygon(ring))
    inv = ~grid.transform
    pts = [tuple(inv * (x, y)) for x, y in geom["coordinates"][0]]
    ImageDraw.Draw(im).line(pts, fill=(74, 222, 128), width=max(1, grid.width // 256))
    return im


def mask_overlay(mask: np.ndarray, grid: Grid, rgba=(226, 232, 240, 150)) -> dict:
    """Reproject a boolean mask to EPSG:4326 and return {url: data-URI PNG, bounds}."""
    src = mask.astype(np.uint8)
    tf, w, h = calculate_default_transform(grid.crs, "EPSG:4326", grid.width, grid.height, *grid.bounds)
    dst = np.zeros((h, w), np.uint8)
    reproject(src, dst, src_transform=grid.transform, src_crs=grid.crs,
              dst_transform=tf, dst_crs="EPSG:4326", resampling=Resampling.nearest)
    out = np.zeros((h, w, 4), np.uint8)
    out[dst == 1] = rgba
    buf = io.BytesIO()
    Image.fromarray(out, "RGBA").save(buf, "PNG", optimize=True)
    west, north = tf.c, tf.f
    east, south = west + w * tf.a, north + h * tf.e
    return {"url": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
            "bounds": [[south, west], [north, east]]}


def tile_url(item: dict) -> str:
    """XYZ tile URL template for one item's true-colour asset (Planetary Computer tiler)."""
    if not item.get("tilejson"):
        raise CatalogUnavailable(f"No tile service for {item['id']}")
    try:
        r = requests.get(item["tilejson"], timeout=20)
        r.raise_for_status()
        return r.json()["tiles"][0]
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        raise CatalogUnavailable(f"Tile service unavailable for {item['id']}: {e}") from e
