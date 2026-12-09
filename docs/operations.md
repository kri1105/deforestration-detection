# Operating ForestWatch

The [Compose configuration](../docker-compose.yml) runs a Streamlit app and a separate worker. The app queues detection jobs; the worker processes them and checks monitored forests. Follow the [quick start](../README.md#quick-start) for a single-user local session instead.

| Task | Where or how |
|---|---|
| Start the shared workspace | `docker compose up --build`; open `http://localhost:8501`. Protect the shared workspace with authentication or a VPN. |
| Supply weights | Train or supply a compatible `models/checkpoint/forest_unet.pt` on the host. Compose mounts the directory read-only. Keep its evaluation report with it when available. |
| Persist results | Compose uses the `workspace` volume. Outside Docker, set `FORESTWATCH_HOME` to override the local workspace location. Back up the workspace and checkpoint separately. |
| Schedule without Compose | Run `python -m tools.worker` continuously, or schedule `python -m tools.worker --once` with cron or launchd. Use `--status` to inspect the last checks. |
| Configure load | See [`limits` and `monitoring`](../config.yaml). Defaults include 12 detection starts per session per hour, one concurrent inline run per process, a 24-hour check interval, and a 120-day catalog lookback. |

Saved forests, analysis records, change rasters, and loss patches live under `forests/` inside the workspace. The usage log is `usage.jsonl`. When investigating a stale result, distinguish **last checked**, **latest acquisition**, and **last usable result**: a successful catalog check need not produce a clear observation.
