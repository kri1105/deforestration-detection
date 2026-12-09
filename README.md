# ForestWatch Orbital — forest change from Sentinel-2

Pick a forest on a 3D globe, choose two dated Sentinel-2 observations by how clearly each
sees *that* forest, inspect them side by side, and run a U-Net to measure **possible forest
loss** in hectares — with the area that could not be assessed reported separately.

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
