"""Milestone 3 checks: architecture, data pipeline and preprocessing consistency."""
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.unet import UNet  # noqa: E402
from pipeline.s2 import BANDS, NODATA_SCALED, boa_offset, normalize  # noqa: E402
from src.data_loader import DataAugmentation, RandomCropDataset, TiledDataset  # noqa: E402
from src.inference import ForestModel  # noqa: E402
from src.metrics import MaskedBCEDiceLoss, ThresholdSweep  # noqa: E402


@pytest.mark.parametrize("bilinear", [True, False])
@pytest.mark.parametrize("channels", [3, 4])
def test_unet_shape_and_backward(bilinear, channels):
    model = UNet(in_channels=channels, out_channels=1, features=8, bilinear=bilinear)
    x = torch.randn(2, channels, 256, 256, requires_grad=True)
    y = model(x)
    assert y.shape == (2, 1, 256, 256)
    y.mean().backward()
    assert x.grad is not None and all(p.grad is not None for p in model.parameters())


def test_unet_odd_size_keeps_shape():
    model = UNet(in_channels=4, features=8).eval()
    assert model(torch.randn(1, 4, 200, 136)).shape == (1, 1, 200, 136)


def test_boa_offset():
    assert boa_offset("03.00") == 0
    assert boa_offset("02.12") == 0
    assert boa_offset("04.00") == -1000
    assert boa_offset("05.11") == -1000
    assert boa_offset("") == 0


def test_normalize_marks_nodata():
    refl = np.full((4, 4, 4), 1000, np.int16)
    refl[:, 0, 0] = NODATA_SCALED
    x, valid = normalize(refl, [0.1] * 4, [0.05] * 4)
    assert not valid[0, 0] and valid[1, 1]
    assert np.allclose(x[:, 1, 1], 0.0) and np.all(x[:, 0, 0] == 0.0)


def _region(h=300, w=300, seed=0):
    rng = np.random.default_rng(seed)
    label = (rng.random((h, w)) > 0.5).astype(np.uint8)
    label[:40, :40] = 255
    refl = rng.integers(100, 4000, (4, h, w)).astype(np.int16)
    return ("r", refl, label)


def test_augmentation_is_contiguous_and_label_preserving():
    aug = DataAugmentation(seed=1)
    refl = np.arange(4 * 8 * 8, dtype=np.int16).reshape(4, 8, 8) + 100
    label = (np.arange(64).reshape(8, 8) % 2).astype(np.uint8)
    for _ in range(20):
        r2, l2 = aug(refl, label)
        assert r2.flags.c_contiguous and l2.flags.c_contiguous
        torch.from_numpy(r2)                      # used to fail on negative strides
        assert sorted(l2.ravel()) == sorted(label.ravel())   # only moved, never invented


def test_datasets_yield_masked_tensors_without_resizing():
    reg = [_region()]
    ds = RandomCropDataset(reg, [0.1] * 4, [0.05] * 4, crop=256, samples_per_region=3,
                           augment=DataAugmentation(seed=0))
    x, y, m = ds[0]
    assert x.shape == (4, 256, 256) and y.shape == (1, 256, 256) and m.shape == (1, 256, 256)
    tiles = TiledDataset(reg, [0.1] * 4, [0.05] * 4, tile=128)
    x, y, m = tiles[0]
    assert x.shape == (4, 128, 128)
    assert m[0, :40, :40].sum() == 0            # ignored pixels are masked out


def test_masked_loss_ignores_masked_pixels():
    loss = MaskedBCEDiceLoss()
    logits = torch.zeros(1, 1, 4, 4)
    target = torch.ones(1, 1, 4, 4)
    mask = torch.zeros(1, 1, 4, 4)
    mask[..., 0, 0] = 1
    a = loss(logits, target, mask)
    target[..., 1:, 1:] = 0                      # changes only masked pixels
    assert torch.isclose(a, loss(logits, target, mask))


def test_threshold_sweep_perfect_prediction():
    s = ThresholdSweep()
    target = torch.tensor([[1.0, 0.0, 1.0, 0.0]])
    s.update(target * 0.98 + 0.01, target, torch.ones_like(target))
    m = s.at(0.5)
    assert m["iou_forest"] == 1.0 and m["iou_nonforest"] == 1.0


def test_forest_model_tiled_prediction_matches_grid(tmp_path):
    model = UNet(in_channels=4, features=8)
    ckpt = {"model_config": model.config, "model_state": model.state_dict(), "threshold": 0.5,
            "preprocessing": {"bands": list(BANDS), "mean": [0.1] * 4, "std": [0.05] * 4}}
    fm = ForestModel(ckpt)
    refl = np.random.default_rng(0).integers(100, 4000, (4, 700, 530)).astype(np.int16)
    refl[:, 10:20, 10:20] = NODATA_SCALED
    p = fm.predict_proba(refl, tile=256, overlap=32)
    assert p.shape == (700, 530)                 # same grid as the input — never resized
    assert np.isnan(p[10:20, 10:20]).all() and not np.isnan(p[100:, 100:]).any()
    mask = fm.predict_mask(refl, tile=256, overlap=32)
    assert set(np.unique(mask)) <= {0, 1, 255} and (mask[10:20, 10:20] == 255).all()
