# Installation

Two halves: **this MCP server** (Python, ~1 min) and **ComfyUI** (the engine it drives, ~10 min + models). The server runs fine without ComfyUI; generation does not start until ComfyUI is up.

## Windows installer (no tools needed)

Download `comfyops-mcp-<version>-setup.exe` from the
[Releases page](https://github.com/sandraschi/comfyops-mcp/releases/latest) and run it.
It installs **ComfyOps** for the current user (no administrator rights) with the dashboard
and its server inside. The installer is unsigned: on the SmartScreen warning click
**More info**, then **Run anyway**.

- Install and start ComfyUI from the **ComfyUI** panel on the Dashboard. Installing it
  needs `git` and `uv` (`winget install Git.Git`, `winget install astral-sh.uv`).
- Settings: optional `%LOCALAPPDATA%\ai.fleet.comfyops-mcp\.env` (same variables as below;
  `.env.example` is in the install folder). The library is in the `data` folder next to it.
- The server inside the app listens on `127.0.0.1:11272`.
- For Claude Desktop without the dashboard, install `comfyops-mcp-<version>.mcpb` from the
  same release.

The rest of this page is for running from a clone of the repository.

## Prerequisites

| Requirement | Why | Install |
|---|---|---|
| Windows 10/11 | ComfyUI sidecar is launched as a local process | - |
| **git** | clone ComfyUI + this repo | `winget install Git.Git` |
| **uv** | Python toolchain for both | `winget install Astral.uv` |
| NVIDIA GPU, 8 GB+ VRAM | generation (CPU works, very slowly) | NVIDIA driver |
| ~5 GB disk | ComfyUI + torch | - |
| ~12 GB+ disk | verified model set (see ONBOARDING) | - |

There is no `winget` package for ComfyUI and this repo ships no Docker image - ComfyUI is cloned from source, which is what upstream supports.

## Quick install (recommended)

```powershell
git clone https://github.com/sandraschi/comfyops-mcp
cd comfyops-mcp

# 1. this server
uv sync

# 2. ComfyUI: clone + venv + CUDA torch + requirements + verify
.\scripts\install-comfyui.ps1              # add -InstallPrereqs if git/uv are missing
# or: .\scripts\install-comfyui.ps1 -ComfyDir 'E:\AI\ComfyUI' -CpuOnly

# 3. start backend (:11087) + dashboard (:11088)
.\start.ps1
```

Models are **not** downloaded by the installer (multi-GB, licence-dependent). Either use the MCP tool `comfy_models(operation="download")`, or [civitai-mcp](../../civitai-mcp) (ports 11124/11125), or copy files into `D:\ComfyUI\models\<type>\` yourself. See [docs/ONBOARDING.md](docs/ONBOARDING.md) for the verified set.

## Manual install (if you prefer to see every step)

```powershell
# ComfyUI
git clone https://github.com/comfyanonymous/ComfyUI.git D:\ComfyUI
uv venv D:\ComfyUI\.venv --python 3.12
uv pip install --python D:\ComfyUI\.venv\Scripts\python.exe `
    --index-url https://download.pytorch.org/whl/cu128 torch torchvision torchaudio
uv pip install --python D:\ComfyUI\.venv\Scripts\python.exe -r D:\ComfyUI\requirements.txt
D:\ComfyUI\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

`torch 2.11+cu128` is what was verified on 2026-11-04. If `torch.cuda.is_available()` is `False`, the wheels or the driver are wrong - fix that before going further.

Then, in this repo:

```powershell
Copy-Item .env.example .env
uv sync
.\start.ps1
```

Set in `.env`:

```env
COMFYOPS_COMFYUI_DIR=D:\ComfyUI
COMFYOPS_MODELS_DIR=D:\ComfyUI\models
```

`COMFYOPS_MODELS_DIR` is what `comfy_models(list_installed)` scans. It normally *is* ComfyUI's own `models/` tree. If you keep weights on a second drive, add that tree in ComfyUI's `extra_model_paths.yaml` (copy `extra_model_paths.yaml.example`); several scanned trees can be listed here separated by `;`.

## Start and verify

```powershell
.\start.ps1
```

| Check | Expected |
|---|---|
| `http://127.0.0.1:11087/api/health` | `{"status":"ok", ..., "providers":{"comfyui":{...}}}` |
| `http://127.0.0.1:11088` | dashboard |
| Dashboard ComfyUI KPI | `Offline` until ComfyUI is running |

**ComfyUI is not started by `start.ps1`.** It is launched on demand by the first generation (or the dashboard's **Start ComfyUI** button, `POST /api/comfyui/start`, `POST /api/comfyui/ensure`, or `comfy_models(operation="health")` after a start). That is deliberate: a 6 GB model is not loaded just because you opened a dashboard.

To run ComfyUI yourself:

```powershell
D:\ComfyUI\.venv\Scripts\python.exe D:\ComfyUI\main.py --port 11086
```

## Claude Desktop configuration

```json
{
  "mcpServers": {
    "comfyops": {
      "command": "uv",
      "args": ["--directory", "D:/Dev/repos/comfyops-mcp", "run", "python", "-m", "comfyops_mcp.server"]
    }
  }
}
```

Adjust `--directory` to your clone.

## Dashboard only (no ComfyUI)

```powershell
cd web_sota
npm install
npm run dev -- --port 11088
```

Workflows, models and the library are browsable; generation is blocked while ComfyUI is offline and the dashboard says so.

## Fleet launcher

```powershell
D:\Dev\repos\mcp-central-docs\starts\comfyops-mcp-start.bat
```

## Troubleshooting

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). The two most common failures are an empty models directory (workflows queue, then fail) and `COMFYOPS_MODELS_DIR` pointing somewhere ComfyUI does not load from.
