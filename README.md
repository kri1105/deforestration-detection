# Deforestation Detection from Satellite Images

A deep learning project that uses Sentinel-2 satellite imagery and U-Net segmentation to detect and track forest cover changes over time. The pipeline automatically monitors deforestation patterns and visualizes them on an interactive map.

## Project Overview

- **Data Source**: Sentinel-2 satellite imagery (freely available)
- **Model Architecture**: U-Net semantic segmentation
- **Task**: Binary classification (Forest vs Non-Forest) + Multi-date change detection
- **Visualization**: Interactive maps showing deforestation over time

## Project Structure

```
deforestation-detection/
├── data/
│   ├── raw/              # Raw Sentinel-2 tiles
│   ├── processed/        # Preprocessed image tiles
│   └── metadata.csv      # Image metadata and labels
├── models/
│   ├── unet.py          # U-Net architecture
│   └── checkpoint/      # Trained model weights
├── notebooks/
│   ├── 01_data_exploration.ipynb
│   ├── 02_data_preprocessing.ipynb
│   ├── 03_model_training.ipynb
│   └── 04_change_detection.ipynb
├── src/
│   ├── data_loader.py   # Data loading utilities
│   ├── preprocessing.py # Image preprocessing
│   ├── training.py      # Training loop
│   ├── inference.py     # Prediction pipeline
│   └── visualization.py # Interactive map generation
├── app.py              # Flask/Streamlit web app
├── requirements.txt    # Python dependencies
└── config.yaml        # Configuration file
```

## Key Components

### 1. Data Pipeline
- Download Sentinel-2 L2A data via USGS or ESA
- Preprocess: RGB composite creation, normalization, tiling
- Create training/validation/test splits

### 2. Model Architecture
- U-Net with encoder-decoder structure
- Input: 256x256 RGB tiles
- Output: Binary forest/non-forest mask
- Loss: Dice + Binary Crossentropy

### 3. Training
- Fine-tune on 1000s of labeled tiles
- Data augmentation: rotation, flipping, brightness
- Validation on held-out regions
- Save best model checkpoint

### 4. Change Detection
- Predict segmentation masks for multi-date imagery
- Compare masks across time periods
- Identify newly cleared areas
- Calculate deforestation rate and area

### 5. Visualization
- Interactive Folium/Leaflet map
- Overlay change detection results
- Timeline animation
- Statistics dashboard

## Getting Started

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Download sample data:
   ```bash
   python scripts/download_data.py
   ```

3. Run preprocessing:
   ```bash
   python scripts/preprocess.py
   ```

4. Train model:
   ```bash
   python src/training.py --config config.yaml
   ```

5. Launch web app:
   ```bash
   streamlit run app.py
   ```

## Data Sources

- **Sentinel-2 Imagery**: https://scihub.copernicus.eu/
- **Training Labels**: Can use:
  - ESA World Cover 2020
  - USGS Landsat Change Detection
  - Manual annotation tools (CVAT, Labelbox)

## Technologies

- **Deep Learning**: PyTorch
- **Data Processing**: Rasterio, Numpy, Pandas
- **Geospatial**: Folium, Geopandas
- **Web App**: Streamlit
- **Visualization**: Matplotlib, Plotly

## Next Steps

1. Set up development environment
2. Acquire sample Sentinel-2 data
3. Create labeled dataset
4. Build and train U-Net model
5. Implement change detection logic
6. Create interactive visualization
7. Deploy web application
