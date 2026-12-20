# Configuration

All settings via environment variables or `.env` file at repo root.

## Core

| Variable | Default | Description |
|----------|---------|-------------|
| `COMFYOPS_COMFYUI_HOST` | `127.0.0.1` | ComfyUI host address |
| `COMFYOPS_COMFYUI_PORT` | `11086` | ComfyUI HTTP API port |
| `COMFYOPS_COMFYUI_DIR` | `D:\ComfyUI` | ComfyUI installation directory (for sidecar launch) |
| `COMFYOPS_MODELS_DIR` | `D:\ComfyUI\models` | Directory scanned for installed models. Usually ComfyUI's own `models/` tree; separate several trees with `;` (ComfyUI itself only loads trees declared in its `extra_model_paths.yaml`) |
| `COMFYOPS_WORKFLOWS_DIR` | `workflows/` | Curated workflow JSON directory |
| `COMFYOPS_TEMPLATES_DIR` | (empty) | Folder with the official templates' `index.json`. Empty: found in ComfyUI's own venv (`comfyui_workflow_templates_json/templates`) |
| `COMFYOPS_DATA_DIR` | `data/` | SQLite library + job queue storage |
| `PORT` | `11087` | Backend FastMCP HTTP port |

## Comic / Artifacts (Drive 2026-11-03)

Artifacts persist under `{DATA_DIR}/artifacts/comics/` with file URIs + Markdown
previews (zero base64 in JSON-RPC). Rolling GC keeps newest 200 files / 5 GB.
Execution is WS-first (`/ws` via `websockets>=13.0`) with `/history` poll fallback.

New templates: `flux_dev_panel`, `flux_clean_balloon` (two-pass hybrid).

## Generation

| Variable | Default | Description |
|----------|---------|-------------|
| `COMFYOPS_TIMEOUT` | `300` | Max seconds `comfy_generate` waits for a generation. Past it the job keeps running and is followed with `comfy_jobs` |
| `COMFYOPS_MAX_QUEUE` | `5` | Max queued jobs (serial execution on single GPU) |

## Ingest

| Variable | Default | Description |
|----------|---------|-------------|
| `COMFYOPS_IMMICH_URL` | — | Immich server URL for auto-ingest |
| `COMFYOPS_IMMICH_API_KEY` | — | Immich API key |
| `COMFYOPS_PLEX_URL` | — | Plex server URL for video auto-ingest |
| `COMFYOPS_PLEX_TOKEN` | — | Plex auth token |

## Example `.env`

```env
COMFYOPS_COMFYUI_HOST=127.0.0.1
COMFYOPS_COMFYUI_PORT=11086
COMFYOPS_COMFYUI_DIR=D:\ComfyUI
COMFYOPS_MODELS_DIR=D:\ComfyUI\models
```
