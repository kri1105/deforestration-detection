"""
Training script template for deforestation detection model

Usage:
    python train.py --config config.yaml --epochs 50 --batch_size 16
"""

import argparse
import yaml
import torch
from pathlib import Path
import sys

# Add project to path
sys.path.insert(0, str(Path(__file__).parent))

from models.unet import UNet
from src.training import Trainer
from src.data_loader import get_data_loaders


def load_config(config_path):
    """Load configuration from YAML file"""
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    return config


def main(args):
    # Load configuration
    config = load_config(args.config)
    
    # Device
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print(f"Using device: {device}")
    
    # Create directories
    Path(config['paths']['checkpoint_dir']).mkdir(parents=True, exist_ok=True)
    
    # Create model
    print("\nCreating model...")
    model_config = config['model']
    model = UNet(
        in_channels=model_config['in_channels'],
        out_channels=model_config['out_channels'],
        features=model_config['features'],
        bilinear=model_config['bilinear']
    )
    
    print(f"Model parameters: {sum(p.numel() for p in model.parameters()):,}")
    
    # Create data loaders (placeholder - requires actual data)
    print("\nPreparing data...")
    print("Note: Requires actual satellite imagery data in data/train and data/val directories")
    
    # For testing, create dummy data
    if args.test_mode:
        print("Running in TEST MODE with dummy data...")
        
        # Create dummy datasets
        from torch.utils.data import TensorDataset, DataLoader
        
        # Dummy train data
        train_images = torch.rand(10, 3, 256, 256)
        train_masks = torch.randint(0, 2, (10, 1, 256, 256)).float()
        train_dataset = TensorDataset(train_images, train_masks)
        train_loader = DataLoader(train_dataset, batch_size=args.batch_size)
        
        # Dummy val data
        val_images = torch.rand(5, 3, 256, 256)
        val_masks = torch.randint(0, 2, (5, 1, 256, 256)).float()
        val_dataset = TensorDataset(val_images, val_masks)
        val_loader = DataLoader(val_dataset, batch_size=args.batch_size)
    
    else:
        # Load actual data
        data_config = config['data']
        train_dir = Path(config['paths']['data_dir']) / "train"
        val_dir = Path(config['paths']['data_dir']) / "val"
        
        try:
            train_loader, val_loader = get_data_loaders(
                train_dir,
                val_dir,
                batch_size=args.batch_size,
                num_workers=data_config['num_workers']
            )
        except Exception as e:
            print(f"Error loading data: {e}")
            print("Run with --test_mode to test with dummy data")
            return
    
    # Train model
    print("\nStarting training...")
    trainer = Trainer(
        model,
        device=device,
        learning_rate=config['training']['learning_rate'],
        checkpoint_dir=config['paths']['checkpoint_dir']
    )
    
    trainer.fit(
        train_loader,
        val_loader,
        epochs=args.epochs
    )
    
    print("\n✓ Training complete!")
    print(f"Best model saved to: {config['paths']['checkpoint_dir']}/best.pt")
    print(f"Training history saved to: {config['paths']['checkpoint_dir']}/history.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train deforestation detection model")
    parser.add_argument("--config", type=str, default="config.yaml",
                       help="Path to config file")
    parser.add_argument("--epochs", type=int, default=50,
                       help="Number of epochs to train")
    parser.add_argument("--batch_size", type=int, default=16,
                       help="Batch size for training")
    parser.add_argument("--test_mode", action="store_true",
                       help="Run in test mode with dummy data")
    
    args = parser.parse_args()
    main(args)
