# comfyops-mcp — Local Generative AI Engine

Wraps ComfyUI so you can generate images, video, and upscales from a prompt — without ever touching the node editor. Pick a curated workflow, type what you want, get a PNG or MP4.

**FastMCP 3.4+** | 14 tools | 34 curated workflows | ComfyUI :11086 | Backend :11087 | Dashboard :11088

<p align="center">
  <img src="https://img.shields.io/badge/FastMCP-3.4+-7c5cfc?style=flat-square" alt="FastMCP">
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/License-MIT-yellow?style=flat-square" alt="MIT">
  <img src="https://img.shields.io/badge/status-MVP-orange?style=flat-square" alt="Status">
</p>

## Comfy for the Perplexed

**What's ComfyUI?** It's the engine room of local AI image generation. You connect boxes labelled "KSampler", "CLIP Text Encode", and "VAE Decode" with wires, like a Moog synthesizer made by someone who hates knobs. It's incredibly powerful and completely impenetrable.

**What's this?** comfyops-mcp is a butler for ComfyUI. You tell it what you want — "a cat surfing on a pizza slice" — and it picks the right boxes, wires them up, and hands you the result. No node editor, no patch cables, no "what's a CFG scale?"

**What can it do?**
- Turn text into images — **verified**: FLUX.2 klein 4B (seed-reproducible) and SD 1.5; curated: SDXL, FLUX.1 family, Z-Image, PixArt, Lumina2
- Turn text or photos into short videos — curated (Wan 2.1/2.2, Hunyuan, LTX, Mochi, Cosmos) — not yet end-to-end verified
- Upscale / restore old images — curated (ESRGAN, SUPIR) — not yet end-to-end verified
- Inpaint and edit (SD1.5 inpaint/img2img; FLUX fill curated)
- Colorize black and white photographs without redrawing them: the photograph's own lightness is kept and only colour is added (Colorize page), from a file or straight from Immich - checked on test pictures that were made grey and on two real scans
- Browse and catalog workflows from the community
- Remember every generation with its seed so you can reproduce it later
- Import what ComfyUI already made: files in its output folder become library entries, with prompt, seed and model read from PNG files
- Start from an empty library: Gallery and Projects show the state of ComfyUI, the import, and one button for a first picture
- Keep one piece of work together as a project: its pictures, videos and 3D models as a storyboard, with a 3D viewer in the browser (Projects page)
- Show what is on the graphics card, and hand it over when you say so (GPU page)
- Design characters for animation with Nano Banana 3, inside a spending limit you set (Cast page)

**Who is it for?**
- **You, who just wants pictures** — prompt in, PNG out
- **You, who has an RTX 4090 gathering dust** — put it to work
- **You, who already uses ComfyUI** — now your AI assistant can drive it
- **You, who saw a cool AI image online and wants to make one**

> **If you already know ComfyUI:** comfyops registers curated workflows from `workflows/` as MCP tools. You can add your own with `comfy_workflows/register`. The workflows dir is yours — export from the node editor, drop in, done.

## Preview

### One prompt, three media

One sentence became a picture, the picture became a video, and the same picture became a 3D
model. No workflow was chosen at any step: the server picked an official ComfyUI template for
each. Run on 2026-12-23, ComfyUI 0.46.0, RTX 4090 24 GB, about 9.5 minutes in total.

**1. Text to image (63 s)** - `image_minimax_h3_t2i`, 1024x1024.

<img src="docs/screenshots/fox-image.jpg" alt="Generated fox" width="420">

**2. Image to video (237 s)** - `video_minimax_h3_i2v`, 4.5 s, 640x640, 24 fps, with audio.
One frame per second below; [the video itself](docs/screenshots/fox-video.mp4).

![One frame per second of the fox video](docs/screenshots/fox-video-frames.jpg)

**3. Image to 3D (263 s)** - `3d_pixal3d_trellis2_image_to_model`: GLB, 699,358 triangles,
colour, roughness, normal and occlusion maps. The model made up the back and top, which the
picture never showed. Rendered in Blender.

![The 3D model from three sides](docs/screenshots/fox-3d-views.jpg)

```
comfy_projects(operation="create", name="fox demo")

comfy_generate(operation="image", project="fox demo",
               size="1024x1024",
               prompt="a red fox standing in fresh snow, "
                      "full body, side view, ...")

comfy_generate(operation="video", project="fox demo",
               image_input=<that image>, seconds=4, wait=False,
               prompt="the fox turns its head, sniffs the air "
                      "and takes two steps through the snow")

comfy_generate(operation="model_3d", project="fox demo",
               image_input=<that image>, wait=False)
```

The three templates need their model files installed first;
`comfy_models(operation="download_template", template=...)` fetches them.

### Colour for a grey picture

Left: the input. Middle: what `colorize` returns. Right: what the edit model (FLUX.2 klein 4B)
makes on its own from the same input.

![Grey input, colorized result, and the model's own picture](docs/screenshots/colorize-before-after.jpg)

The model's own picture looks good but is a redraw: in the second row it turned a rainy night
into a dry day. `colorize` takes only the colour from it. The lightness of every pixel stays the
input's, at the input's size, so the rain, the night and every shape are still there.

```
comfy_generate(operation="colorize",
               image_input="C:/scans/grandma_1952.jpg",
               prompt="her dress was dark green")
```

Both inputs here are pictures from this repo that were made grey and grainy for the test, so the
real colours were known. It was also run on two real scans from the 1940s and 1950s, which are
private and not shown here. The colours are a plausible guess, never a record of what was there.

**From Immich.** With [immich-mcp](https://github.com/sandraschi/immich-mcp) running, the
Colorize page has a search field for your Immich library: pick a photograph, colorize it, and
"Add to Immich" puts the result into the album "Colorized" as a new picture. Nothing in Immich is
replaced, and nothing is uploaded until you press the button. An agent passes
`image_input="immich:<asset id>"`. ComfyOps holds no Immich key; it goes through the web backend
of immich-mcp (`COMFYOPS_IMMICH_MCP_URL`, default `http://127.0.0.1:10839`). Searching, fetching,
colorizing and the upload were run against a real Immich. The upload needs immich-mcp newer than
1.7.0 (commit 0be8067), which fixes its file uploads.

### Dashboard

| ComfyUI Node Editor (what we wrap) | comfyops Dashboard (what you see) |
|------------------------------------|-----------------------------------|
| ![ComfyUI](docs/screenshots/comfyui-node-editor.jpg) | ![Dashboard](docs/screenshots/dashboard.jpg) |

The fox project above on the Projects page: the picture, the video and the 3D model, which
turns in the browser.

![Projects page showing the fox project as a storyboard](docs/screenshots/projects-storyboard.jpg)

> Screenshots taken from the running dashboard and ComfyUI 0.46.0 on 2026-12-24.

## What You Can Do

```
"Generate a 1024x1024 image of a cat surfing on a pizza slice"
"Upscale my archive of 2024 SD generations to 4K"
"Turn this photo into a cinematic video" (Wan 2.2 i2v)
"Make 10 variations of this character concept"
```

## Install

**Windows app (recommended).** Download `comfyops-mcp-0.5.0-setup.exe` from the
[Releases page](https://github.com/sandraschi/comfyops-mcp/releases/latest) and run it.
It installs for the current user, needs no administrator rights, and puts **ComfyOps**
in the Start menu. Nothing else has to be installed first: the dashboard and its
server are inside the app.

The installer is not code-signed, so Windows SmartScreen shows "Windows protected your
PC" on first run. Click **More info**, then **Run anyway**.

Open ComfyOps and use the **ComfyUI** panel on the Dashboard: **Install ComfyUI**
downloads and sets up the engine (needs `git` and `uv` on the PC; about 5 GB), **Start ComfyUI** runs it.
An existing ComfyUI in `D:\ComfyUI`, `C:\ComfyUI` or your user folder is found on its own.
Models are not downloaded by the installer - see the onboarding guide.

**Claude Desktop only.** Download `comfyops-mcp-0.5.0.mcpb` from the same Releases page
and drag it onto Claude Desktop (Settings, Extensions). This adds the tools without
the dashboard. It needs `uv`; `install.ps1` from the release installs `uv` and the
bundle in one step.

**From source.** Cloning the repository and running the server and dashboard from it
is described in [INSTALL.md](INSTALL.md) and [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

ComfyUI is launched by the first generation or the Start button, not at app start.

See [docs/ONBOARDING.md](docs/ONBOARDING.md) for the full first-run (hardware, model set, sanity checks), and [INSTALL.md](INSTALL.md) for running from source, manual steps and Claude Desktop config.

**Models from Civitai:** use [civitai-mcp](../civitai-mcp) to search/download into the ComfyUI models tree; this repo generates.

## Features

- **Prompt-to-image — verified**: FLUX.2 klein 4B fp8 (official ComfyUI wiring, ~1-2 min per 1024x1024 on a 4090, seed-reproducible) and SD 1.5
- **Prompt-to-video / upscale / inpaint**: curated workflows (Wan 2.1/2.2, Hunyuan, LTX, Mochi, ESRGAN, SUPIR) — pending end-to-end verification
- **Model downloads**: `comfy_models/download` streams from Hugging Face with optional sha256 verification and Bearer auth for gated repos
- **VRAM guard**: Checks free GPU memory before queueing — no OOM crashes; models are unloaded after each run so the reading stays honest
- **Seed control**: Same seed + same workflow = identical output, every time (verified)
- **Generation library & gallery**: SQLite history with sorting, filters, batch delete/export (CSV/JSON), and crossconnects (same workflow/model)
- **Agentic workflow**: Multi-step generation planning via MCP sampling (SEP-1577)
- **Prefab cards**: Rich in-chat status and generation cards

## How It Runs

| Mode | ComfyUI required? | When |
|------|--------------------|------|
| MCP tools (stdio/HTTP) | Yes | Generation via Claude Desktop, Cursor, opencode |
| Dashboard (Vite) | No | Install, start and restart ComfyUI with one button; browse workflows, models, library - generation needs ComfyUI |
| ComfyUI sidecar | Optional | `start.ps1` can launch ComfyUI automatically if `COMFYOPS_COMFYUI_DIR` is set |

## Workflow Depot

comfyops ships with 34 curated workflows (t2i, i2v, t2v, inpaint, edit, upscale, restore).
Use `comfy_workflows/register` to add your own exports from the ComfyUI node editor.
`comfy_workflows/list` marks each one `runnable` or lists the model files it is missing.

**Official templates.** The templates that ship with ComfyUI itself are usable directly:
`comfy_workflows(operation="templates", kind="video")` searches them (image, video, 3D, audio),
`template_get` shows the model files one needs and which are installed,
`comfy_models(operation="download_template", template=...)` fetches the missing ones, and
`comfy_generate(workflow_id=<template id>, ...)` runs it. Verified end to end:
`image_flux2_klein_image_edit_4b_distilled`.

**Pictures, video, 3D without choosing a workflow.** Leave `workflow_id` out and the server
picks an official template that fits and whose models are installed:

```
comfy_generate(operation="image", prompt="a red fox in fresh snow")
comfy_generate(operation="video", image_input="fox.png", prompt="the fox turns its head", seconds=2, wait=False)
comfy_generate(operation="model_3d", image_input="fox.png", wait=False)   # TRELLIS.2 -> GLB
```

All three were run this way on 2026-12-20; `docs/TOOLS.md` lists the templates and run times.

## Tools

| Tool | Ops |
|------|-----|
| `comfy_generate` | image, video, model_3d, upscale, inpaint, edit, colorize; picks a template when none is named |
| `comfy_comic` | generate_panel, assemble_strip (two-pass hybrid, WS-first) |
| `comfy_workflows` | list, get, validate, register, search, discover, templates, template_get |
| `comfy_models` | list_installed, download, download_template, check_vram, health |
| `comfy_nodes` | status, mappings, resolve, install, install_git, ensure (custom nodes a workflow needs) |
| `comfy_jobs` | status (with live progress), wait, cancel, list |
| `comfy_server` | status (find ComfyUI, version, update check), start, stop, restart, logs, install, update |
| `comfy_projects` | create, list, get, update, delete; add and remove generations. Output files of each generation with paths |
| `comfy_library` | recent, search, record |
| `comfy_gpu` | status, release, restore: what is on the graphics card; unloads a model only after you say yes |
| `comfy_cast` | list, get, brief, candidates, pick, budget: characters for animation, inside a spending limit you set |
| `comfy_agentic_assist` | Multi-step via MCP sampling |
| `show_comfyops_status_card`, `show_generation_card` | Status and result cards for clients that draw them |

## Community

- [ComfyUI GitHub](https://github.com/comfyanonymous/ComfyUI) — the project we wrap
- [ComfyUI Discord](https://discord.gg/comfyui) — 100k+ members, workflow sharing, troubleshooting
- [ComfyUI Workflows on Reddit](https://www.reddit.com/r/comfyui/) — daily shared workflows
- [CivitAI](https://civitai.com) — models, LoRAs, and workflow downloads
- [ComfyUI Registry](https://registry.comfy.org) — official workflow and node registry
- [OpenArt](https://openart.ai) — community workflows with parameter previews
- [ComfyUI Examples](https://comfyanonymous.github.io/ComfyUI_examples/) — official example gallery

## Links

- [Onboarding](docs/ONBOARDING.md) — ComfyUI, ports, civitai handoff
- [Installation Guide](INSTALL.md)
- [Configuration](docs/CONFIGURATION.md) — env vars reference
- [Tool Reference](docs/TOOLS.md) — full parameter docs
- [Development](docs/DEVELOPMENT.md) — setup, testing, contributing
- [Troubleshooting](docs/TROUBLESHOOTING.md) — common issues
- [CHANGELOG](CHANGELOG.md)
- Fleet start: `mcp-central-docs/starts/comfyops-mcp-start.bat`
