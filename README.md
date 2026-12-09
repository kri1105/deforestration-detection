<div align="center">

# 🌳 ForestWatch Orbital

**Draw a forest on a 3D globe. Compare two dated satellite views. Measure possible forest loss in hectares —<br>and see exactly how much of the forest the clouds hid.**

<br>

![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/pytorch-2.0-EE4C2C?style=flat-square&logo=pytorch&logoColor=white)
![Streamlit](https://img.shields.io/badge/streamlit-1.28-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![Sentinel-2](https://img.shields.io/badge/imagery-Sentinel--2%20L2A-0B3D91?style=flat-square)
![Held-out forest IoU](https://img.shields.io/badge/held--out%20forest%20IoU-0.948-4ade80?style=flat-square)
![Tests](https://img.shields.io/badge/tests-35%20offline-4ade80?style=flat-square)
![No API key](https://img.shields.io/badge/API%20key-not%20needed-4ade80?style=flat-square)

<br>

<img src="docs/hero.png" alt="Comparison map of Ponta do Abunã, Brazil: dashed green forest boundary, orange possible-loss patches, blue possible-gain patches and grey areas that could not be compared, over a dated Sentinel-2 image" width="880">

<sub>Ponta do Abunã, Brazil · 15 Aug 2025 → 23 Nov 2026 &nbsp;·&nbsp;
🟧 possible loss &nbsp; 🟦 possible gain &nbsp; ⬜ not comparable &nbsp; <code>- - -</code> forest boundary</sub>

<br><br>

[Quick start](#quick-start) &nbsp;·&nbsp;
[How it works](#how-it-works) &nbsp;·&nbsp;
[Reading a result](#reading-a-result) &nbsp;·&nbsp;
[Model performance](#model-performance-and-limits) &nbsp;·&nbsp;
[Training](#train-and-evaluate-the-model) &nbsp;·&nbsp;
[Monitoring](#run-a-monitored-workspace) &nbsp;·&nbsp;
[Docs](#documentation)

</div>

<br>

## Highlights

<table>
<tr>
<td width="33%" valign="top">

**🌍 Explore**

Rotate a 3D Earth, search a place and draw a boundary around any forest. Navigating never downloads imagery or runs a model.

</td>
<td width="33%" valign="top">

**🛰️ Pick clear dates**

Every Sentinel-2 date is scored by how much of *your* forest it sees clearly — and the pair by how much both see.

</td>
<td width="33%" valign="top">

**🪞 Compare**

Two linked maps of the actual dated scenes: synchronized zoom, mirrored cursor, cloud and change layers.

</td>
</tr>
<tr>
<td valign="top">

**🧠 Detect**

A U-Net maps forest on both dates on one 10 m grid. Change is measured only where both dates are usable.

</td>
<td valign="top">

**🔎 Inspect & export**

Step through loss patches largest-first, hide the overlay to check the evidence, export GeoTIFF, CSV or GeoJSON.

</td>
<td valign="top">

**🔁 Save & monitor**

Results reopen with the same dates and totals. Monitored forests are re-checked automatically against a fixed baseline.

</td>
</tr>
</table>

<br>

## Quick start

From the repository root, with Python 3.11 and an internet connection:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -r requirements-deploy.txt
python -m streamlit run app.py
```

Open the local URL Streamlit prints (usually <http://localhost:8501>).

| You want to… | Do this |
|:--|:--|
| **Explore imagery** — no model needed | Choose **Try demo forest** or draw a boundary → **Find imagery** → pick a baseline and a later date → **Compare these dates**. No satellite API key is required. |
| **Detect change** | Choose **Start detection** in the comparison view. |

> [!NOTE]
> A fresh clone does **not** include trained weights. To detect change, first
> [train and evaluate the model](#train-and-evaluate-the-model), or place a compatible checkpoint at
> `models/checkpoint/forest_unet.pt`.

<br>

## How it works

```mermaid
flowchart LR
    A["🌍 Draw a<br/>boundary"] --> B["🛰️ Search<br/>Sentinel-2"]
    B --> C["☁️ Measure clear<br/>coverage in the forest"]
    C --> D["📐 Align both dates<br/>on one 10 m grid"]
    D --> E["🧠 Predict forest<br/>on each date"]
    E --> F["🔀 Compare where<br/>both are usable"]
    F --> G["💾 Save · inspect<br/>· export"]
```

1. **Find clear observations.** The app searches the [Sentinel-2 catalog](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a)
   and uses Sentinel-2's own scene classification to measure clear coverage *inside your boundary* —
   not across the whole satellite tile. The globe basemap is for navigation only; the comparison maps show the dated observations.
2. **Compare like with like.** Both observations are aligned to the same 10 m UTM grid, so each pixel is the same
   100 m² of ground on both dates. A U-Net uses red, green, blue and near-infrared reflectance to predict forest on each date.
3. **Inspect the difference.** Masks are compared only where both dates are usable. Inspect individual loss patches on the
   linked maps, then export a GeoTIFF change mask, a CSV summary or GeoJSON loss patches.

<details>
<summary><b>Details that keep the numbers honest</b></summary>
<br>

- **Reflectance offset.** Sentinel-2 products from processing baseline 04.00 (January 2022) onward carry a −1000 offset.
  It is applied before normalization; without it, recent images look brighter than older ones — which a model reads as change.
- **Native resolution.** Prediction runs at 10 m in overlapping 512 px tiles that are blended together. Images are never resized.
- **Clouds are not land cover.** Cloud, shadow and missing data on either date make a pixel *not observed*. It is excluded from
  every total, never counted as non-forest.
- **Exact areas.** A 10 × 10 pixel patch is exactly one hectare (0.01 km²).
- **Reopen = recompute.** When a saved result is reopened, its totals are recalculated from the saved raster and checked.

</details>

<br>

## Reading a result

| Class | Meaning |
|:--|:--|
| 🟩 **Stable forest** · 🟫 **stable non-forest** | No retained change from the baseline class. |
| 🟧 **Possible loss** · 🟦 **possible gain** | Forest became non-forest, or vice versa, in a patch of at least 0.5 ha. Smaller changes are folded back into the baseline class. |
| ⬜ **Not observed** | Cloud, shadow or missing data affected at least one date. These pixels are excluded, **not** counted as non-forest. |

<table>
<tr>
<td align="center" width="25%"><h3>57.9 ha</h3><sub>POSSIBLE LOSS</sub></td>
<td align="center" width="25%"><h3>5.3 %</h3><sub>OF BASELINE FOREST<br>visible on both dates</sub></td>
<td align="center" width="25%"><h3>1,086.9 ha</h3><sub>BASELINE FOREST<br>visible on both dates</sub></td>
<td align="center" width="25%"><h3>478.4 ha</h3><sub>COULD NOT BE<br>COMPARED</sub></td>
</tr>
</table>

<sub>The example above, 15 Aug 2025 → 23 Nov 2026. The 5.3 % is a share of the baseline forest visible on both dates — <b>not</b> 5.3 % of the entire boundary.</sub>

> [!IMPORTANT]
> **Possible loss is not proof of deforestation or of its cause.** A clearing, a burn scar and a leftover cloud shadow
> can look alike. Inspect the imagery on both dates before interpreting a patch.

<br>

## Model performance and limits

The evaluated model was trained and tested on geographically separate **tropical moist forest** regions —
31 for training, 5 for validation and 7 for testing, so test regions are places the model never saw.
Its forest label is ESA WorldCover tree cover plus mangroves, so a plantation with a closed canopy can count as forest.

| Held-out check | Result |
|:--|:--|
| Agreement with ESA WorldCover across seven test regions (intersection over union) | Forest **0.948** · non-forest **0.760** |
| Forest pixels flagged as loss on same-year pairs used as an unchanged reference | **1.6 %**, before filtering small patches |
| Reference loss area detected within 30 m across six regions, 2018 → 2023 | **72 %** of reference loss pixels — not 72 % of individual clearings |

<details>
<summary><b>Results by region</b> — strong in the Amazon, weak in West and Central Africa</summary>
<br>

| Test region | Forest IoU | Non-forest IoU | Reference loss detected within 30 m |
|:--|--:|--:|--:|
| Madre de Dios, Peru | 0.982 | 0.702 | 95 % |
| Acre, Brazil | 0.950 | 0.905 | 91 % |
| Pará (Altamira), Brazil | 0.888 | 0.840 | 80 % |
| Petén, Guatemala | 0.998 | 0.562 | 39 % |
| East Cameroon | 0.995 | 0.519 | 29 % |
| Taï, Côte d'Ivoire | 0.933 | 0.477 | 14 % |
| East Kalimantan, Indonesia | 0.931 | 0.195 | — |

Where clearings are small and scattered, and cocoa agroforestry is labelled tree cover, much of the reference loss is missed.

</details>

These are comparisons against land-cover products, not field verification. Performance has not been validated
outside this study setting — not in dry or temperate forest, and not with other sensors.

<br>

## Train and evaluate the model

With the virtual environment active:

```bash
python -m pip install -r requirements.txt
python -m tools.build_dataset      # Sentinel-2 reflectance + WorldCover labels for every region
python train.py                    # picks the checkpoint and threshold on validation regions
python -m tools.evaluate           # held-out segmentation and change metrics
```

Training writes `models/checkpoint/forest_unet.pt`. Evaluation writes `eval.json`, figures and `MODEL_CARD.md`
alongside it. These are **local outputs**, not files included in a fresh clone.
`python train.py --smoke` exercises the training loop on synthetic data in seconds — it does not produce a model for real detections.

<br>

## Run a monitored workspace

In the comparison view, open **Monitor** and opt in with a fixed baseline date. Each check measures
**cumulative change since that date** — do not add successive loss totals together. A cloudy pass is recorded and
leaves the last usable result in place.

```bash
python -m tools.worker --once      # check opted-in forests now
python -m tools.worker --status    # inspect monitoring state
docker compose up --build          # app + recurring worker with persistent storage
```

> [!WARNING]
> Everyone with access shares one workspace. Put the app behind authentication or a VPN before exposing it.
> Compose mounts the local checkpoint directory read-only; it does not download weights.

<br>

## Documentation

| Guide | What's inside |
|:--|:--|
| [**Developer guide**](docs/development.md) | Follow one forest through the code: selection, search, prediction, measurement, persistence · training and evaluation · tests |
| [**Operations guide**](docs/operations.md) | Shared deployment, weights, storage and backups, scheduling, load limits, diagnosing stale results |

Run the offline test suite with `python -m pytest tests -q` after installing `requirements.txt`.

<br>

## Credits

- **Imagery** — Contains modified Copernicus Sentinel data, accessed via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/).
  The undated Esri World Imagery basemap is for navigation only.
- **Labels and evaluation** — [ESA WorldCover](https://esa-worldcover.org/) and
  [Impact Observatory annual land cover](https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02), both CC BY 4.0.
- **Map interface** — CesiumJS, Leaflet, and OpenStreetMap Nominatim place search.

<br>

<div align="center">
<sub>Every number on this page is measured — and every result says <i>possible</i>.</sub>
</div>
