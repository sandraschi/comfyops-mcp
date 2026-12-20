# Onboarding - comfyops-mcp

This is the first-run guide for a machine that has never run ComfyUI. Follow it in order; each step ends with a check you can actually run.

## What this is for

**comfyops-mcp** drives a local [ComfyUI](https://github.com/comfyanonymous/ComfyUI) so agents and the dashboard can generate images/video without touching the node editor.

It does **not** browse or download marketplace models. Use **[civitai-mcp](../../civitai-mcp)** (ports 11124/11125) for CivitAI, or `comfy_models(operation="download")` for Hugging Face.

## Cost and hardware

| Question | Answer |
|---|---|
| Money? | None for software. Electricity + your own weights (licences vary per model). |
| Credit card? | No. No accounts are required. |
| Accounts? | None mandatory. A free Hugging Face token is only needed for gated repos (e.g. FLUX.2-dev VAE). |
| GPU? | NVIDIA, 8 GB+ VRAM recommended. CPU works but is minutes-per-image. |
| Disk? | ~5 GB for ComfyUI + torch, plus models (verified set below is ~11.7 GB). |

If any of this is a blocker, stop here - the dashboard alone is still useful for browsing workflows, but generation will not run.

## Step 1 - ComfyUI

From an MCP client the same steps are tool calls: `comfy_server(operation="status")` says
whether ComfyUI is installed and running and what to do next, `operation="install"` runs the
script below in the background, `operation="start"` boots it, and `operation="logs"` shows
why a boot failed. By hand:

```powershell
cd D:\Dev\repos\comfyops-mcp
.\scripts\install-comfyui.ps1
```

The script clones ComfyUI (default `D:\ComfyUI`), creates a Python 3.12 venv, installs CUDA 12.8 torch and ComfyUI's requirements, then verifies the interpreter.

**Check it worked:**

```powershell
D:\ComfyUI\.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

Expect a `2.11.0+cu128`-style version and `True`. If it prints `False`, stop and fix the NVIDIA driver or the torch wheels - everything after this depends on it.

**Check ComfyUI itself boots:**

```powershell
D:\ComfyUI\.venv\Scripts\python.exe D:\ComfyUI\main.py --port 11086
```

Wait for `To see the GUI go to: http://127.0.0.1:11086`, open it once, then stop it with Ctrl+C. A boot failure here is a ComfyUI problem, not a comfyops problem.

## Step 2 - this server

```powershell
Copy-Item .env.example .env     # if you do not have .env yet
uv sync
.\start.ps1
```

**Check it worked:** open `http://127.0.0.1:11088`. The dashboard loads. The ComfyUI KPI says **Offline** - that is correct at this point, because `start.ps1` only starts the backend and the dashboard. The ComfyUI panel at the top of the dashboard has the button for the next step: **Download and install ComfyUI** when none is found at `COMFYOPS_COMFYUI_DIR`, **Start ComfyUI** when it is installed but stopped, **Restart ComfyUI** when it runs.

Backend health: `http://127.0.0.1:11087/api/health`

## Step 3 - models

Generation needs at least one checkpoint. Three ways:

| Route | Command | Notes |
|---|---|---|
| MCP tool | `comfy_models(operation="download", ...)` | Hugging Face streaming, optional sha256 verify; set `COMFYOPS_HF_TOKEN` for gated repos |
| civitai-mcp | ports 11124/11125 | marketplace search + download |
| Manual | copy `*.safetensors` into `D:\ComfyUI\models\<type>\` | simplest if you already own weights |

**Check it worked:**

```powershell
uv run python -c "import asyncio; from comfyops_mcp.comfyui_manager import list_models; print(len(asyncio.run(list_models())))"
```

A number above zero. If it is zero, `COMFYOPS_MODELS_DIR` is not pointing at a tree you actually filled.

### Verified model set for text-to-image (~11.7 GB)

| File | Location | Source |
|------|----------|--------|
| `flux-2-klein-4b-fp8.safetensors` | `models/diffusion_models/` | `black-forest-labs/FLUX.2-klein-4b-fp8` |
| `qwen_3_4b.safetensors` | `models/text_encoders/` | `Comfy-Org/flux2-klein` (`split_files/text_encoders/`) |
| `flux2-vae.safetensors` | `models/vae/` | `Comfy-Org/flux2-dev` (`split_files/vae/flux2-vae.safetensors`) |

sha256s are in `models_manifest.yaml`. Workflow: `flux2-klein-t2i` (`sd15-t2i` works with `sd_v1-5.safetensors` in `models/checkpoints/`).

## Step 4 - first generation

In the dashboard: **Generate** -> workflow `flux2-klein-t2i` -> prompt -> run.

The first run starts ComfyUI automatically (that is when it launches, not at `start.ps1`) and loads the encoder into VRAM; allow a minute. Subsequent runs are faster.

**Check it worked:** a PNG appears in the Gallery page and in `D:\ComfyUI\output`. The ComfyUI KPI flips to **Running**.

## You are done when

- `http://127.0.0.1:11087/api/health` returns `status: ok`
- the dashboard ComfyUI KPI reads **Running**
- `comfy_models(operation="list_installed")` returns your models
- one generation produced a file

## Ports

| Port | Role |
|------|------|
| 11086 | ComfyUI sidecar |
| 11087 | FastMCP / REST backend |
| 11088 | Vite dashboard (`web_sota/`) |

## Pitfalls

- **ComfyUI offline** - the dashboard's ComfyUI panel says so and offers the install or start button; generation tools fail until ComfyUI is up. Check `COMFYOPS_COMFYUI_DIR` and that port 11086 is free.
- **Empty models dir** - workflows queue and then fail. Fill it; `list_installed` should return more than zero.
- **Second model drive** - ComfyUI only loads trees declared in its own `extra_model_paths.yaml`. `COMFYOPS_MODELS_DIR` controls what the MCP *lists*, not what ComfyUI *loads*. Set both or you get "model not found" on a model you can see.
- **`torch.cuda.is_available()` False** - wrong wheels or missing driver. Re-run the installer with the right `-TorchIndexUrl`.
- **Stale VRAM guard** - ComfyUI keeps encoders resident; comfyops calls `POST /free` after each run so the next job sees honest free VRAM.
- **Slow first run** - the qwen encoder loads into VRAM on first use.
- **FLUX.1-klein is discontinued** - use `flux2-klein-t2i`.

## Related docs

- [../INSTALL.md](../INSTALL.md) - install paths and Claude Desktop config
- [CONFIGURATION.md](CONFIGURATION.md) - every environment variable
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) - common failures
- [TOOLS.md](TOOLS.md) - MCP portmanteau operations
