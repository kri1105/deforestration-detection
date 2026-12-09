import torch
import numpy as np
from pathlib import Path
from PIL import Image
import json

from models.unet import UNet


class Inferencer:
    """Model inference for predictions"""
    
    def __init__(self, model_path, device='cuda'):
        self.device = device
        self.model = self._load_model(model_path)
    
    def _load_model(self, model_path):
        """Load trained model"""
        checkpoint = torch.load(model_path, map_location=self.device)
        model = UNet(in_channels=3, out_channels=1)
        model.load_state_dict(checkpoint['model_state'])
        model.to(self.device)
        model.eval()
        return model
    
    def predict(self, image, threshold=0.5):
        """Predict forest mask for an image"""
        with torch.no_grad():
            # Preprocess
            image_tensor = self._preprocess(image)
            
            # Predict
            prediction = self.model(image_tensor)
            
            # Postprocess
            mask = self._postprocess(prediction, threshold)
        
        return mask
    
    def predict_batch(self, images, threshold=0.5):
        """Predict masks for a batch of images"""
        predictions = []
        
        with torch.no_grad():
            for image in images:
                image_tensor = self._preprocess(image)
                pred = self.model(image_tensor)
                mask = self._postprocess(pred, threshold)
                predictions.append(mask)
        
        return np.array(predictions)
    
    def _preprocess(self, image):
        """Preprocess image for model"""
        if isinstance(image, str):
            image = Image.open(image).convert("RGB")
        elif isinstance(image, Image.Image):
            image = image.convert("RGB")
        
        # Resize to 256x256
        image = image.resize((256, 256), Image.BILINEAR)
        
        # Normalize
        image_array = np.array(image, dtype=np.float32) / 255.0
        
        # To tensor
        image_tensor = torch.from_numpy(image_array).permute(2, 0, 1)
        image_tensor = image_tensor.unsqueeze(0).to(self.device)
        
        return image_tensor
    
    def _postprocess(self, prediction, threshold=0.5):
        """Postprocess model output"""
        # Binary mask
        mask = (prediction.squeeze(0).squeeze(0).cpu().numpy() > threshold).astype(np.uint8)
        return mask


class ChangeDetection:
    """Detect deforestation changes between two time periods"""
    
    def __init__(self):
        pass
    
    @staticmethod
    def detect_changes(mask_before, mask_after, min_area=100):
        """
        Detect deforestation changes
        
        Returns:
            changes: Boolean mask of changes
            deforested_pixels: Number of pixels deforested
            deforested_area: Approximate area in sq km
        """
        # Forest to non-forest
        deforested = mask_before & ~mask_after
        
        # Count changes
        deforested_pixels = np.sum(deforested)
        
        # Filter by minimum area
        from scipy import ndimage
        labeled, num_features = ndimage.label(deforested)
        sizes = ndimage.sum(deforested, labeled, range(num_features + 1))
        
        # Keep only significant changes
        significant_mask = np.isin(labeled, np.where(sizes > min_area)[0])
        
        # Estimate area (rough conversion: pixels to km²)
        # Sentinel-2 resolution: 10m per pixel, so 100 pixels = 1 sq km
        deforested_area = np.sum(significant_mask) / 100.0
        
        return significant_mask, deforested_pixels, deforested_area
    
    @staticmethod
    def calculate_forest_cover(mask, pixel_to_km2=0.01):
        """Calculate forest cover percentage and area"""
        total_pixels = mask.size
        forest_pixels = np.sum(mask)
        
        forest_percent = 100 * forest_pixels / total_pixels
        forest_area = forest_pixels * pixel_to_km2
        
        return forest_percent, forest_area


class TimeSeriesAnalysis:
    """Analyze deforestation trends over time"""
    
    def __init__(self):
        self.timestamps = []
        self.masks = []
        self.forest_coverage = []
    
    def add_observation(self, timestamp, mask):
        """Add a time-stamped observation"""
        self.timestamps.append(timestamp)
        self.masks.append(mask)
        
        # Calculate coverage
        forest_percent = 100 * np.sum(mask) / mask.size
        self.forest_coverage.append(forest_percent)
    
    def get_deforestation_rate(self):
        """Calculate annual deforestation rate"""
        if len(self.timestamps) < 2:
            return None
        
        from datetime import datetime
        
        # Time difference in years
        t1 = self.timestamps[0]
        t2 = self.timestamps[-1]
        years = (t2 - t1).days / 365.25
        
        # Coverage change
        coverage_change = self.forest_coverage[-1] - self.forest_coverage[0]
        
        # Rate per year
        rate = coverage_change / years
        
        return rate
    
    def get_summary(self):
        """Get analysis summary"""
        return {
            'num_observations': len(self.timestamps),
            'initial_coverage': self.forest_coverage[0] if self.forest_coverage else 0,
            'final_coverage': self.forest_coverage[-1] if self.forest_coverage else 0,
            'deforestation_rate': self.get_deforestation_rate(),
            'timestamps': [t.isoformat() for t in self.timestamps]
        }
