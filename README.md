# ForestWatch Orbital

Select a forest on a 3D globe and compare two dated Sentinel-2 observations. ForestWatch highlights **possible forest loss**, measures it in hectares, and reports how much of the forest was hidden by clouds or missing data.

![ForestWatch comparison workspace showing the forest boundary and change overlay for Ponta do Abunã, Brazil](docs/comparison.png)

*Ponta do Abunã, Brazil. Orange marks possible loss, blue marks possible gain, and grey marks areas that could not be compared. Toggle the overlay to inspect the satellite imagery.*

## Quick start

From the repository root, with Python 3.11 and an internet connection:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -r requirements-deploy.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit (usually <http://localhost:8501>).

- **Explore imagery, no model needed:** Select **Try demo forest** or draw a boundary. Choose **Find imagery**, pick a baseline and comparison date, then **Compare these dates**. No satellite API key is required.
- **Detect change:** Select **Start detection** in the comparison view. A fresh clone does **not** include trained weights. First [train and evaluate the model](#train-and-evaluate-the-model), or supply a compatible checkpoint at `models/checkpoint/forest_unet.pt`.

## How it works

1. **Find clear observations.** The app searches the [Sentinel-2 catalog](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a) and measures clear coverage *inside your boundary*. The globe basemap is for navigation; the comparison maps show dated observations.
2. **Compare like with like.** Both observations are aligned to the same 10 m grid. A U-Net uses red, green, blue, and near-infrared reflectance to predict forest cover on each date.
3. **Inspect the difference.** Compare masks only where both dates are usable. Inspect individual loss patches on the linked maps, then export a GeoTIFF change mask, CSV summary, or GeoJSON loss patches.

## Reading a result

| Class | Meaning |
|---|---|
| Stable forest / stable non-forest | No retained change from the baseline class. |
| Possible loss / possible gain | Forest became non-forest, or vice versa, in a patch of at least 0.5 ha. Smaller changes are folded into the baseline class. |
| Not observed | Cloud, shadow, or missing data affected at least one date. These pixels are excluded, **not** counted as non-forest. |

In the example above (15 Aug 2025 to 23 Nov 2026), **57.9 ha** were flagged as possible loss. That is **5.3% of the 1,086.9 ha of baseline forest visible on both dates**, not 5.3% of the entire boundary. Another **478.4 ha** could not be compared.

## Model performance and limits

The evaluated model was trained and tested on geographically separate **tropical moist forest** regions. Its forest label includes tree cover and mangroves, so a plantation with a closed canopy can count as forest.

| Held-out check | Result |
|---|---|
| Agreement with ESA WorldCover across seven test regions (intersection over union) | Forest **0.948**; non-forest **0.760** |
| Forest pixels flagged as loss on same-year pairs used as an unchanged reference | **1.6%**, before filtering small patches |
| Reference loss area detected within 30 m across six regions, 2018 to 2023 | **72%** of reference loss pixels, not 72% of individual clearings |

These are comparisons against land-cover products, not field verification. Results vary by region: reference loss recall was 95% in Madre de Dios and 14% in Taï. **Possible loss is not proof of deforestation or its cause.** Inspect the imagery before interpreting a patch; performance has not been validated outside the study setting.

## Train and evaluate the model

With the virtual environment active:

```bash
python -m pip install -r requirements.txt
python -m tools.build_dataset
python train.py
python -m tools.evaluate
```

Training writes `models/checkpoint/forest_unet.pt`. Evaluation writes `eval.json`, figures, and `MODEL_CARD.md` alongside it. These are **local outputs**, not files included in a fresh clone.

## Run a monitored workspace

In the comparison view, open **Monitor** and opt in with a fixed baseline date. Each check measures cumulative change since that date; **do not add successive loss totals together**. A cloudy pass leaves the last usable result in place.

```bash
python -m tools.worker --once     # check opted-in forests now
python -m tools.worker --status   # inspect monitoring state
```

To run the app and recurring worker together with persistent storage:

```bash
docker compose up --build
```

**Hosting warning:** Everyone with access shares one workspace. Put the app behind authentication or a VPN before exposing it. Compose mounts the local checkpoint directory read-only; it does not download weights. See the [operations guide](docs/operations.md) for storage, limits, and scheduling.

## Developer resources and credits

- [Developer guide](docs/development.md): code map, processing details, configuration, and tests. Run the offline suite with `python -m pytest tests -q` after installing the development requirements.
- **Imagery:** Contains modified Copernicus Sentinel data, accessed via Microsoft Planetary Computer. The undated Esri World Imagery basemap is for navigation only.
- **Labels and evaluation:** [ESA WorldCover](https://esa-worldcover.org/) and [Impact Observatory annual land cover](https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02), both CC BY 4.0.
- **Map interface:** CesiumJS, Leaflet, and OpenStreetMap Nominatim place search.
