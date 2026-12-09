"""Datasets of real Sentinel-2 windows with WorldCover labels (built by tools/build_dataset.py).

No resizing anywhere: training uses random 256×256 crops at native 10 m; evaluation
tiles each window without overlap. Pixels labelled 255 (cloud / shadow / no data /
unlabelled) are excluded from the loss and metrics through a per-pixel mask.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from pipeline.s2 import NODATA_SCALED, normalize

IGNORE = 255


def load_regions(data_dir, split):
    """[(name, refl int16 [C,H,W], label uint8 [H,W])] for one split."""
    out = []
    for js in sorted(Path(data_dir).glob("*.json")):
        meta = json.loads(js.read_text())
        if meta.get("status") != "ok" or meta.get("split") != split:
            continue
        d = np.load(js.with_suffix(".npz"))
        out.append((meta["name"], d["refl"], d["label"]))
    return out


def band_stats(regions, max_px=2_000_000, seed=0):
    """Per-band mean/std of reflectance over valid pixels (training split only)."""
    rng = np.random.default_rng(seed)
    samples = []
    per = max(1, max_px // max(1, len(regions)))
    for _, refl, _ in regions:
        valid = (refl != NODATA_SCALED).all(0)
        idx = np.flatnonzero(valid)
        if idx.size == 0:
            continue
        pick = rng.choice(idx, size=min(per, idx.size), replace=False)
        samples.append(refl.reshape(refl.shape[0], -1)[:, pick].astype(np.float32) / 10000.0)
    s = np.concatenate(samples, 1)
    return s.mean(1).tolist(), (s.std(1) + 1e-6).tolist()


class DataAugmentation:
    """Label-preserving geometric + radiometric augmentation.

    Rotations are multiples of 90° and flips, so no pixel is invented (arbitrary-angle
    rotation would need fill values that the old code labelled as non-forest).
    Brightness jitter scales reflectance, i.e. it acts *before* normalisation.
    """

    def __init__(self, brightness=0.10, band_jitter=0.03, seed=None):
        self.brightness = brightness
        self.band_jitter = band_jitter
        self.rng = np.random.default_rng(seed)

    def __call__(self, refl, label):
        k = int(self.rng.integers(4))
        refl, label = np.rot90(refl, k, axes=(1, 2)), np.rot90(label, k)
        if self.rng.random() < 0.5:
            refl, label = refl[:, :, ::-1], label[:, ::-1]
        valid = (refl != NODATA_SCALED).all(0)
        scale = (1 + self.rng.uniform(-self.brightness, self.brightness)) * \
            (1 + self.rng.uniform(-self.band_jitter, self.band_jitter, size=(refl.shape[0], 1, 1)))
        refl = (refl.astype(np.float32) * scale).round().clip(-1000, 20000).astype(np.int16)
        refl[:, ~valid] = NODATA_SCALED
        # Negative strides from rot90/flip break torch.from_numpy — always copy.
        return np.ascontiguousarray(refl), np.ascontiguousarray(label)


def _to_tensors(refl, label, mean, std):
    x, valid = normalize(refl, mean, std)
    mask = (label != IGNORE) & valid
    y = (label == 1).astype(np.float32)
    return (torch.from_numpy(np.ascontiguousarray(x)),
            torch.from_numpy(y[None]),
            torch.from_numpy(mask[None].astype(np.float32)))


class RandomCropDataset(Dataset):
    """Training: `samples_per_region` random crops per region per epoch."""

    def __init__(self, regions, mean, std, crop=256, samples_per_region=96,
                 augment: DataAugmentation | None = None, max_ignore=0.5, seed=0):
        self.regions, self.mean, self.std = regions, mean, std
        self.crop, self.n, self.augment, self.max_ignore = crop, samples_per_region, augment, max_ignore
        self.rng = np.random.default_rng(seed)

    def __len__(self):
        return len(self.regions) * self.n

    def __getitem__(self, i):
        _, refl, label = self.regions[i % len(self.regions)]
        h, w = label.shape
        for _ in range(20):
            r, c = self.rng.integers(0, h - self.crop + 1), self.rng.integers(0, w - self.crop + 1)
            lab = label[r:r + self.crop, c:c + self.crop]
            if (lab == IGNORE).mean() <= self.max_ignore:
                break
        rf = refl[:, r:r + self.crop, c:c + self.crop]
        if self.augment:
            rf, lab = self.augment(rf, lab)
        return _to_tensors(rf, lab, self.mean, self.std)


class TiledDataset(Dataset):
    """Evaluation: non-overlapping tiles; tiles that are almost all ignore are skipped."""

    def __init__(self, regions, mean, std, tile=256, max_ignore=0.9):
        self.items = []
        for ri, (_, _, label) in enumerate(regions):
            h, w = label.shape
            for r in range(0, h - tile + 1, tile):
                for c in range(0, w - tile + 1, tile):
                    if (label[r:r + tile, c:c + tile] == IGNORE).mean() <= max_ignore:
                        self.items.append((ri, r, c))
        self.regions, self.mean, self.std, self.tile = regions, mean, std, tile

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        ri, r, c = self.items[i]
        _, refl, label = self.regions[ri]
        t = self.tile
        return _to_tensors(refl[:, r:r + t, c:c + t], label[r:r + t, c:c + t], self.mean, self.std)


def get_data_loaders(data_dir, mean, std, batch_size=16, crop=256, samples_per_region=96,
                     num_workers=0, seed=0):
    train = load_regions(data_dir, "train")
    val = load_regions(data_dir, "val")
    if not train or not val:
        raise FileNotFoundError(f"No train/val regions in {data_dir}. Run: python -m tools.build_dataset")
    train_ds = RandomCropDataset(train, mean, std, crop, samples_per_region, DataAugmentation(seed=seed), seed=seed)
    val_ds = TiledDataset(val, mean, std, crop)
    return (DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=num_workers, drop_last=True),
            DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=num_workers))
