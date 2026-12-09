"""Training loop. Checkpoints carry everything needed to reproduce predictions:
architecture, band order, reflectance scaling, normalisation, threshold and scope."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import torch

from src.metrics import MaskedBCEDiceLoss, ThresholdSweep

FORMAT_VERSION = 1


def pick_device(preferred: str | None = None) -> torch.device:
    if preferred and preferred != "auto":
        return torch.device(preferred)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


class Trainer:
    def __init__(self, model, device, learning_rate=1e-3, weight_decay=1e-4, epochs=25,
                 steps_per_epoch=100, checkpoint_path="models/checkpoint/forest_unet.pt", metadata=None):
        self.model = model.to(device)
        self.device = device
        self.criterion = MaskedBCEDiceLoss()
        self.optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=weight_decay)
        self.scheduler = torch.optim.lr_scheduler.OneCycleLR(
            self.optimizer, max_lr=learning_rate, epochs=epochs, steps_per_epoch=steps_per_epoch)
        self.checkpoint_path = Path(checkpoint_path)
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        self.metadata = metadata or {}
        self.history = []
        self.best_score = -1.0

    def train_epoch(self, loader):
        self.model.train()
        total, n = 0.0, 0
        for x, y, m in loader:
            x, y, m = x.to(self.device), y.to(self.device), m.to(self.device)
            self.optimizer.zero_grad(set_to_none=True)
            loss = self.criterion(self.model(x), y, m)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()
            self.scheduler.step()
            total += loss.item()
            n += 1
        return total / max(1, n)

    @torch.no_grad()
    def evaluate(self, loader):
        self.model.eval()
        sweep, total, n = ThresholdSweep(), 0.0, 0
        for x, y, m in loader:
            x, y, m = x.to(self.device), y.to(self.device), m.to(self.device)
            logits = self.model(x)
            total += self.criterion(logits, y, m).item()
            n += 1
            sweep.update(torch.sigmoid(logits), y, m)
        return total / max(1, n), sweep

    def fit(self, train_loader, val_loader, epochs):
        for epoch in range(1, epochs + 1):
            t0 = time.time()
            train_loss = self.train_epoch(train_loader)
            val_loss, sweep = self.evaluate(val_loader)
            best = sweep.best()
            score = (best["iou_forest"] + best["iou_nonforest"]) / 2
            self.history.append({"epoch": epoch, "train_loss": train_loss, "val_loss": val_loss, **best,
                                 "seconds": round(time.time() - t0, 1)})
            flag = ""
            if score > self.best_score:
                self.best_score = score
                self.save(epoch, best)
                flag = "  ✓ saved"
            print(f"epoch {epoch:3d}/{epochs}  train {train_loss:.4f}  val {val_loss:.4f}  "
                  f"IoU forest {best['iou_forest']:.3f} non-forest {best['iou_nonforest']:.3f} "
                  f"@t={best['threshold']:.2f}  ({time.time() - t0:.0f}s){flag}", flush=True)
        (self.checkpoint_path.parent / "history.json").write_text(json.dumps(self.history, indent=2))
        return self.history

    def save(self, epoch, val_metrics):
        state = {k: v.detach().cpu() for k, v in self.model.state_dict().items()}
        ckpt = {
            "format_version": FORMAT_VERSION,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "epoch": epoch,
            "model_config": dict(self.model.config),
            "model_state": state,
            "threshold": val_metrics["threshold"],
            "val_metrics": val_metrics,
            **self.metadata,
        }
        torch.save(ckpt, self.checkpoint_path)
