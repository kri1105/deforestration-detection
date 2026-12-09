# ForestWatch Orbital — forest change from Sentinel-2

Pick a forest on a 3D globe, choose two dated Sentinel-2 observations by how clearly each
sees *that* forest, inspect them side by side, and run a U-Net to measure **possible forest
loss** in hectares — with the area that could not be assessed reported separately.
<div align="center">

# 🌳 ForestWatch Orbital

### Forest change from space — drawn on a globe, measured in hectares, honest about clouds.

Pick any tropical forest on a 3D Earth, choose two dated Sentinel-2 observations by how clearly each
one sees *that* forest, compare them side by side, and let a validated U-Net measure
**possible forest loss** — with the area that could not be seen reported separately, never guessed.

<br>

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.0-EE4C2C?style=flat-square&logo=pytorch&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.28-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![CesiumJS](https://img.shields.io/badge/CesiumJS-1.113-6CADDF?style=flat-square)
![Leaflet](https://img.shields.io/badge/Leaflet-1.9-199900?style=flat-square&logo=leaflet&logoColor=white)
<br>
![Sentinel-2](https://img.shields.io/badge/Data-Sentinel--2%20L2A-0B3D91?style=flat-square)
![Model](https://img.shields.io/badge/Model-VALIDATED-4ade80?style=flat-square)
![Tests](https://img.shields.io/badge/Tests-35%20passing-4ade80?style=flat-square)
![API keys](https://img.shields.io/badge/API%20keys-none%20needed-4ade80?style=flat-square)

<br>

[**Quick start**](#-quick-start) ·
[**How it works**](#-how-it-works) ·
[**The model**](#-the-model) ·
[**Reading the results**](#-reading-the-results) ·
[**Monitoring**](#-automatic-monitoring) ·
[**Deploy**](#-deploying-for-other-people) ·
[**Learn from it**](#-learn-from-this-project)

</div>

<br>

## ✦ At a glance

<table>
<tr>
<td width="25%" align="center"><h3>0.948</h3><sub>FOREST IoU<br>held-out test regions</sub></td>
<td width="25%" align="center"><h3>1.6 %</h3><sub>FALSE LOSS<br>on unchanged date pairs</sub></td>
<td width="25%" align="center"><h3>72 %</h3><sub>CLEARINGS FOUND<br>2018 → 2023, within 30 m</sub></td>
<td width="25%" align="center"><h3>~30 s</h3><sub>DETECTION<br>for a 44 km² forest</sub></td>
</tr>
</table>

> **Demo forest · Ponta do Abunã frontier, Brazil** (2018-06-18 → 2026-11-23)
> 🟧 **1,376.8 ha** possible loss · 54 % of the baseline forest · 52 patches ≥ 0.5 ha ·
> 3,940 ha comparable · 455 ha not observed (cloud) — reported, not counted.

<br>

## ✦ What you can do

| | |
|---|---|
| 🌍 **Explore** | Rotate a 3D globe, search a place, draw and edit a forest boundary (up to 10,000 km²). Moving the globe never downloads data or runs a model. |
| 🛰️ **Find imagery** | Searches Sentinel-2 L2A for a baseline year and the last 180 days, then measures how much of *your* forest each date sees clearly — not the whole 110 km tile. |
| 🪞 **Compare** | Two linked maps of the actual dated scenes: synchronized pan/zoom, mirrored cursor, cloud layer, opacity, Before/After toggle on small screens. |
| 🧠 **Detect** | A U-Net predicts forest on both dates on one 10 m grid; pixels become stable forest, possible loss, possible gain, stable non-forest, or **not observed**. |
| 🔎 **Inspect** | Step through loss patches largest-first (`‹ ›` or `[` `]`), click a patch, press `O` to hide the overlay and check the evidence on both dates. |
| 💾 **Save & reopen** | Every result is saved with its boundary, scene IDs, dates, model version and threshold — and reopens later with the same totals, re-verified from the raster. |
| 📦 **Export** | GeoTIFF class raster, CSV summary, GeoJSON loss patches. |
| 🔁 **Monitor** | Opt a forest in; a worker checks for new passes against a fixed baseline, skips duplicates, and never lets a cloudy pass replace the last valid result. |

<br>

## ✦ Quick start

```bash
cd deforestation-detection
python3.11 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Then open **http://localhost:8501** → **Try demo forest** → **Find imagery** → **Compare these dates** → **Start detection**.

> [!NOTE]
> **No accounts or API keys.** Imagery comes from the free
> [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a) catalog.
> Detection needs the trained checkpoint in `models/checkpoint/` — see [Train it yourself](#-train-it-yourself).

<br>

## ✦ How it works

```mermaid
flowchart LR
    A["🌍 Globe<br/>draw a boundary"] --> B["🛰️ STAC search<br/>Planetary Computer"]
    B --> C["☁️ Clear coverage<br/>inside the forest"]
    C --> D["📅 Choose two<br/>observations"]
    D --> E["📐 One 10 m UTM grid<br/>both dates aligned"]
    E --> F["🧠 U-Net<br/>forest mask × 2"]
    F --> G["🔀 Per-pixel change<br/>+ 0.5 ha patch filter"]
    G --> H["💾 Save · verify<br/>· export"]
    H --> I["🔁 Scheduled<br/>monitoring"]
```
Globe (CesiumJS)  →  Imagery (pick two dates)  →  Compare + detect (linked Leaflet maps)
draw a boundary      clear coverage inside the     dated scenes, cloud mask, change overlay,
                     forest, shared clear view      hectares, GeoTIFF / CSV export
```

## Run the app
```bash
source venv/bin/activate
streamlit run app.py
```
No API keys: imagery comes from [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a)
(Sentinel-2 L2A, ESA WorldCover, Impact Observatory LULC). The globe basemap (Esri) is for navigation only;
all evidence panes show the specific dated scenes listed beside them.

## Saved forests and results
The left sidebar lists saved forests. **Save forest** on the globe stores a boundary; every
detection run is saved automatically to `workspace/forests/<forest>/analyses/<analysis>/`:

| File | Contents |
|---|---|
| `change.tif` | Class raster on the 10 m UTM grid (0 not observed · 1 stable forest · 2 possible loss · 3 possible gain · 4 stable non-forest · 255 outside), tagged with dates, scene IDs, model version, threshold |
| `patches.geojson` | Possible-loss patches, largest first, with area and centroid |
| `analysis.json` | Boundary, dates, scene IDs and items, model version + threshold, settings, totals, map layers |

**Open result** reopens it with the same scenes, dates and totals — no new catalog search. The
totals are recomputed from `change.tif` on every reopen and checked against the saved ones
(badge *SAVED · VERIFIED*). The analysis id is a hash of boundary, scene IDs, model version and
settings, so running the same inputs again replaces the result instead of duplicating it.
Set `FORESTWATCH_HOME` to keep the workspace elsewhere.

On the comparison maps, step through loss patches with **‹ ›** (or `[` `]`), click a patch to
select it, and press **O** to hide the overlay — the selected patch keeps a white outline so
the imagery underneath can be checked on both dates. Panning, opacity and layer toggles
never rerun anything.

## Monitoring (automatic checks)
In the comparison view, **Monitor → Monitor from <baseline date>** opts a forest in. That baseline
observation is then **fixed**: every check compares the newest clear Sentinel-2 observation with it,
so each result is *cumulative change since the baseline date* — results from different checks
overlap and are never added together.

```bash
python -m tools.worker --once      # check every monitored forest now (cron / launchd / cloud scheduler)
python -m tools.worker             # long-running: checks each forest every 24 h + runs queued jobs
python -m tools.worker --status    # monitoring state per forest + last 24 h of usage
```
Example crontab line (daily at 06:00): `0 6 * * * cd /path/to/repo && venv/bin/python -m tools.worker --once`

For each forest, `monitor.json` tracks separately **last checked**, **latest acquisition** and
**last usable result**, plus a ledger of every observation already handled:

| Situation | What happens |
|---|---|
| Same catalog results as last time | Nothing is measured or analysed again (`up_to_date`) |
| New clear observation | Exactly one analysis, keyed by boundary + scene pair + model version + settings |
| New pass too cloudy (< 60 % clear view shared with the baseline) | Recorded as `too_cloudy`; the previous usable result stays, with its date — never replaced by a zero |
| Catalog / network error | Recorded; retried on later checks (up to 3 attempts), never duplicated |
| Analysis already exists (e.g. run by hand) | Adopted, not redone |
| Two checks of one forest at once | Per-forest file lock; the second one skips |

## Deploying for other people
```bash
docker compose up --build          # app on :8501 + background worker, shared /data volume
```
- **Persistent storage:** saved forests, results, job queue and usage log live on the `workspace` volume
  (`FORESTWATCH_HOME`). The trained checkpoint is mounted read-only from `models/checkpoint/`.
- **Background worker:** with `FORESTWATCH_BACKGROUND=1` (set in compose) the web process never runs the
  model; *Start detection* queues a job and the page refreshes until the worker has saved the result.
  Jobs are deduplicated by analysis id and claimed atomically, so extra workers are safe.
- **Request limits** (`config.yaml → limits`): detection runs per session per hour, and simultaneous runs
  when detection is inline. Boundary size limits are under `selection`.
- **Usage monitoring:** every detection and check is appended to `workspace/usage.jsonl`
  (anonymous session tag, duration, area, outcome); `python -m tools.worker --status` summarises it.
- **Credentials:** none are needed. Planetary Computer data-access tokens are requested by the server
  and used only server-side; the browser receives public tile URLs only.
- **Not included:** user accounts. Everyone who can reach the app shares one workspace, so put it
  behind your organisation's sign-in (reverse proxy / VPN) before exposing it publicly.

## Train and validate the model
```bash
python -m tools.build_dataset   # ~15 min, ~400 MB: 43 tropical regions → data/regions/
python train.py                 # MPS / CUDA / CPU → models/checkpoint/forest_unet.pt
python -m tools.evaluate        # held-out test regions → models/checkpoint/MODEL_CARD.md
python -m pytest tests          # architecture, preprocessing, change accounting, save/reopen, monitoring
```
`python train.py --smoke` checks the training loop on synthetic data in ~10 s.

## Layout
| Path | What it does |
|---|---|
| `app.py` | Streamlit shell: globe → imagery → compare/detect views, session state, downloads |
| `components/globe/` | CesiumJS globe component (draw/edit boundary, search) |
| `ui/` | Theme, geometry (spherical area, limits), comparison map HTML |
| `pipeline/imagery.py` | STAC search, per-forest clear coverage, previews, tile URLs |
| `pipeline/s2.py` | **Single definition of model inputs**: bands B04 B03 B02 B08, reflectance = (DN + offset)/10000 |
| `pipeline/change.py` | 10 m UTM grid, class raster (loss / gain / stable / not observed), hectares, patches, exports |
| `pipeline/store.py` | Saved forests and analyses on disk; reopen + totals verification; dedup ids; job queue, usage log |
| `pipeline/monitor.py` | Scheduled checks against a fixed baseline: ledger, retries, cloudy-pass handling |
| `tools/worker.py` | Background worker (scheduled checks + queued detection), `--status` |
| `Dockerfile`, `docker-compose.yml` | Hosted deployment: app + worker + persistent volume |
| `models/unet.py` | U-Net (logits out) |
| `src/` | Dataset, masked loss/metrics, trainer, tiled inference (`ForestModel`) |
| `tools/` | Region list (geographic splits), dataset builder, evaluation + model card |
| `config.yaml` | Selection limit, request limits, monitoring interval, training settings |

## What the numbers mean
- **Forest** = ESA WorldCover "Tree cover" (≥10 % canopy, trees ≥5 m) + mangroves. Plantations count as forest.
- **Possible loss** = forest on the baseline date, not forest on the later date, clear on both dates,
  in patches ≥ 0.5 ha. Imagery alone does not establish the cause.
- **Not observed** = cloud, shadow or missing data on either date. It is never counted as non-forest.
- Areas come from a 10 m UTM grid: 100 pixels = 1 ha = 0.01 km².
- Scope: tropical moist forest. See `models/checkpoint/MODEL_CARD.md` for measured accuracy and limitations.

<details>
<summary><b>Step by step — what happens to the pixels</b></summary>
<br>

1. **Search.** The boundary is sent to the Planetary Computer STAC API. Scenes from the same satellite
   and UTC day are grouped into one *observation* (a forest can span several MGRS tiles).
2. **Clear coverage.** For every observation, the Sentinel-2 Scene Classification (SCL) layer is read
   *only for the window covering the forest*. Vegetation, bare soil, water and snow count as clear;
   cloud, cirrus, shadow and "unclassified" do not, and clouds are grown by a 60 m buffer to catch their
   soft edges. The two dates are scored by the fraction of the forest that is clear on **both**.
3. **Alignment.** Both dates are reprojected onto **one** grid in the forest's UTM zone with exactly
   10 m pixels — so pixel *(r, c)* is the same patch of ground on both dates, and 100 pixels = 1 ha.
   Images are never resized.
4. **Reflectance.** Bands B04, B03, B02, B08 are converted to surface reflectance with
   `(DN + BOA_ADD_OFFSET) / 10000`. The offset (−1000 since processing baseline 04.00, January 2022)
   is easy to forget — and forgetting it makes every recent image look brighter, i.e. like change.
5. **Prediction.** The U-Net runs in 512 px tiles with 64 px overlap, blended with a smooth window so
   no seams appear, and is thresholded at the value chosen on validation regions (0.71).
6. **Change.** Each pixel inside the boundary gets one class (below). Loss/gain patches smaller than
   0.5 ha are treated as noise and folded back into the stable class.
7. **Accounting.** Areas are pixel counts × 100 m². Loss % is stated against an explicit denominator:
   baseline forest *inside the area clear on both dates*.

</details>

<br>

## ✦ Reading the results

| Class | Meaning | Counted as |
|:--|:--|:--|
| 🟩 **Stable forest** | Forest on both dates | forest |
| 🟧 **Possible loss** | Forest → not forest, clear on both dates, patch ≥ 0.5 ha | loss |
| 🟦 **Possible gain** | Not forest → forest, clear on both dates, patch ≥ 0.5 ha | gain |
| 🟫 **Stable non-forest** | Not forest on both dates | — |
| ⬜ **Not observed** | Cloud, shadow or no data on **either** date | **reported separately — never as non-forest** |

> [!IMPORTANT]
> Results say **possible** forest loss on purpose. Imagery alone does not establish the cause — a
> clearing, a fire scar, a flooded field and a residual cloud shadow can look alike. Always inspect
> a patch on both dates before drawing conclusions.

**Forest** means ESA WorldCover "Tree cover" (≥ 10 % canopy, trees ≥ 5 m) plus mangroves. Tree plantations
count as forest once their canopy closes, so forest → plantation conversion may not appear as loss.

<br>

## ✦ The model

<table>
<tr><td><b>Architecture</b></td><td>U-Net · 4 input bands (R, G, B, NIR) · 32 base features · bilinear decoder · 4.3 M parameters · outputs logits</td></tr>
<tr><td><b>Labels</b></td><td>ESA WorldCover 2021 v200 (2020 v100 for 2020 scenes): tree cover + mangroves = forest; cloud/no-data ignored (label 255)</td></tr>
<tr><td><b>Data</b></td><td>43 tropical deforestation frontiers — Amazon, Congo Basin, West Africa, SE Asia, New Guinea, Central America — 1024 px windows, ~400 MB</td></tr>
<tr><td><b>Splits</b></td><td><b>By geography</b>, never by random tile: 31 train · 5 validation · 7 test regions</td></tr>
<tr><td><b>Training</b></td><td>Masked BCE + Dice · AdamW · one-cycle LR 1e-3 · 25 epochs · batch 16 · 256 px random crops · 90° rotations, flips, brightness ±10 % · best epoch 18 · ~50 min on Apple-silicon GPU (MPS)</td></tr>
<tr><td><b>Threshold</b></td><td>0.71, chosen on validation regions by maximising forest IoU + non-forest IoU</td></tr>
</table>

### Acceptance checks — held-out test regions

| Check | Result | Gate | |
|:--|--:|--:|:-:|
| Forest IoU | **0.948** | ≥ 0.80 | ✅ |
| Non-forest IoU | **0.760** | ≥ 0.60 | ✅ |
| False loss on unchanged pairs (two clear dates, same year) | **1.6 %** | ≤ 3 % | ✅ |
| Known clearings found, 2018 → 2023, within 30 m (vs Impact Observatory LULC) | **72 %** | ≥ 50 % | ✅ |

<details>
<summary><b>Per-region results</b> — where it is strong, and where it is not</summary>
<br>

**Segmentation**

| Region | IoU forest | IoU non-forest | Precision | Recall |
|:--|--:|--:|--:|--:|
| acre_am 🇧🇷 | 0.950 | 0.905 | 0.973 | 0.975 |
| para_altamira 🇧🇷 | 0.888 | 0.840 | 0.945 | 0.937 |
| madre_de_dios 🇵🇪 | 0.982 | 0.702 | 0.998 | 0.984 |
| peten_gt 🇬🇹 | 0.998 | 0.562 | 0.998 | 1.000 |
| east_cameroon 🇨🇲 | 0.995 | 0.519 | 0.997 | 0.998 |
| tai_ci 🇨🇮 | 0.933 | 0.477 | 0.946 | 0.986 |
| east_kalimantan 🇮🇩 | 0.931 | 0.195 | 0.987 | 0.942 |

**Change, 2018 → 2023**

| Region | Reference loss | Model loss | Recall ≤ 30 m | False loss in stable trees |
|:--|--:|--:|--:|--:|
| madre_de_dios | 297 ha | 372 ha | 95 % | 1.31 % |
| acre_am | 372 ha | 595 ha | 91 % | 0.15 % |
| para_altamira | 1,678 ha | 1,730 ha | 80 % | 0.82 % |
| peten_gt | 6 ha | 259 ha | 39 % | 2.34 % |
| east_cameroon | 16 ha | 24 ha | 29 % | 0.22 % |
| tai_ci | 453 ha | 49 ha | 14 % | 0.05 % |

The reference is itself a model, so these numbers bound agreement, not truth.
**Takeaway:** excellent on Amazon frontiers; weak on West/Central African smallholder clearings,
where cocoa agroforestry is labelled "tree cover" and clearings are small and scattered.

</details>

The full report, with figures, is written to [`models/checkpoint/MODEL_CARD.md`](models/checkpoint/MODEL_CARD.md)
by `python -m tools.evaluate`. The app shows a **MODEL VALIDATED** badge only when that evaluation
belongs to the exact checkpoint file in use.

<br>

## ✦ Why the numbers can be trusted

These rules are enforced in code and covered by tests:

- 📐 **One grid, never resized.** Both dates share a 10 m UTM grid; predictions keep the input geometry. *Test: a 10 × 10 px clearing = exactly 1.0 ha.*
- ☁️ **Clouds are not deforestation.** Anything not clear on both dates is *not observed*. *Test: a cloudy patch yields 0 loss.*
- 🔢 **Correct units.** 100 px = 1 ha = 0.01 km². *(The original prototype treated 100 px as 1 km² — 100× too large.)*
- 🧪 **Single preprocessing definition.** `pipeline/s2.py` is used by dataset building, training, evaluation and the app alike.
- 🗺️ **Geographic splits.** Test regions are places the model has never seen — no leakage between neighbouring tiles.
- ✔️ **Reopen = recompute.** Saved totals are recalculated from the saved raster every time a result is reopened.
- 🔁 **Idempotent analyses.** An analysis ID is a hash of boundary + scene IDs + model version + settings, so the same inputs never create a duplicate.

<br>

## ✦ Saved forests and exports

The left sidebar lists saved forests and their results. **Save forest** on the globe stores a boundary;
every detection is saved automatically:

```text
workspace/forests/<forest-id>/
├── forest.json                 name · boundary · baseline year · monitoring opt-in
├── monitor.json                last checked · latest acquisition · last usable result · ledger
└── analyses/<analysis-id>/
    ├── change.tif              class raster, 10 m UTM, tagged with dates, scene IDs, model, threshold
    ├── patches.geojson         possible-loss patches, largest first (area, centroid, bbox)
    └── analysis.json           everything needed to reopen: boundary, observations, settings, totals, map layers
```

| Export | Contents |
|:--|:--|
| **Change mask · GeoTIFF** | `0` not observed · `1` stable forest · `2` possible loss · `3` possible gain · `4` stable non-forest · `255` outside — with a colour table |
| **Summary · CSV** | Forest name, boundary, dates, scene IDs, every area in hectares, settings, model version |
| **Loss patches · GeoJSON** | One feature per patch, largest first, EPSG:4326 |

Set `FORESTWATCH_HOME` to keep the workspace somewhere else.

<br>

## ✦ Automatic monitoring

In the comparison view, **Monitor → Monitor from ‹baseline date›** opts a forest in. That baseline is then
**fixed**: every check compares the newest clear observation with it, so each result is *cumulative change
since the baseline date*. Results from different checks overlap and are never added together.

```bash
python -m tools.worker --once      # check every monitored forest now   (cron · launchd · cloud scheduler)
python -m tools.worker             # run forever: queued jobs + a check per forest every 24 h
python -m tools.worker --status    # state per forest + the last 24 h of usage
```

| Situation | What happens |
|:--|:--|
| Same catalog results as last time | Nothing is measured or analysed again — `up_to_date` |
| A new clear observation | Exactly **one** new analysis |
| A new pass that is too cloudy (< 60 % clear view shared with the baseline) | Recorded as `too_cloudy`; the previous usable result stays, with its date — **never replaced by a zero** |
| Catalog or network error | Recorded and retried on later checks (max 3 attempts), never duplicated |
| The same analysis was already run by hand | Adopted, not redone |
| Two checks of one forest at the same time | Per-forest file lock — the second one skips |

> Real example: on 9 Dec 2026 the demo forest's two newest passes (28 Nov, 8 Dec) had 0 % shared clear view.
> Both were recorded as too cloudy and the 23 Nov result stayed visible.

<br>

## ✦ Deploying for other people

```bash
docker compose up --build          # app on :8501 + background worker + persistent volume
```

| Requirement | How it is met |
|:--|:--|
| **Persistent storage** | Forests, results, job queue and usage log on the `workspace` volume; checkpoint mounted read-only |
| **Background worker** | With `FORESTWATCH_BACKGROUND=1` the web process never runs the model — *Start detection* queues a job, the worker runs it, the page refreshes itself |
| **Request limits** | `config.yaml → limits`: runs per session per hour, simultaneous runs |
| **Usage monitoring** | Every run and check appended to `workspace/usage.jsonl` (anonymous session tag, duration, area, outcome) |
| **Credentials** | None needed. Data-access tokens are fetched and used server-side only; the browser receives public tile URLs |

> [!WARNING]
> There are no user accounts — everyone who can reach the app shares one workspace. Put it behind your
> organisation's sign-in (reverse proxy, VPN) before exposing it publicly.

<br>

## ✦ Train it yourself

```bash
python -m tools.build_dataset      # ~15 min · ~400 MB  → data/regions/   (resumable)
python train.py                    # MPS / CUDA / CPU   → models/checkpoint/forest_unet.pt
python -m tools.evaluate           # held-out regions   → MODEL_CARD.md, eval.json, figures
python -m pytest tests             # 35 tests
```

`python train.py --smoke` checks the training loop on synthetic data in about 10 seconds.
Useful flags: `--epochs`, `--batch-size`, `--lr`, `--features`, `--samples-per-region`, `--device`.

<br>

## ✦ Configuration

<details>
<summary><b><code>config.yaml</code></b> — the settings worth knowing</summary>
<br>

| Key | Default | What it controls |
|:--|:--|:--|
| `selection.max_area_km2` | `10000` | Largest boundary a user may draw (detection itself is capped at 2,500 km²) |
| `limits.detections_per_hour_per_session` | `12` | Rate limit per browser session |
| `limits.max_concurrent_detections` | `1` | Simultaneous inline runs per app process |
| `limits.background_jobs` | `false` | Queue detection for the worker instead of running it in the web process |
| `monitoring.check_interval_hours` | `24` | How often the worker checks each monitored forest |
| `monitoring.lookback_days` | `120` | Catalog window searched on each check |
| `training.*` | — | Epochs, batch size, learning rate, crops per region, workers |

Environment variables: `FORESTWATCH_HOME` (workspace location), `FORESTWATCH_BACKGROUND=1` (worker mode).

</details>

<br>

## ✦ Project structure

```text
deforestation-detection/
├── app.py                     Streamlit shell: globe → imagery → compare/detect, sidebar, downloads
├── components/globe/          CesiumJS globe component (draw/edit boundary, search, HUD)
├── ui/
│   ├── compare.py             linked Leaflet maps · overlays · patch navigator
│   ├── geo.py                 spherical area, boundary validation, demo forest
│   └── theme.py               the console look: dark, mono labels, green accent
├── pipeline/
│   ├── imagery.py             STAC search · clear coverage · previews · tile URLs
│   ├── s2.py                  THE definition of model inputs (bands, reflectance, offset)
│   ├── change.py              10 m grid · class raster · hectares · patches · GeoTIFF/CSV
│   ├── store.py               saved forests/analyses · verification · job queue · usage log
│   └── monitor.py             scheduled checks · ledger · retries · cloudy-pass handling
├── models/unet.py             U-Net
├── src/                       dataset & augmentation · masked loss & metrics · trainer · tiled inference
├── tools/
│   ├── regions.py             the 43 regions and their geographic split
│   ├── build_dataset.py       Sentinel-2 + WorldCover → training windows
│   ├── evaluate.py            acceptance checks → model card
│   └── worker.py              background worker
├── tests/                     model · change accounting · save/reopen · monitoring
├── train.py                   training entry point
├── config.yaml
├── Dockerfile · docker-compose.yml · requirements-deploy.txt
└── workspace/                 your saved forests (created on first save, git-ignored)
```

<br>

## ✦ Tests

```bash
python -m pytest tests -q          # 35 passed — no network needed
```

| Suite | Checks |
|:--|:--|
| `test_model.py` | U-Net shapes and gradients · contiguous augmentations · reflectance offset · masked loss · tiled prediction keeps the grid |
| `test_change.py` | identical masks → 0 loss · 100 px → 1 ha · cloud → not observed · small patches folded · GeoTIFF aligned, area within 1 % |
| `test_store.py` | save → reopen gives the same dates and totals · no duplicates · tampered totals detected · unsafe IDs rejected |
| `test_monitor.py` | two runs → no duplicate work · new scene → one analysis · cloudy scene keeps last result · retries · job queue |

<br>

## ✦ Learn from this project

This project was built as a learning exercise. Reading it passively teaches little — **predict, break,
rebuild and measure** instead. Suggested path, following the data:

| Stage | Read | Do | You understand it when you can explain… |
|:--|:--|:--|:--|
| **1 · Satellite images** | `pipeline/imagery.py`, `pipeline/s2.py` | Plot each band, true vs false colour, NDVI, and the SCL mask for one scene | why near-infrared separates forest; why 2023 images need −1000 and 2019 ones don't |
| **2 · Maps & coordinates** | `make_grid`, `_read_into_grid` | Convert one pixel to UTM metres and to lon/lat by hand | what a CRS and an affine transform are; why both dates share one grid |
| **3 · The model** | `models/unet.py`, `src/metrics.py`, `tools/evaluate.py` | ① Beat a 5-line NDVI threshold baseline? ② Random vs geographic split. ③ Remove the reflectance offset. ④ IoU vs threshold curve | IoU vs accuracy; why the threshold is chosen on validation, never test |
| **4 · Honest change** | `pipeline/change.py`, `tests/test_change.py` | Delete `classify` + `summarize`, rewrite until the tests pass | why "not observed" is never non-forest; why loss % needs a stated denominator |
| **5 · Research** | `MODEL_CARD.md` | Pick a weakness below; hypothesis → change → re-evaluate → write up | how to tell label problems from model problems |
| **6 · Engineering** | `pipeline/store.py`, `pipeline/monitor.py` | Write a test for a case not yet covered | idempotency, atomic writes, locks, job queues, testing with fakes |

> **Tip:** predict the result *before* every run and keep a learning log. A wrong prediction is where the learning happens.

<br>

## ✦ Limitations & roadmap

- [ ] **Africa & SE Asia.** Recall is low in Taï (14 %), East Cameroon (29 %) and Petén (39 %); non-forest IoU is 0.20 in East Kalimantan.
- [ ] **Cloud edges.** Residual cloud and shadow edges missed by SCL create small false *gain* specks.
- [ ] **Training.** Overfits after ~epoch 14 (add early stopping / stronger augmentation); the threshold sweep often hits its 0.80 ceiling.
- [ ] **Scope.** Validated only for tropical moist forest at 10 m Sentinel-2 — not dry or temperate forest, not other sensors.
- [ ] **Labels.** WorldCover is itself a model (~80 % accurate) and counts plantations as forest.
- [ ] **Hosting.** No user accounts; the Docker image has not yet been build-tested.
- [x] Globe, imagery search, comparison workspace, validated model, change accounting, saved results, exports, monitoring, deployment files.

<br>

## ✦ Data & credits

| Source | Used for | License |
|:--|:--|:--|
| [Copernicus Sentinel-2 L2A](https://planetarycomputer.microsoft.com/dataset/sentinel-2-l2a) via Microsoft Planetary Computer | All imagery, model input, cloud masks | Copernicus open data — *contains modified Copernicus Sentinel data* |
| [ESA WorldCover](https://esa-worldcover.org/) 2020 v100 / 2021 v200 | Training labels | CC BY 4.0 |
| [Impact Observatory 10 m LULC](https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02) | Change reference for evaluation | CC BY 4.0 |
| Esri World Imagery | Undated globe basemap (navigation only, never evidence) | Esri terms of use |
| CesiumJS · Leaflet · OpenStreetMap Nominatim | Globe, maps, place search | Apache-2.0 · BSD-2 · ODbL |

<br>

<div align="center">
<sub>Built for learning — every number on this page is measured, and every result says <i>possible</i>.</sub>
<br><br>
🌳
</div>
