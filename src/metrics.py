import torch
import torch.nn as nn


class DiceLoss(nn.Module):
    """Dice loss for semantic segmentation"""
    
    def __init__(self, smooth=1e-6):
        super().__init__()
        self.smooth = smooth
    
    def forward(self, predictions, targets):
        # Flatten
        pred_flat = predictions.view(-1)
        target_flat = targets.view(-1)
        
        # Dice coefficient
        intersection = (pred_flat * target_flat).sum()
        union = pred_flat.sum() + target_flat.sum()
        
        dice = 2 * (intersection + self.smooth) / (union + self.smooth)
        return 1 - dice


class CombinedLoss(nn.Module):
    """Combined Dice + Binary Crossentropy loss"""
    
    def __init__(self, dice_weight=0.5, bce_weight=0.5):
        super().__init__()
        self.dice_weight = dice_weight
        self.bce_weight = bce_weight
        self.dice_loss = DiceLoss()
        self.bce_loss = nn.BCELoss()
    
    def forward(self, predictions, targets):
        dice = self.dice_loss(predictions, targets)
        bce = self.bce_loss(predictions, targets)
        return self.dice_weight * dice + self.bce_weight * bce


class IoUMetric:
    """Intersection over Union metric"""
    
    def __init__(self, threshold=0.5):
        self.threshold = threshold
        self.reset()
    
    def reset(self):
        self.tp = 0
        self.fp = 0
        self.fn = 0
    
    def update(self, predictions, targets):
        pred_binary = (predictions > self.threshold).float()
        target_binary = targets.float()
        
        self.tp += (pred_binary * target_binary).sum().item()
        self.fp += (pred_binary * (1 - target_binary)).sum().item()
        self.fn += ((1 - pred_binary) * target_binary).sum().item()
    
    def compute(self):
        iou = self.tp / (self.tp + self.fp + self.fn + 1e-6)
        return iou


class DiceMetric:
    """Dice coefficient metric"""
    
    def __init__(self, threshold=0.5):
        self.threshold = threshold
        self.reset()
    
    def reset(self):
        self.dice_scores = []
    
    def update(self, predictions, targets):
        pred_binary = (predictions > self.threshold).float()
        target_binary = targets.float()
        
        # Dice per sample
        intersection = (pred_binary * target_binary).sum(dim=[1, 2, 3])
        union = pred_binary.sum(dim=[1, 2, 3]) + target_binary.sum(dim=[1, 2, 3])
        
        dice = 2 * intersection / (union + 1e-6)
        self.dice_scores.extend(dice.cpu().numpy())
    
    def compute(self):
        import numpy as np
        return np.mean(self.dice_scores) if self.dice_scores else 0.0
