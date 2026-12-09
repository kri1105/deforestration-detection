import numpy as np
from pathlib import Path
from PIL import Image
import torch
from torchvision import transforms


class ForestDataset(torch.utils.data.Dataset):
    """Dataset for forest segmentation from satellite images"""
    
    def __init__(self, image_dir, mask_dir, transform=None, size=256):
        self.image_dir = Path(image_dir)
        self.mask_dir = Path(mask_dir)
        self.transform = transform
        self.size = size
        
        self.image_files = sorted(list(self.image_dir.glob("*.png")) + 
                                 list(self.image_dir.glob("*.jpg")) +
                                 list(self.image_dir.glob("*.tif")))
    
    def __len__(self):
        return len(self.image_files)
    
    def __getitem__(self, idx):
        img_path = self.image_files[idx]
        mask_path = self.mask_dir / (img_path.stem + "_mask.png")
        
        # Load image and mask
        image = Image.open(img_path).convert("RGB")
        mask = Image.open(mask_path).convert("L")
        
        # Resize
        image = image.resize((self.size, self.size), Image.BILINEAR)
        mask = mask.resize((self.size, self.size), Image.NEAREST)
        
        # Convert to numpy
        image = np.array(image, dtype=np.float32) / 255.0
        mask = np.array(mask, dtype=np.float32) / 255.0
        
        # Apply transforms
        if self.transform:
            image, mask = self.transform(image, mask)
        
        # Convert to tensors
        image = torch.from_numpy(image).permute(2, 0, 1)  # HWC -> CHW
        mask = torch.from_numpy(mask).unsqueeze(0)  # HW -> 1HW
        
        return image, mask


class DataAugmentation:
    """Data augmentation for satellite images"""
    
    def __init__(self, rotation=20, h_flip=True, v_flip=True, brightness=0.2):
        self.rotation = rotation
        self.h_flip = h_flip
        self.v_flip = v_flip
        self.brightness = brightness
    
    def __call__(self, image, mask):
        # Random rotation
        if np.random.rand() > 0.5 and self.rotation > 0:
            angle = np.random.uniform(-self.rotation, self.rotation)
            image = Image.fromarray((image * 255).astype(np.uint8))
            mask = Image.fromarray((mask * 255).astype(np.uint8))
            image = image.rotate(angle, fillcolor=0)
            mask = mask.rotate(angle, fillcolor=0)
            image = np.array(image) / 255.0
            mask = np.array(mask) / 255.0
        
        # Random horizontal flip
        if np.random.rand() > 0.5 and self.h_flip:
            image = np.fliplr(image)
            mask = np.fliplr(mask)
        
        # Random vertical flip
        if np.random.rand() > 0.5 and self.v_flip:
            image = np.flipud(image)
            mask = np.flipud(mask)
        
        # Random brightness adjustment
        if np.random.rand() > 0.5 and self.brightness > 0:
            factor = np.random.uniform(1 - self.brightness, 1 + self.brightness)
            image = np.clip(image * factor, 0, 1)
        
        return image, mask


def get_data_loaders(train_dir, val_dir, batch_size=16, num_workers=4):
    """Create training and validation data loaders"""
    
    augmentation = DataAugmentation()
    
    train_dataset = ForestDataset(
        train_dir / "images",
        train_dir / "masks",
        transform=augmentation
    )
    
    val_dataset = ForestDataset(
        val_dir / "images",
        val_dir / "masks",
        transform=None
    )
    
    train_loader = torch.utils.data.DataLoader(
        train_dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=True
    )
    
    val_loader = torch.utils.data.DataLoader(
        val_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=True
    )
    
    return train_loader, val_loader
