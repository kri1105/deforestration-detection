"""Masked losses and metrics. The model outputs logits; masks exclude ignored pixels."""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


class MaskedBCEDiceLoss(nn.Module):
    """w·BCE-with-logits + (1-w)·soft Dice, both over unmasked pixels only."""

    def __init__(self, bce_weight=0.5, smooth=1.0):
        super().__init__()
        self.w, self.smooth = bce_weight, smooth

    def forward(self, logits, target, mask):
        n = mask.sum().clamp_min(1.0)
        bce = (F.binary_cross_entropy_with_logits(logits, target, reduction="none") * mask).sum() / n
        p = torch.sigmoid(logits) * mask
        t = target * mask
        dice = 1 - (2 * (p * t).sum() + self.smooth) / (p.sum() + t.sum() + self.smooth)
        return self.w * bce + (1 - self.w) * dice


class ThresholdSweep:
    """Accumulates probability histograms for forest / non-forest pixels so IoU,
    precision and recall can be read off at any decision threshold afterwards."""

    def __init__(self, bins=200):
        self.bins = bins
        self.pos = np.zeros(bins, np.int64)
        self.neg = np.zeros(bins, np.int64)

    def update(self, probs, target, mask):
        p = probs.detach().float().cpu().numpy().ravel()
        t = target.detach().cpu().numpy().ravel() > 0.5
        m = mask.detach().cpu().numpy().ravel() > 0.5
        idx = np.minimum((p * self.bins).astype(np.int64), self.bins - 1)
        self.pos += np.bincount(idx[m & t], minlength=self.bins)
        self.neg += np.bincount(idx[m & ~t], minlength=self.bins)

    def at(self, threshold):
        k = int(round(threshold * self.bins))
        tp = self.pos[k:].sum()
        fn = self.pos[:k].sum()
        fp = self.neg[k:].sum()
        tn = self.neg[:k].sum()
        total = max(1, tp + fn + fp + tn)
        return {
            "threshold": round(float(threshold), 3),
            "iou_forest": float(tp / max(1, tp + fp + fn)),
            "iou_nonforest": float(tn / max(1, tn + fp + fn)),
            "precision": float(tp / max(1, tp + fp)),
            "recall": float(tp / max(1, tp + fn)),
            "accuracy": float((tp + tn) / total),
            "forest_share_true": float((tp + fn) / total),
            "forest_share_pred": float((tp + fp) / total),
            "pixels": int(total),
        }

    def best(self, lo=0.2, hi=0.8):
        """Threshold maximising the mean of forest and non-forest IoU."""
        cands = [self.at(t) for t in np.arange(lo, hi + 1e-9, 0.01)]
        return max(cands, key=lambda m: m["iou_forest"] + m["iou_nonforest"])
