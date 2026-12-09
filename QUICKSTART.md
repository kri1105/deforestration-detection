# Quick Start Guide - Deforestation Detection Project

## 1. Installation

### Prerequisites
- Use Python 3.11 for the pinned dependencies (including on macOS).
- pip or conda
- CUDA 11.8+ (optional, for GPU acceleration)

### Setup Virtual Environment

```bash
# Create virtual environment
python3.11 -m venv venv

# Activate virtual environment
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Upgrade pip
pip install --upgrade pip
```

### Install Dependencies

```bash
# Install all required packages
python -m pip install -r requirements.txt

# Verify installation
python3 -c "import torch; print(f'PyTorch version: {torch.__version__}')"
```

If Rasterio fails to build with `No module named 'pkg_resources'`, make sure
you have the current requirements file, which pins Rasterio 1.3.11 instead
of 1.3.0. The newer patch release provides Python 3.11 macOS wheels, avoiding
the old source build. Retry the installation in your activated environment.

## 2. Project Structure Overview

```
deforestation-detection/
├── models/                 # U-Net architecture
│   ├── __init__.py
│   └── unet.py            # U-Net implementation
├── src/                    # Core modules
│   ├── __init__.py
│   ├── data_loader.py     # Data loading and augmentation
│   ├── metrics.py         # Loss functions and metrics
│   ├── training.py        # Training loop
│   └── inference.py       # Prediction and analysis
├── notebooks/             # Jupyter notebooks (to create)
├── data/                  # Dataset directory (to populate)
│   ├── train/
│   ├── val/
│   └── test/
├── app.py                 # Streamlit web application
├── train.py              # Training entry point
├── config.yaml           # Configuration file
├── requirements.txt      # Python dependencies
└── README.md            # Full documentation
```

## 3. Getting Data

### Option A: Use Sentinel-2 (Free, but requires account)

1. Register at: https://scihub.copernicus.eu/
2. Download Sentinel-2 L2A tiles
3. Use `sentinelsat` library for automated downloads

```python
from sentinelsat import SentinelAPI

# Example
api = SentinelAPI('username', 'password')
footprint = "POLYGON((...))"
products = api.query(footprint, date=('20200101', '20200131'))
api.download_all(products)
```

### Option B: Use Alternative Sources

- **ESA World Cover 2020**: https://esa-worldcover.org/
- **USGS Landsat**: https://earthexplorer.usgs.gov/
- **Google Earth Engine**: https://earthengine.google.com/

### Option C: Create Synthetic Data (For Testing)

```python
import numpy as np
from PIL import Image
import os

# Create dummy data
os.makedirs('data/train/images', exist_ok=True)
os.makedirs('data/train/masks', exist_ok=True)

for i in range(100):
    # Random image
    img = np.random.randint(0, 256, (256, 256, 3), dtype=np.uint8)
    Image.fromarray(img).save(f'data/train/images/image_{i}.png')
    
    # Random mask
    mask = np.random.randint(0, 2, (256, 256), dtype=np.uint8) * 255
    Image.fromarray(mask).save(f'data/train/masks/image_{i}_mask.png')
```

## 4. Training the Model

### Quick Test (With Dummy Data)

```bash
# Train for 1 epoch with test data
python3 train.py --config config.yaml --epochs 1 --batch_size 4 --test_mode
```

### Full Training

```bash
# Edit config.yaml with your data paths, then run:
python3 train.py --config config.yaml --epochs 50 --batch_size 16
```

### Training Configuration

Edit `config.yaml` to customize:
- Model architecture (features, channels)
- Learning rate and batch size
- Augmentation parameters
- Number of epochs

## 5. Running the Web App

### Launch Streamlit App

```bash
streamlit run app.py
```

The app will open at `http://localhost:8501`

### Features Available:
- **Home**: Project overview
- **Model Inference**: Upload single images for prediction
- **Change Detection**: Compare two time periods
- **Analysis**: Time series trends and statistics

## 6. Sample Workflow

### Step 1: Prepare Data

```python
# Create train/val/test splits from your satellite imagery
# Ensure directory structure:
# data/
# ├── train/
# │   ├── images/
# │   └── masks/
# ├── val/
# │   ├── images/
# │   └── masks/
# └── test/
#     ├── images/
#     └── masks/
```

### Step 2: Configure Training

Edit `config.yaml`:
```yaml
training:
  batch_size: 32
  learning_rate: 1e-3
  epochs: 100
```

### Step 3: Train Model

```bash
python3 train.py --config config.yaml
```

### Step 4: Monitor Training

Checkpoints are saved to `models/checkpoint/`:
- `best.pt` - Best model (highest validation IoU)
- `checkpoint_epoch_X.pt` - Epoch checkpoints
- `history.json` - Training history

### Step 5: Run Inference

```python
from src.inference import Inferencer, ChangeDetection
from datetime import datetime

# Load model
inferencer = Inferencer('models/checkpoint/best.pt')

# Single image prediction
mask = inferencer.predict('satellite_image.png')

# Multi-date change detection
mask_before = inferencer.predict('image_2023.png')
mask_after = inferencer.predict('image_2024.png')

# Detect changes
changes, deforested_px, deforested_area = \
    ChangeDetection.detect_changes(mask_before, mask_after)

print(f"Deforested area: {deforested_area} km²")
```

### Step 6: Visualize Results

```bash
streamlit run app.py
```

## 7. Troubleshooting

### GPU Not Found
```python
import torch
print(torch.cuda.is_available())  # Should return True
print(torch.cuda.get_device_name(0))  # GPU name
```

**Solution**: Install PyTorch with CUDA support:
```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

### Out of Memory
- Reduce batch size in config.yaml
- Reduce image size (default: 256×256)
- Use data parallel (multiple GPUs)

### Data Loading Issues
- Verify data directory structure
- Check image formats (PNG, JPG, TIF supported)
- Ensure masks are binary (0 or 255)

## 8. Next Steps

1. **Collect Real Data**: Download Sentinel-2 imagery for your area of interest
2. **Label Data**: Manually label or use pre-labeled datasets
3. **Train Model**: Follow training workflow above
4. **Evaluate**: Check metrics in `history.json`
5. **Deploy**: Host Streamlit app on cloud (Heroku, AWS, GCP)
6. **Monitor**: Set up automated inference pipeline

## 9. Performance Benchmarks

Expected performance on well-labeled data:
- **Dice Score**: 85-95%
- **IoU**: 75-90%
- **Inference Time**: 50-100ms per 256×256 image (GPU)
- **Training Time**: 2-5 hours for 50 epochs (GPU with 1000s of images)

## 10. References

- U-Net Paper: https://arxiv.org/abs/1505.04597
- Sentinel-2 Documentation: https://sentinel.esa.int/web/sentinel/user-guides/sentinel-2-msi
- PyTorch Docs: https://pytorch.org/docs/stable/index.html
- Streamlit Docs: https://docs.streamlit.io/

---

**Questions or Issues?** Check the README.md for more details or create an issue in the repository.
