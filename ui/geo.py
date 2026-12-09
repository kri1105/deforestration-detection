"""Geometry helpers for forest selections (lon/lat rings, WGS84)."""
import math
from pathlib import Path

try:
    from shapely.geometry import Polygon as _ShapelyPolygon
except Exception:  # shapely is optional for validation
    _ShapelyPolygon = None

EARTH_R_KM = 6371.0088
DEFAULT_MAX_KM2 = 10_000.0   # ≈ one Sentinel-2 tile (110 km × 110 km ≈ 12,100 km²)


def _load_max_km2():
    """Read selection.max_area_km2 from config.yaml; fall back to the default."""
    try:
        import yaml
        cfg = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text()) or {}
        return float(cfg.get("selection", {}).get("max_area_km2", DEFAULT_MAX_KM2))
    except Exception:
        return DEFAULT_MAX_KM2


# A processing-cost guard, not a satellite limit. Change it in config.yaml.
MAX_KM2 = _load_max_km2()

# Bundled demo selection: active clearing frontier near Ponta do Abunã on the
# Amazonas–Rondônia border, Brazil. Forest blocks visible in 2018 Sentinel-2 imagery
# are pasture by 2026.
DEMO_FOREST = {
    "name": "Ponta do Abunã frontier (demo)",
    "baseline_year": 2018,
    "ring": [
        [-65.7300, -9.2200],
        [-65.6980, -9.2180],
        [-65.6700, -9.2230],
        [-65.6690, -9.2520],
        [-65.6760, -9.2800],
        [-65.7050, -9.2810],
        [-65.7310, -9.2760],
        [-65.7320, -9.2480],
        [-65.7300, -9.2200],
    ],
}


def open_ring(ring):
    """Return the ring without a duplicated closing vertex."""
    pts = [list(map(float, p[:2])) for p in ring or []]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def polygon_area_km2(ring):
    """Spherical polygon area (Chamberlain & Duquette, 2007).

    Accurate to well under 1% for selections up to thousands of km², unlike a flat
    local projection whose error grows with size and latitude span.
    """
    pts = open_ring(ring)
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for (lon1, lat1), (lon2, lat2) in zip(pts, pts[1:] + pts[:1]):
        dlon = math.radians(lon2 - lon1)
        dlon = (dlon + math.pi) % (2 * math.pi) - math.pi   # handle the antimeridian
        s += dlon * (2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2)))
    return abs(s) * EARTH_R_KM ** 2 / 2.0


def validate_ring(ring):
    """Return (ok, message, area_km2)."""
    pts = open_ring(ring)
    if len(pts) < 3:
        return False, "Draw at least three vertices.", 0.0
    for lon, lat in pts:
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            return False, "Boundary has coordinates outside the valid range.", 0.0
    if _ShapelyPolygon is not None and not _ShapelyPolygon(pts).is_valid:
        return False, "Boundary crosses itself. Drag a vertex to fix it.", 0.0
    area = polygon_area_km2(pts)
    if area <= 0.001:
        return False, "Boundary is too small to analyse.", area
    if area > MAX_KM2:
        return False, f"Selection is {area:,.0f} km². The limit is {MAX_KM2:,.0f} km² (config.yaml → selection.max_area_km2).", area
    return True, "Boundary is valid.", area

