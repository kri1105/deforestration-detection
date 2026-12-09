import torch
import torch.optim as optim
from pathlib import Path
from tqdm import tqdm
import json
from datetime import datetime

from models.unet import UNet
from src.metrics import CombinedLoss, DiceMetric, IoUMetric


class Trainer:
    """Model trainer for forest segmentation"""
    
    def __init__(self, model, device, learning_rate=1e-3, checkpoint_dir="checkpoints"):
        self.model = model.to(device)
        self.device = device
        self.checkpoint_dir = Path(checkpoint_dir)
        self.checkpoint_dir.mkdir(exist_ok=True)
        
        self.criterion = CombinedLoss(dice_weight=0.5, bce_weight=0.5)
        self.optimizer = optim.Adam(self.model.parameters(), lr=learning_rate)
        self.scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer, mode='max', factor=0.5, patience=5, verbose=True
        )
        
        self.history = {
            'train_loss': [],
            'val_loss': [],
            'val_dice': [],
            'val_iou': []
        }
        self.best_iou = 0
    
    def train_epoch(self, train_loader):
        """Train for one epoch"""
        self.model.train()
        total_loss = 0
        
        pbar = tqdm(train_loader, desc="Training")
        for images, masks in pbar:
            images = images.to(self.device)
            masks = masks.to(self.device)
            
            # Forward pass
            self.optimizer.zero_grad()
            predictions = self.model(images)
            loss = self.criterion(predictions, masks)
            
            # Backward pass
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()
            
            total_loss += loss.item()
            pbar.set_postfix({'loss': f'{loss.item():.4f}'})
        
        return total_loss / len(train_loader)
    
    def validate(self, val_loader):
        """Validate the model"""
        self.model.eval()
        total_loss = 0
        dice_metric = DiceMetric()
        iou_metric = IoUMetric()
        
        with torch.no_grad():
            pbar = tqdm(val_loader, desc="Validation")
            for images, masks in pbar:
                images = images.to(self.device)
                masks = masks.to(self.device)
                
                # Forward pass
                predictions = self.model(images)
                loss = self.criterion(predictions, masks)
                
                # Update metrics
                total_loss += loss.item()
                dice_metric.update(predictions, masks)
                iou_metric.update(predictions, masks)
                
                pbar.set_postfix({'loss': f'{loss.item():.4f}'})
        
        avg_loss = total_loss / len(val_loader)
        dice = dice_metric.compute()
        iou = iou_metric.compute()
        
        return avg_loss, dice, iou
    
    def fit(self, train_loader, val_loader, epochs=50):
        """Train the model"""
        print(f"Training on {self.device}")
        print(f"Model parameters: {sum(p.numel() for p in self.model.parameters()):,}")
        
        for epoch in range(1, epochs + 1):
            print(f"\n{'='*50}")
            print(f"Epoch {epoch}/{epochs}")
            print(f"{'='*50}")
            
            # Train
            train_loss = self.train_epoch(train_loader)
            
            # Validate
            val_loss, dice, iou = self.validate(val_loader)
            
            # Update history
            self.history['train_loss'].append(train_loss)
            self.history['val_loss'].append(val_loss)
            self.history['val_dice'].append(dice)
            self.history['val_iou'].append(iou)
            
            print(f"\nTrain Loss: {train_loss:.4f}")
            print(f"Val Loss: {val_loss:.4f} | Dice: {dice:.4f} | IoU: {iou:.4f}")
            
            # Scheduler step
            self.scheduler.step(iou)
            
            # Save best model
            if iou > self.best_iou:
                self.best_iou = iou
                self.save_checkpoint(epoch, is_best=True)
                print(f"✓ New best model saved! IoU: {iou:.4f}")
        
        # Save final model
        self.save_checkpoint(epochs, is_best=False)
        self.save_history()
    
    def save_checkpoint(self, epoch, is_best=False):
        """Save model checkpoint"""
        checkpoint = {
            'epoch': epoch,
            'model_state': self.model.state_dict(),
            'optimizer_state': self.optimizer.state_dict(),
            'best_iou': self.best_iou,
        }
        
        filename = "best.pt" if is_best else f"checkpoint_epoch_{epoch}.pt"
        filepath = self.checkpoint_dir / filename
        
        torch.save(checkpoint, filepath)
    
    def save_history(self):
        """Save training history"""
        filepath = self.checkpoint_dir / "history.json"
        with open(filepath, 'w') as f:
            json.dump(self.history, f, indent=2)


def train_model(model_config, train_loader, val_loader, epochs=50, device='cuda'):
    """High-level training function"""
    
    model = UNet(**model_config)
    trainer = Trainer(model, device=device)
    trainer.fit(train_loader, val_loader, epochs=epochs)
    
    return trainer
