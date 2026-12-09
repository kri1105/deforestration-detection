"""Geometry helpers for forest selections (lon/lat rings, WGS84)."""
import math

try:
    from shapely.geometry import Polygon as _ShapelyPolygon
except Exception:  # shapely is optional for validation
    _ShapelyPolygon = None

# Initial local-demo limit. A benchmark starting point, not a satellite limit.
MAX_KM2 = 100.0

EARTH_R_KM = 6371.0088

# Bundled demo selection: forest frontier in Rondônia, Brazil.
DEMO_FOREST = {
    "name": "Rondônia frontier (demo)",
    "ring": [
        [-62.8290, -10.8280],
        [-62.7980, -10.8235],
        [-62.7715, -10.8300],
        [-62.7700, -10.8560],
        [-62.7790, -10.8735],
        [-62.8120, -10.8760],
        [-62.8300, -10.8610],
        [-62.8290, -10.8280],
    ],
}


def open_ring(ring):
    """Return the ring without a duplicated closing vertex."""
    pts = [list(map(float, p[:2])) for p in ring or []]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def polygon_area_km2(ring):
    """Approximate area via a local equirectangular projection (fine for <~100 km)."""
    pts = open_ring(ring)
    if len(pts) < 3:
        return 0.0
    lat0 = math.radians(sum(p[1] for p in pts) / len(pts))
    kx = math.radians(1) * EARTH_R_KM * math.cos(lat0)
    ky = math.radians(1) * EARTH_R_KM
    xy = [(p[0] * kx, p[1] * ky) for p in pts]
    s = 0.0
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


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
        return False, f"Selection is {area:,.0f} km². The current limit is {MAX_KM2:.0f} km².", area
    return True, "Boundary is valid.", area


def bbox(ring):
    pts = open_ring(ring)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def demo_clearing(ring):
    """Illustrative 'fishbone' clearing for the demo forest only. NOT model output."""
    x0, y0, x1, y1 = bbox(ring)
    w, h = x1 - x0, y1 - y0

    def rect(ax, ay, bx, by):
        return [[ax, ay], [bx, ay], [bx, by], [ax, by], [ax, ay]]

    feats = []
    sx = x0 + 0.62 * w
    feats.append(rect(sx, y0 + 0.14 * h, sx + 0.035 * w, y1 - 0.12 * h))  # road spine
    for i in range(6):
        ry = y0 + (0.2 + i * 0.11) * h
        length = (0.16 + 0.05 * (i % 3)) * w
        side = -1 if i % 2 == 0 else 1
        if side < 0:
            feats.append(rect(sx - length, ry, sx, ry + 0.045 * h))
        else:
            feats.append(rect(sx + 0.035 * w, ry, sx + 0.035 * w + length * 0.7, ry + 0.045 * h))
    area_ha = sum(polygon_area_km2(f) for f in feats) * 100
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [f]}}
            for f in feats
        ],
    }
    return geojson, area_ha
