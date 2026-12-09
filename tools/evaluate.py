"""Evaluate a forest checkpoint on the held-out TEST regions and write a model card.

    python -m tools.evaluate [--checkpoint models/checkpoint/forest_unet.pt]

Three checks, all on test regions never seen in training or threshold selection:
  1. Forest-mask accuracy vs ESA WorldCover 2021 (IoU, precision, recall).
  2. Unchanged pairs: two clear 2021 dates ≥ 14 days apart. Every "forest → not forest"
     pixel is a false loss alert (real clearing within weeks is rare at this scale).
  3. Changed pairs: 2018 vs 2023, compared with Impact Observatory annual land cover
     (an independent model, so a proxy reference, not ground truth). Reports recall of
     its tree loss, strictly and within 30 m, and false loss inside its stable trees.
Results go into the checkpoint ("evaluation"), eval.json and MODEL_CARD.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.imagery import _dilate  # noqa: E402
from src.inference import DEFAULT_CHECKPOINT, ForestModel  # noqa: E402
from src.training import pick_device  # noqa: E402

DATA = ROOT / "data" / "regions"
IGNORE = 255

# Acceptance criteria for marking a checkpoint "validated" for the app.
GATES = {
    "test_iou_forest_min": 0.80,
    "test_iou_nonforest_min": 0.60,
    "unchanged_false_loss_max": 0.03,      # share of forest pixels flagged as loss
    "changed_recall_30m_min": 0.50,        # vs Impact Observatory tree loss
}


def confusion(pred, ref, valid):
    p, r = pred[valid] == 1, ref[valid] == 1
    return np.array([(p & r).sum(), (p & ~r).sum(), (~p & r).sum(), (~p & ~r).sum()], np.int64)


def scores(c):
    tp, fp, fn, tn = (int(v) for v in c)
    return {"iou_forest": tp / max(1, tp + fp + fn), "iou_nonforest": tn / max(1, tn + fp + fn),
            "precision": tp / max(1, tp + fp), "recall": tp / max(1, tp + fn),
            "accuracy": (tp + tn) / max(1, tp + fp + fn + tn), "pixels": tp + fp + fn + tn}


def rgb(refl):
    x = np.clip(refl[:3].astype(np.float32) / 1500.0, 0, 1)
    return (np.moveaxis(x, 0, -1) * 255).astype(np.uint8)


def paint(base, mask, color, alpha=0.65):
    out = base.copy()
    out[mask] = (out[mask] * (1 - alpha) + np.array(color) * alpha).astype(np.uint8)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", default=str(DEFAULT_CHECKPOINT))
    ap.add_argument("--device", default="auto")
    a = ap.parse_args()
    ckpt_path = Path(a.checkpoint)
    ckpt = torch.load(ckpt_path, map_location="cpu")
    fm = ForestModel(ckpt, pick_device(a.device))
    figs = ckpt_path.parent / "eval"
    figs.mkdir(exist_ok=True)

    total = np.zeros(4, np.int64)
    per_region, unchanged, changed = {}, {}, {}
    for js in sorted(DATA.glob("*.json")):
        meta = json.loads(js.read_text())
        if meta.get("status") != "ok" or meta.get("split") != "test":
            continue
        name = meta["name"]
        d = np.load(js.with_suffix(".npz"))
        pred = fm.predict_mask(d["refl"])
        valid = (d["label"] != IGNORE) & (pred != IGNORE)
        c = confusion(pred, d["label"], valid)
        total += c
        per_region[name] = {**scores(c), "scene": meta["scene"]["id"], "date": meta["scene"]["date"]}
        lab = d["label"]
        Image.fromarray(np.concatenate([
            rgb(d["refl"]),
            paint(paint(rgb(d["refl"]), lab == 0, (255, 106, 43)), lab == IGNORE, (200, 200, 200), 1.0),
            paint(paint(rgb(d["refl"]), pred == 0, (255, 106, 43)), pred == IGNORE, (200, 200, 200), 1.0),
        ], 1)[::3, ::3]).save(figs / f"{name}_mask.png")

        ev = meta.get("eval", {})
        if "unchanged" in ev:
            pb = fm.predict_mask(d["unchanged_refl"])
            both = valid & d["unchanged_clear"] & (pb != IGNORE)
            forest_a = both & (pred == 1)
            loss = forest_a & (pb == 0)
            unchanged[name] = {"dates": [meta["scene"]["date"], ev["unchanged"]["date"]],
                               "forest_px": int(forest_a.sum()), "false_loss_px": int(loss.sum()),
                               "false_loss_rate": float(loss.sum() / max(1, forest_a.sum())),
                               "false_loss_ha": float(loss.sum() / 100.0)}
        if "y0" in ev and "y1" in ev:
            p0, p1 = fm.predict_mask(d["y0_refl"]), fm.predict_mask(d["y1_refl"])
            t0, t1 = d["y0_trees"], d["y1_trees"]
            both = (d["y0_clear"] & d["y1_clear"] & (p0 != IGNORE) & (p1 != IGNORE)
                    & (t0 != IGNORE) & (t1 != IGNORE))
            ref_loss = both & (t0 == 1) & (t1 == 0)
            ref_stable = both & (t0 == 1) & (t1 == 1)
            mod_loss = both & (p0 == 1) & (p1 == 0)
            near = _dilate(mod_loss, 3)
            changed[name] = {
                "dates": [ev["y0"]["date"], ev["y1"]["date"]],
                "reference_loss_ha": float(ref_loss.sum() / 100), "model_loss_ha": float(mod_loss.sum() / 100),
                "recall_strict": float((mod_loss & ref_loss).sum() / max(1, ref_loss.sum())),
                "recall_30m": float((near & ref_loss).sum() / max(1, ref_loss.sum())),
                "precision_strict": float((mod_loss & ref_loss).sum() / max(1, mod_loss.sum())),
                "false_loss_in_stable_trees": float((mod_loss & ref_stable).sum() / max(1, ref_stable.sum())),
            }
            base = rgb(d["y1_refl"])
            fig = paint(paint(base, ref_loss & ~mod_loss, (250, 204, 21)), mod_loss, (255, 106, 43))
            Image.fromarray(np.concatenate([rgb(d["y0_refl"]), base, fig], 1)[::3, ::3]).save(figs / f"{name}_change.png")
        print(f"{name:18} IoU forest {per_region[name]['iou_forest']:.3f} non-forest "
              f"{per_region[name]['iou_nonforest']:.3f}"
              + (f" · unchanged false loss {unchanged[name]['false_loss_rate']:.2%}" if name in unchanged else "")
              + (f" · change recall(30 m) {changed[name]['recall_30m']:.0%}" if name in changed else ""), flush=True)

    overall = scores(total)
    fl_forest = sum(u["forest_px"] for u in unchanged.values())
    fl_rate = sum(u["false_loss_px"] for u in unchanged.values()) / max(1, fl_forest)
    ref_total = sum(c["reference_loss_ha"] for c in changed.values())
    recall_30 = (sum(c["recall_30m"] * c["reference_loss_ha"] for c in changed.values()) / ref_total
                 if ref_total else None)
    checks = {
        "test_iou_forest": (overall["iou_forest"], overall["iou_forest"] >= GATES["test_iou_forest_min"]),
        "test_iou_nonforest": (overall["iou_nonforest"], overall["iou_nonforest"] >= GATES["test_iou_nonforest_min"]),
        "unchanged_false_loss": (fl_rate, bool(unchanged) and fl_rate <= GATES["unchanged_false_loss_max"]),
        "changed_recall_30m": (recall_30, recall_30 is not None and recall_30 >= GATES["changed_recall_30m_min"]),
    }
    validated = all(ok for _, ok in checks.values()) and not ckpt.get("smoke_test")
    evaluation = {
        "evaluated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "threshold": fm.threshold, "test_overall": overall, "test_regions": per_region,
        "unchanged_pairs": unchanged, "unchanged_false_loss_rate": fl_rate,
        "changed_pairs": changed, "changed_recall_30m": recall_30,
        "gates": GATES, "checks": {k: {"value": v, "pass": ok} for k, (v, ok) in checks.items()},
        "validated": validated,
    }
    ckpt["evaluation"] = evaluation
    torch.save(ckpt, ckpt_path)
    # Lets the app check (without torch) that eval.json belongs to this exact checkpoint file.
    evaluation["checkpoint_file"] = ckpt_path.name
    evaluation["checkpoint_mtime"] = ckpt_path.stat().st_mtime
    (ckpt_path.parent / "eval.json").write_text(json.dumps(evaluation, indent=2))
    (ckpt_path.parent / "MODEL_CARD.md").write_text(model_card(ckpt, evaluation))
    print(json.dumps({k: v for k, v in evaluation["checks"].items()}, indent=2))
    print("VALIDATED" if validated else "NOT VALIDATED", "→", ckpt_path.parent / "MODEL_CARD.md")


def model_card(ckpt, ev):
    pre, lab, tc = ckpt["preprocessing"], ckpt["labels"], ckpt["train_config"]
    pct = lambda v: "—" if v is None else f"{v:.1%}"  # noqa: E731
    rows = "\n".join(
        f"| {n} | {r['date']} | {r['iou_forest']:.3f} | {r['iou_nonforest']:.3f} | {r['precision']:.3f} | {r['recall']:.3f} |"
        for n, r in ev["test_regions"].items())
    un = "\n".join(f"| {n} | {u['dates'][0]} → {u['dates'][1]} | {u['false_loss_rate']:.2%} | {u['false_loss_ha']:.1f} |"
                   for n, u in ev["unchanged_pairs"].items()) or "| — | — | — | — |"
    ch = "\n".join(f"| {n} | {c['dates'][0]} → {c['dates'][1]} | {c['reference_loss_ha']:.0f} | {c['model_loss_ha']:.0f} | "
                   f"{c['recall_strict']:.0%} | {c['recall_30m']:.0%} | {c['precision_strict']:.0%} | {c['false_loss_in_stable_trees']:.2%} |"
                   for n, c in ev["changed_pairs"].items()) or "| — |" * 8
    def fmt(key, value):
        if value is None:
            return "—"
        return f"{value:.3f}" if "iou" in key else f"{value:.1%}"

    checks = "\n".join(f"| {k} | {fmt(k, v['value'])} | {'✅' if v['pass'] else '❌'} |"
                       for k, v in ev["checks"].items())
    o = ev["test_overall"]
    return f"""# Forest segmentation model card

**Status: {"VALIDATED" if ev["validated"] else "NOT VALIDATED"}** for the scope below · checkpoint created {ckpt["created"]} · evaluated {ev["evaluated"]}

## What it predicts
Per-pixel probability that a 10 m Sentinel-2 pixel is **forest**, thresholded at **{ev["threshold"]:.2f}** (chosen on validation regions).

**Forest definition.** {lab["definition"]} Labels: {lab["source"]} (ESA: tree cover ≥ 10 %, trees ≥ 5 m).
Consequences: tree plantations (oil palm, rubber, cocoa agroforestry) count as forest once the canopy closes,
so conversion of natural forest to plantation is **not** reported as loss after the plantation grows.

## Inputs (must match exactly at inference — enforced by `pipeline/s2.py`)
- Bands, in order: {", ".join(pre["bands"])} at {pre["resolution_m"]} m, Sentinel-2 Level-2A.
- Reflectance: {pre["reflectance"]}.
- Normalisation: per-band z-score, mean {[round(m, 4) for m in pre["mean"]]}, std {[round(s, 4) for s in pre["std"]]}.
- Never the true-colour `visual` asset (contrast-stretched display imagery). Never resized: tiled 512 px with 64 px blended overlap.

## Architecture & training
U-Net, {ckpt["model_config"]["features"]} base features, bilinear decoder, {ckpt["model_config"]["in_channels"]} input bands.
Masked BCE + Dice loss; AdamW, one-cycle LR {tc["lr"]}, {tc["epochs"]} epochs, batch {tc["batch_size"]},
{tc["samples_per_region"]} random {tc["crop"]} px crops per region per epoch; 90° rotations, flips, brightness ±10 %.
Best epoch {ckpt["epoch"]} by validation mean IoU.

## Scope and splits (by geography)
{ckpt["scope"]}
- Train ({len(ckpt["regions"]["train"])}): {", ".join(ckpt["regions"]["train"])}
- Validation ({len(ckpt["regions"]["val"])}): {", ".join(ckpt["regions"]["val"])}
- Test ({len(ckpt["regions"]["test"])}): {", ".join(ckpt["regions"]["test"])}

## Results on held-out test regions
Overall (pixels {o["pixels"]:,}): **IoU forest {o["iou_forest"]:.3f}**, IoU non-forest {o["iou_nonforest"]:.3f},
precision {o["precision"]:.3f}, recall {o["recall"]:.3f}, accuracy {o["accuracy"]:.3f}.

| Region | Scene date | IoU forest | IoU non-forest | Precision | Recall |
|---|---|---|---|---|---|
{rows}

### False loss on unchanged pairs (two clear 2021 dates)
Overall false-loss rate: **{pct(ev["unchanged_false_loss_rate"])}** of forest pixels (raw pixels, before any minimum-patch filter).

| Region | Dates | False loss rate | False loss (ha) |
|---|---|---|---|
{un}

### Known-change pairs (2018 → 2023) vs Impact Observatory annual land cover
The reference is itself a model, so these numbers bound agreement, not truth.
Weighted recall within 30 m: **{pct(ev["changed_recall_30m"])}**.

| Region | Dates | Ref. loss (ha) | Model loss (ha) | Recall | Recall ≤30 m | Precision | False loss in stable trees |
|---|---|---|---|---|---|---|---|
{ch}

## Acceptance checks
| Check | Value | Pass |
|---|---|---|
{checks}

Gates: {json.dumps(ev["gates"])}

## Known limitations
- Labels are WorldCover's own predictions (~80 % overall accuracy reported by ESA), not field data; agroforestry and
  secondary regrowth are frequently labelled tree cover.
- Sentinel-2's scene classification misses some cloud shadows and thin haze; residual shadows over cleared land can
  read as forest and vice versa. Always inspect both dates.
- Single-date predictions; seasonal deciduousness (e.g. dry forests in Cambodia) can cause false loss between seasons.
- Not validated outside tropical moist forest frontiers, at other resolutions, or on other sensors.
"""


if __name__ == "__main__":
    main()
