"""Train the forest segmentation model on the regional Sentinel-2 / WorldCover dataset.

    python -m tools.build_dataset          # once: download regions into data/regions
    python train.py                        # train; writes models/checkpoint/forest_unet.pt
    python -m tools.evaluate               # held-out test regions → MODEL_CARD.md
    python train.py --smoke                # 1-minute pipeline check on synthetic data

Settings default to config.yaml; command-line flags override them.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch
import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from models.unet import UNet  # noqa: E402
from pipeline.s2 import BANDS, NODATA_SCALED, REFLECTANCE_SCALE  # noqa: E402
from src.data_loader import (DataAugmentation, RandomCropDataset, TiledDataset,  # noqa: E402
                             band_stats, get_data_loaders, load_regions)
from src.training import Trainer, pick_device  # noqa: E402
from tools.regions import FOREST_CLASSES, LABEL_YEAR, REGIONS  # noqa: E402


def load_config(path):
    cfg = yaml.safe_load(Path(path).read_text()) or {}
    t = cfg.get("training", {})
    m = cfg.get("model", {})
    # PyYAML reads "1e-3" (no dot) as a string — always coerce numbers explicitly.
    return {
        "epochs": int(t.get("epochs", 25)),
        "batch_size": int(t.get("batch_size", 16)),
        "lr": float(t.get("learning_rate", 1e-3)),
        "num_workers": int(t.get("num_workers", 0)),
        "samples_per_region": int(t.get("samples_per_region", 96)),
        "crop": int(cfg.get("data", {}).get("image_size", 256)),
        "features": int(m.get("features", 32)),
        "bilinear": bool(m.get("bilinear", True)),
        "checkpoint": str(ROOT / cfg.get("paths", {}).get("checkpoint_dir", "models/checkpoint") / "forest_unet.pt"),
        "data_dir": str(ROOT / "data" / "regions"),
    }


def synthetic_regions(n, seed):
    """Tiny fake regions for --smoke: 'forest' has high NIR and low red."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        label = (rng.random((32, 32)) > 0.5).repeat(16, 0).repeat(16, 1).astype(np.uint8)
        refl = np.where(label[None] == 1, [[[300]], [[500]], [[250]], [[3000]]],
                        [[[1200]], [[1100]], [[900]], [[2000]]]).astype(np.int16)
        refl = (refl + rng.normal(0, 80, refl.shape)).astype(np.int16)
        label[:20, :20] = 255
        out.append((f"synthetic_{i}", refl, label))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--epochs", type=int)
    ap.add_argument("--batch-size", type=int)
    ap.add_argument("--lr", type=float)
    ap.add_argument("--features", type=int)
    ap.add_argument("--samples-per-region", type=int)
    ap.add_argument("--device", default="auto", help="auto | cpu | mps | cuda")
    ap.add_argument("--out", help="checkpoint path")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--smoke", action="store_true", help="2 epochs on synthetic data, no download")
    a = ap.parse_args()

    cfg = load_config(a.config)
    for k in ("epochs", "batch_size", "lr", "features", "samples_per_region"):
        if getattr(a, k) is not None:
            cfg[k] = getattr(a, k)
    if a.out:
        cfg["checkpoint"] = a.out
    torch.manual_seed(a.seed)
    np.random.seed(a.seed)
    device = pick_device(a.device)

    if a.smoke:
        train_r, val_r = synthetic_regions(4, a.seed), synthetic_regions(2, a.seed + 1)
        cfg.update(epochs=2, samples_per_region=8, batch_size=4)
        if not a.out:
            cfg["checkpoint"] = str(ROOT / "models" / "checkpoint" / "smoke.pt")
        mean, std = band_stats(train_r)
        train_loader = torch.utils.data.DataLoader(
            RandomCropDataset(train_r, mean, std, cfg["crop"], 8, DataAugmentation(seed=a.seed)),
            batch_size=4, shuffle=True, drop_last=True)
        val_loader = torch.utils.data.DataLoader(TiledDataset(val_r, mean, std, cfg["crop"]), batch_size=4)
    else:
        train_r = load_regions(cfg["data_dir"], "train")
        mean, std = band_stats(train_r)
        train_loader, val_loader = get_data_loaders(
            cfg["data_dir"], mean, std, cfg["batch_size"], cfg["crop"], cfg["samples_per_region"],
            cfg["num_workers"], a.seed)
    print(f"device {device} · train batches/epoch {len(train_loader)} · val tiles {len(val_loader.dataset)}")
    print(f"band mean {np.round(mean, 4).tolist()} std {np.round(std, 4).tolist()}")

    split_of = {r[0]: r[3] for r in REGIONS}
    metadata = {
        "preprocessing": {
            "bands": list(BANDS),
            "resolution_m": 10,
            "reflectance": "(DN + BOA_ADD_OFFSET) / 10000; offset -1000 for processing baseline >= 04.00",
            "reflectance_scale": REFLECTANCE_SCALE,
            "nodata_scaled": NODATA_SCALED,
            "mean": mean, "std": std,
        },
        "labels": {
            "source": f"ESA WorldCover {LABEL_YEAR} v200 (2020 v100 where the training scene is from 2020)",
            "forest_classes": list(FOREST_CLASSES),
            "definition": "Forest = WorldCover 'Tree cover' (10) + 'Mangroves' (95); "
                          "everything else with data = not forest; cloud/shadow/no-data ignored.",
        },
        "scope": "Tropical moist forest frontiers (Amazon, Congo Basin, West Africa, SE Asia, "
                 "New Guinea, Central America). Not validated elsewhere.",
        "regions": {s: sorted(n for n, sp in split_of.items() if sp == s) for s in ("train", "val", "test")},
        "train_config": {k: cfg[k] for k in ("epochs", "batch_size", "lr", "features", "crop",
                                              "samples_per_region")},
        "smoke_test": bool(a.smoke),
    }

    model = UNet(in_channels=len(BANDS), out_channels=1, features=cfg["features"], bilinear=cfg["bilinear"])
    print(f"UNet features={cfg['features']} params {sum(p.numel() for p in model.parameters()):,}")
    trainer = Trainer(model, device, learning_rate=cfg["lr"], epochs=cfg["epochs"],
                      steps_per_epoch=len(train_loader), checkpoint_path=cfg["checkpoint"], metadata=metadata)
    trainer.fit(train_loader, val_loader, cfg["epochs"])
    best = max(trainer.history, key=lambda h: (h["iou_forest"] + h["iou_nonforest"]) / 2)
    print(json.dumps({"checkpoint": cfg["checkpoint"], "best_epoch": best["epoch"],
                      "val_iou_forest": round(best["iou_forest"], 4),
                      "val_iou_nonforest": round(best["iou_nonforest"], 4),
                      "threshold": best["threshold"]}, indent=2))


if __name__ == "__main__":
    main()
