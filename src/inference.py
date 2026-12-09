"""Prediction with a trained forest checkpoint.

`ForestModel.predict_proba` runs the U-Net over an arbitrarily large scaled-reflectance
array (pipeline.s2) in overlapping tiles and blends them back onto the SAME pixel grid —
the image is never resized, so the output aligns 1:1 with the input's geotransform.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import torch

from models.unet import UNet
from pipeline.s2 import BANDS, normalize

DEFAULT_CHECKPOINT = Path(__file__).resolve().parent.parent / "models" / "checkpoint" / "forest_unet.pt"


class ForestModel:
    def __init__(self, ckpt: dict, device: str | torch.device = "cpu"):
        if tuple(ckpt["preprocessing"]["bands"]) != BANDS:
            raise ValueError(f"Checkpoint bands {ckpt['preprocessing']['bands']} != pipeline {BANDS}")
        self.meta = {k: v for k, v in ckpt.items() if k != "model_state"}
        self.device = torch.device(device)
        self.model = UNet(**ckpt["model_config"])
        self.model.load_state_dict(ckpt["model_state"])
        self.model.to(self.device).eval()
        pre = ckpt["preprocessing"]
        self.mean, self.std = pre["mean"], pre["std"]
        self.threshold = float(ckpt["threshold"])

    @classmethod
    def load(cls, path=DEFAULT_CHECKPOINT, device="cpu"):
        return cls(torch.load(path, map_location="cpu"), device)

    @torch.no_grad()
    def predict_proba(self, scaled_refl: np.ndarray, tile=512, overlap=64, batch=4) -> np.ndarray:
        """float32 [H, W] forest probability; NaN where the input has no data."""
        x, valid = normalize(scaled_refl, self.mean, self.std)
        c, h, w = x.shape
        step = tile - overlap
        ph = max(tile, int(np.ceil((h - overlap) / step)) * step + overlap)
        pw = max(tile, int(np.ceil((w - overlap) / step)) * step + overlap)
        xp = np.pad(x, ((0, 0), (0, ph - h), (0, pw - w)), mode="reflect" if min(h, w) > 1 else "edge")
        # Smooth blending window so tile seams vanish.
        ramp = np.hanning(tile).astype(np.float32) + 1e-3
        win = np.outer(ramp, ramp)
        acc = np.zeros((ph, pw), np.float32)
        wsum = np.zeros((ph, pw), np.float32)
        coords = [(r, c0) for r in range(0, ph - tile + 1, step) for c0 in range(0, pw - tile + 1, step)]
        for i in range(0, len(coords), batch):
            chunk = coords[i:i + batch]
            xb = torch.from_numpy(np.stack([xp[:, r:r + tile, c0:c0 + tile] for r, c0 in chunk])).to(self.device)
            pb = torch.sigmoid(self.model(xb)).squeeze(1).cpu().numpy()
            for (r, c0), p in zip(chunk, pb):
                acc[r:r + tile, c0:c0 + tile] += p * win
                wsum[r:r + tile, c0:c0 + tile] += win
        prob = (acc / wsum)[:h, :w]
        prob[~valid] = np.nan
        return prob

    def predict_mask(self, scaled_refl: np.ndarray, **kw) -> np.ndarray:
        """uint8 [H, W]: 1 forest · 0 not forest · 255 no data."""
        p = self.predict_proba(scaled_refl, **kw)
        out = (p >= self.threshold).astype(np.uint8)
        out[np.isnan(p)] = 255
        return out

# Change accounting (classes, hectares, patches) lives in pipeline/change.py.
