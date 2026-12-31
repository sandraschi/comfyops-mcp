# Changelog

## 0.6.0 (unreleased) - Colorize and library import

- Fixed: closing the desktop app also stops its backend. Before, backend processes could stay behind
  and keep port 11272 taken
- **Import from ComfyUI's output folder** (new): files ComfyUI made on its own become library
  entries. Prompt, seed and model are read from the graph stored in PNG files; videos, 3D files,
  audio and JPEG come in with file name and date only. No file is moved or changed, and a second
  import adds nothing twice. `comfy_library` operations `scan_outputs` and `import_outputs`,
  REST route `/api/library/import`, and a button on the Gallery and Projects pages
- **Empty library** (new): Gallery and Projects show the state of ComfyUI, the import, and one
  button that makes a first picture with a text-to-image workflow whose model files are present.
  When none has its files, the page names the missing files
- Gallery: an entry without a known seed no longer shows a seed
- **Colorize** (new): `comfy_generate(operation="colorize", image_input=<file path>)` adds colour
  to a black and white photograph. Only colour is taken from the edit model (FLUX.2 klein 4B);
  the lightness of every pixel stays the original's, at the original's size, so nothing is
  redrawn. Writes the result, a copy of the original and the model's own picture. REST route
  `/api/colorize`, and a Colorize page with a slider between before and after. Checked on test
  pictures that were made grey, and on two real scans from the 1940s and 1950s
- **Colorize from Immich** (new): the Colorize page searches Immich and colorizes the photograph
  you pick; `image_input="immich:<asset id>"` does the same for an agent. "Add to Immich" puts the
  result into the album "Colorized" as a new picture, only when the button is pressed; nothing in
  Immich is replaced. ComfyOps holds no Immich key: it goes through the web backend of immich-mcp
  (`COMFYOPS_IMMICH_MCP_URL`, default `http://127.0.0.1:10839`). REST routes `/api/immich/status`,
  `/search`, `/thumbnail/{id}`, `/upload`. Search, fetch, colorize and the upload were run against
  a real Immich. The upload needs immich-mcp newer than 1.7.0 (commit 0be8067), which fixes its
  file uploads
- Colorize reads TIFF scans, 16-bit ones too; the saved copy of such an original is a PNG
- Gallery: 3D models show as a tile and open in the 3D viewer; videos show a frame instead of a
  black tile
- Pillow 10.3 or newer is required

## 0.5.0 (2026-12-24) - Projects page with a 3D viewer

- **Projects page** (new): every project as a card with its first picture; opened, it is a
  storyboard of its pictures, videos and 3D models in the order they were made, with prompt and
  seed. Create, rename and delete projects, add generations from the library, take them out
- **3D viewer** in the browser for GLB files: drag to turn, wheel to zoom, turntable. three.js,
  fetched only when a model is opened
- New REST routes under `/api/projects`
- README: real screenshots of the dashboard, the Projects page and the ComfyUI node editor

## 0.4.0 (2026-12-24) - GPU page, Cast page, a demo in the README

- **GPU page** and **comfy_gpu** (new): see which models Ollama, LM Studio and ComfyUI hold on
  the card, unload the ones you tick, load them again, and keep a picture model loaded between
  pictures. Nothing is unloaded without a confirmation
- **Cast page** and **comfy_cast** (new): design a character from a brief with several variants,
  buy one round of pictures from Nano Banana 3, compare them and pick the master
- **Spending limit**: starts at $0, set only in the dashboard. Each call is booked at its highest
  price first and refused when it would pass the limit
- The Gemini key is entered on the Cast page, checked with a free call and stored in `.env`
- **New settings**: `COMFYOPS_LMSTUDIO_URL` and `COMFYOPS_GEMINI_KEY`, both optional
- **Workflow** `qwen-image-21-omni-fp8` added; 34 curated workflows
- **README**: "One prompt, three media" - one sentence turned into a picture, a video and a 3D
  model on 2026-12-23, with the outputs and the four calls
- **Docs**: the README tool table, `llms.txt` and `llms-full.txt` list all 14 tools; the prompt
  examples cover the two new tools (153 examples)
- Installer and bundle: `comfyops-mcp-0.4.0-setup.exe`, `comfyops-mcp-0.4.0.mcpb`

## 0.3.0 (2026-12-21) - Onboarding, official templates, picture/video/3D, projects

- **comfy_server** (new tool): find, start, stop and restart ComfyUI, read its log, install it
  and update it
- **Dashboard**: ComfyUI panel with the button that fits the state - "Download and install
  ComfyUI", "Start ComfyUI", "Restart ComfyUI" and "Open ComfyUI"; install output is shown live.
  New REST: GET /api/comfyui/status, POST /api/comfyui/start, /stop, /restart, /install
- **Official templates as the workflow depot**: comfy_workflows lists and runs the templates
  that ship with ComfyUI (COMFYOPS_TEMPLATES_DIR), with a real canvas-to-API converter
  (subgraphs, bypassed nodes, widget values) and download_template for missing models
- **comfy_generate without a workflow name**: picture, video (`seconds`) and 3D model
  (`model_3d`, TRELLIS.2 based) pick a template whose models are present. Verified live on
  ComfyUI 0.46.0: image, 2 s video, GLB mesh
- **comfy_jobs** (new tool): async generation - submit, progress, cancel, output paths
- **comfy_projects** (new tool): create, list, get, update, delete projects; file generations
  under a project (`project` on comfy_generate) and get their files back
- **Fixes**: image input upload, model download with several roots in COMFYOPS_MODELS_DIR,
  health tool count, models scan across every root, /health no longer blocks on a dead ComfyUI
- **Install**: one-command ComfyUI installer (scripts\install-comfyui.ps1) and onboarding docs
- **Versions**: pyproject, server, dashboard and manifests now carry the changelog's version
  (they had stayed at 0.1.0 through 0.1.1 and 0.2.0)
- **Windows installer** (new): `comfyops-mcp-0.3.0-setup.exe` installs the dashboard and its
  server as the desktop app ComfyOps (Tauri, current user, no admin rights). Its server uses
  port 11272, so it runs next to a source checkout on 11087. Ctrl + mouse wheel zooms
- **Claude Desktop bundle** (new): `comfyops-mcp-0.3.0.mcpb` with the workflows, the ComfyUI
  installer script and a prompt set (142 examples covering every tool operation)
- **Installed copies** keep settings and the library in `%LOCALAPPDATA%\ai.fleet.comfyops-mcp`
  and look for ComfyUI in the usual places; a source checkout behaves as before
- **Dashboard**: sidebar entries are real links; `target="_blank"` links open in the default
  browser inside the desktop app; the page reconnects within 2 s when the server comes up
- New REST: GET /api/v1/request-log (request counter used by the installer smoke test)
- `python -m comfyops_mcp` honours `MCP_TRANSPORT=stdio` and `--stdio` over a `PORT` variable
- 243 tests; Biome added to the commit hooks for the dashboard

## 0.2.0 (2026-11-03) - Drive cartoon spec

- **comfy_comic**: generate_panel (style presets vintage_pulp/modern_graphic_novel/ligne_claire,
  verbatim_dialogue <=12 words, WS-first) + assemble_strip (horizontal_strip/grid_2x2, PIL)
- **comfy_ws.py**: async `/ws` telemetry (queue_and_stream, stream_to_completion), poll fallback
- **templates.py**: declarative TemplateEngine.load_and_patch (class_type routing)
- **storage.py**: ArtifactManager disk URIs + MD previews + 200-file/5GB GC (zero base64)
- **workflows**: flux_dev_panel + flux_clean_balloon (two-pass hybrid pass-1)
- **deps**: websockets>=13.0; 29 curated workflows; docs TOOLS/CONFIGURATION/README updated
- Source: Google Drive 2026-11-03 Cartoon Generation Workflows doc

## 0.1.1 (2026-08-15)

- **comfy_models download**: HF Hub streaming download with optional sha256 verification,
  subdir allowlist, dest_name rename, Bearer auth (COMFYOPS_HF_TOKEN) for gated repos
- **config**: load repo-root .env (MODELS_DIR now resolves to D:\ComfyUI\models - the
  models page showed "no models found" because the default dir did not exist)
- **ComfyUI**: updated 0.27 -> 0.33 (git pull + torch 2.11 cu128); sidecar now runs
  with ComfyUI's own venv python and start.ps1 actually launches it
- **Gallery**: sorting (6 modes), filters (workflow/model/search/date), batch ops
  (select, export CSV/JSON, delete), crossconnects (related panel), pagination -
  new REST: GET /api/gallery, POST /api/gallery/delete, GET /api/gallery/export,
  GET /api/gallery/{id}/related
- **Acceptance verified**: FLUX.2 klein text-to-image (seed-reproducible PNG,
  official wiring: CLIPLoader qwen_3_4b type=flux2 + CLIPTextEncode, fp8 compute)
- **Manager hardening**: history-poll retry (slow ComfyUI no longer kills tools),
  free_vram() after each generation (stale VRAM guard fixed), workflow validation
  before VRAM check
- **Pruned**: 16.8GB mistral text encoder + unverified flux2-t2i (9B dev) workflow
- 27 curated workflows, 86 pytest cases

## 0.1.0 (2026-07-12)

- Initial release
- comfy_generate: image, video, upscale, inpaint, edit
- comfy_workflows: list, get, validate, register
- comfy_models: list_installed, check_vram, health
- comfy_library: recent, search, record
- comfy_agentic_assist: SEP-1577 sampling
- Prefab UI cards (show_comfyops_status_card, show_generation_card)
- Vite + React + Tailwind webapp (Dashboard, Generate, Gallery, Workflows, Models)
- 6 curated workflow JSONs
- 12 pytest cases
