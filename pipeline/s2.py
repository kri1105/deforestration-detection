"""Sentinel-2 L2A model inputs — ONE definition shared by dataset building, training,
evaluation and inference, so band order and reflectance scaling can never drift apart.

Model input = surface reflectance of BANDS (in this order) on a 10 m grid, computed as
    reflectance = (DN + BOA_ADD_OFFSET) / 10000
where BOA_ADD_OFFSET is -1000 for processing baseline ≥ 04.00 (products from
25 Jan 2022 onward) and 0 before. Forgetting the offset shifts every 2022+ image by
+0.1 reflectance relative to older ones, which a model reads as land-cover change.
Pixels with DN == 0 are no data.

Stored/working representation: int16 "scaled reflectance" = DN + offset (reflectance
× 10000), with NODATA_SCALED marking invalid pixels. The visual (TCI) asset is never
used as model input: it is contrast-stretched 8-bit imagery for display only.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from rasterio.enums import Resampling

from pipeline.imagery import SCL_CLEAR, SCL_CLOUDY, Grid, _dilate, _read_into_grid

BANDS = ("B04", "B03", "B02", "B08")        # red, green, blue, near-infrared (all 10 m)
NODATA_SCALED = -32768
REFLECTANCE_SCALE = 10000.0


def boa_offset(processing_baseline: str) -> int:
    try:
        return -1000 if float(processing_baseline) >= 4.0 else 0
    except (TypeError, ValueError):
        return 0


def read_scaled_reflectance(item: dict, grid: Grid) -> np.ndarray:
    """int16 [len(BANDS), H, W] = DN + offset on `grid`; NODATA_SCALED where no data."""
    offset = boa_offset(item.get("baseline"))
    out = np.full((len(BANDS), grid.height, grid.width), NODATA_SCALED, np.int16)
    with ThreadPoolExecutor(len(BANDS)) as ex:           # bands are separate remote files
        dns = list(ex.map(lambda b: _read_into_grid(item["bands"][b], grid, [1], Resampling.bilinear,
                                                    dtype="uint16")[0], BANDS))
    for i, dn in enumerate(dns):
        valid = dn > 0
        out[i][valid] = np.clip(dn[valid].astype(np.int32) + offset, -1000, 20000).astype(np.int16)
    invalid = (out == NODATA_SCALED).any(0)
    out[:, invalid] = NODATA_SCALED
    return out


def read_clear_mask(item: dict, grid: Grid, buffer_m: float = 60.0) -> np.ndarray:
    """True where the item sees the ground clearly (same rule as the coverage step)."""
    scl = _read_into_grid(item["scl"], grid, [1], Resampling.nearest)[0]
    r = int(round(buffer_m / grid.res))
    return np.isin(scl, SCL_CLEAR) & ~_dilate(np.isin(scl, SCL_CLOUDY), r)


def normalize(scaled: np.ndarray, mean, std) -> tuple[np.ndarray, np.ndarray]:
    """Scaled reflectance → float32 z-scores per band; returns (x, valid_mask)."""
    valid = (scaled != NODATA_SCALED).all(0)
    x = scaled.astype(np.float32) / REFLECTANCE_SCALE
    x = (x - np.asarray(mean, np.float32)[:, None, None]) / np.asarray(std, np.float32)[:, None, None]
    x[:, ~valid] = 0.0
    return x, valid
