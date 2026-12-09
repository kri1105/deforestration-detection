# Deforestation Detection Project - File Index & Guide

## 📋 Complete File Listing

```
deforestation-detection/
│
├── 📄 Documentation Files
│   ├── README.md                    # Full project documentation
│   ├── QUICKSTART.md               # Step-by-step setup guide
│   ├── PROJECT_SUMMARY.md          # Component overview & status
│   └── FILE_INDEX.md               # This file
│
├── 🤖 Model Architecture
│   ├── models/
│   │   ├── __init__.py             # Module exports
│   │   └── unet.py                 # U-Net implementation (150 lines)
│   │                                 # - DoubleConv: Conv→BN→ReLU blocks
│   │                                 # - Down: MaxPool→Conv downsampling
│   │                                 # - Up: Upsample→Conv upsampling
│   │                                 # - UNet: Full encoder-decoder
│   │
├── 🔧 Core Modules
│   ├── src/
│   │   ├── __init__.py             # Module exports
│   │   │
│   │   ├── data_loader.py          # Data pipeline (150 lines)
│   │   │   ├── ForestDataset       # PyTorch dataset class
│   │   │   │   • Loads image/mask pairs
│   │   │   │   • Resizes to 256×256
│   │   │   │   • Applies augmentation
│   │   │   │
│   │   │   ├── DataAugmentation    # Augmentation operations
│   │   │   │   • Random rotation
│   │   │   │   • Horizontal/vertical flip
│   │   │   │   • Brightness adjustment
│   │   │   │
│   │   │   └── get_data_loaders()  # Factory for creating DataLoaders
│   │   │       • Splits into train/val
│   │   │       • Handles batching
│   │   │       • Multi-worker support
│   │   │
│   │   ├── metrics.py              # Evaluation metrics (100 lines)
│   │   │   ├── DiceLoss            # Dice coefficient loss
│   │   │   ├── CombinedLoss        # Dice + BCE weighted sum
│   │   │   ├── IoUMetric           # Intersection over Union
│   │   │   └── DiceMetric          # Per-sample Dice calculation
│   │   │
│   │   ├── training.py             # Training pipeline (200 lines)
│   │   │   ├── Trainer class       # Main training orchestrator
│   │   │   │   • train_epoch()     • Single epoch training
│   │   │   │   • validate()        • Validation loop
│   │   │   │   • fit()             • Full training loop
│   │   │   │   • save_checkpoint() • Model persistence
│   │   │   │   • save_history()    • Training logs
│   │   │   │
│   │   │   └── train_model()       # High-level training function
│   │   │
│   │   └── inference.py            # Prediction & analysis (200 lines)
│   │       ├── Inferencer          # Model prediction class
│   │       │   • predict()         • Single image prediction
│   │       │   • predict_batch()   • Batch predictions
│   │       │   • _preprocess()     • Image preprocessing
│   │       │   • _postprocess()    • Binary mask generation
│   │       │
│   │       ├── ChangeDetection     # Multi-date analysis
│   │       │   • detect_changes()  • Find deforestation areas
│   │       │   • calculate_forest_cover() • Coverage stats
│   │       │
│   │       └── TimeSeriesAnalysis  # Temporal trends
│   │           • add_observation() • Track over time
│   │           • get_deforestation_rate() • Calculate trends
│   │           • get_summary()     • Generate report
│   │
├── 🎯 Training & Scripts
│   ├── train.py                    # CLI training entry point (150 lines)
│   │   • Argument parsing
│   │   • Config loading
│   │   • Model instantiation
│   │   • Training orchestration
│   │   • Test mode with dummy data
│   │
├── 🌐 Web Application
│   ├── app.py                      # Streamlit web UI (200 lines)
│   │   ├── Page: Home              • Project overview
│   │   ├── Page: Model Inference   • Single image prediction
│   │   ├── Page: Change Detection  • Multi-date comparison
│   │   └── Page: Analysis          • Time series trends
│   │
├── ⚙️ Configuration
│   ├── config.yaml                 # Centralized settings (50 lines)
│   │   ├── model:         U-Net hyperparameters
│   │   ├── training:      Learning parameters
│   │   ├── data:          Dataset configuration
│   │   ├── augmentation:  Data augmentation settings
│   │   ├── inference:     Prediction parameters
│   │   ├── change_detection: Analysis thresholds
│   │   └── paths:         File locations
│   │
├── 📦 Dependencies
│   └── requirements.txt             # Python package list
│       ├── Deep Learning:   torch, torchvision, pytorch-lightning
│       ├── Data Processing: numpy, pandas, rasterio, geopandas
│       ├── Visualization:   matplotlib, plotly, folium, seaborn
│       ├── Web:            streamlit, streamlit-folium
│       ├── Geospatial:     shapely, sentinelsat
│       └── Utils:          pyyaml, tqdm, python-dotenv, jupyter
│
└── 📂 Data Directories (To be populated)
    ├── data/
    │   ├── train/
    │   │   ├── images/              # Training satellite images
    │   │   └── masks/               # Training forest masks
    │   ├── val/
    │   │   ├── images/              # Validation images
    │   │   └── masks/               # Validation masks
    │   └── test/
    │       ├── images/              # Test images
    │       └── masks/               # Test masks
    │
    └── models/checkpoint/           # Model checkpoints (generated)
        ├── best.pt                  # Best model weights
        ├── checkpoint_epoch_*.pt    # Per-epoch checkpoints
        └── history.json             # Training history
```

---

## 📖 File Descriptions

### Documentation Files

| File | Purpose | Key Content |
|------|---------|------------|
| **README.md** | Full documentation | Project overview, setup, architecture, tech stack |
| **QUICKSTART.md** | Quick setup guide | Installation, data prep, training, troubleshooting |
| **PROJECT_SUMMARY.md** | Component overview | Status, features, benchmarks, next steps |
| **FILE_INDEX.md** | This file | Navigation guide |

### Core Python Modules

| File | Purpose | Key Classes/Functions |
|------|---------|---------------------|
| **models/unet.py** | U-Net architecture | `UNet`, `DoubleConv`, `Down`, `Up` |
| **src/data_loader.py** | Data pipeline | `ForestDataset`, `DataAugmentation`, `get_data_loaders()` |
| **src/metrics.py** | Loss & metrics | `DiceLoss`, `CombinedLoss`, `IoUMetric`, `DiceMetric` |
| **src/training.py** | Training loop | `Trainer`, `train_model()` |
| **src/inference.py** | Predictions | `Inferencer`, `ChangeDetection`, `TimeSeriesAnalysis` |
| **train.py** | CLI training | Argument parsing, training orchestration |
| **app.py** | Web interface | Streamlit app with 4 pages |

### Configuration Files

| File | Purpose | Format |
|------|---------|--------|
| **config.yaml** | All settings | YAML key-value pairs |
| **requirements.txt** | Dependencies | pip package list with versions |

---

## 🔄 Data Flow Diagram

```
Raw Satellite Images
        ↓
[data_loader.py]
        ↓
Preprocessing & Augmentation
        ↓
Training Batches
        ↓
[unet.py] → U-Net Model
        ↓
[metrics.py] → Loss Calculation
        ↓
[training.py] → Gradient Update
        ↓
Best Checkpoint Saved
        ↓
[inference.py] → Prediction Pipeline
        ↓
Forest Masks + Change Detection
        ↓
[app.py] → Web Interface Visualization
```

---

## 🎓 Code Examples by Use Case

### Example 1: Load Data
```python
from src.data_loader import get_data_loaders

train_loader, val_loader = get_data_loaders(
    train_dir='data/train',
    val_dir='data/val',
    batch_size=16
)
```
**File**: `src/data_loader.py` lines 85-110

### Example 2: Create Model
```python
from models.unet import UNet

model = UNet(
    in_channels=3,
    out_channels=1,
    features=64,
    bilinear=True
)
```
**File**: `models/unet.py` lines 100-115

### Example 3: Train Model
```python
from src.training import Trainer

trainer = Trainer(model, device='cuda')
trainer.fit(train_loader, val_loader, epochs=50)
```
**File**: `src/training.py` lines 70-120

### Example 4: Make Predictions
```python
from src.inference import Inferencer

inferencer = Inferencer('models/checkpoint/best.pt')
mask = inferencer.predict('image.png')
```
**File**: `src/inference.py` lines 80-100

### Example 5: Detect Changes
```python
from src.inference import ChangeDetection

changes, pixels, area = ChangeDetection.detect_changes(
    mask_before, mask_after
)
print(f"Deforested: {area} km²")
```
**File**: `src/inference.py` lines 160-180

### Example 6: Run Web App
```bash
streamlit run app.py
```
**File**: `app.py`

### Example 7: Train from CLI
```bash
python3 train.py --config config.yaml --epochs 50
```
**File**: `train.py`

---

## 🔍 Module Dependencies

```
train.py
├── models.unet (UNet model)
├── src.training (Trainer class)
└── src.data_loader (DataLoaders)

app.py
├── src.inference (Inferencer)
├── src.data_loader (optional for uploads)
└── External: streamlit, plotly, folium

src/training.py
├── models.unet (UNet)
├── src.metrics (Loss & Metrics)
└── PyTorch

src/inference.py
├── models.unet (UNet)
├── PyTorch & NumPy
└── Standalone inference

src/metrics.py
├── PyTorch only
└── Standalone metrics
```

---

## 📊 Statistics

| Metric | Value |
|--------|-------|
| **Total Files** | 15 |
| **Total Python Code** | ~2000 lines |
| **Total Documentation** | ~2500 lines |
| **Model Parameters** | ~8.3M |
| **Config Options** | 25+ |
| **CLI Arguments** | 4 |
| **Web Pages** | 4 |
| **Core Classes** | 10 |
| **Utility Functions** | 20+ |

---

## ✅ Checklist for Getting Started

- [ ] Clone/navigate to project directory
- [ ] Read `README.md` for overview
- [ ] Follow `QUICKSTART.md` for installation
- [ ] Run test: `python3 train.py --test_mode`
- [ ] Launch web app: `streamlit run app.py`
- [ ] Prepare real data
- [ ] Configure `config.yaml`
- [ ] Run full training
- [ ] Deploy to production

---

## 🤔 FAQs by File

**Q: How do I modify the model?**  
A: Edit `models/unet.py` and change the `UNet.__init__()` parameters

**Q: How do I add custom data augmentation?**  
A: Extend `DataAugmentation` class in `src/data_loader.py`

**Q: How do I track training progress?**  
A: Check `models/checkpoint/history.json` or modify `src/training.py`

**Q: How do I add new web pages?**  
A: Add new pages to `app.py` using Streamlit's `st.sidebar.radio()`

**Q: How do I use different loss functions?**  
A: Create new loss in `src/metrics.py` and update `src/training.py`

---

## 🚀 Quick Navigation

- **Want to train?** → Read `train.py` and `src/training.py`
- **Want to predict?** → Read `src/inference.py`
- **Want to run app?** → Run `streamlit run app.py`
- **Want to understand data?** → Read `src/data_loader.py`
- **Want to analyze results?** → Check `src/inference.py` analysis classes
- **Want to change config?** → Edit `config.yaml`

---

**Happy Building! 🎉**
