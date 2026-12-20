# Tool Reference

## comfy_generate

Generate images, video, upscales, and inpaints via curated ComfyUI workflows.

**Operations:** image, video, upscale, inpaint, edit

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Generation type |
| `workflow_id` | str | Yes | Workflow id from `comfy_workflows` `list`, or an official template id from `templates` |
| `prompt` | str | Yes | Text prompt |
| `seed` | int | No | Random seed (same seed = same output) |
| `size` | str | No | Image size as WxH (e.g. 1024x1024) |
| `negative_prompt` | str | No | Things to avoid |
| `image_input` | str | No | Input image for i2v/inpaint/edit/upscale: local file path or base64. It is uploaded to ComfyUI's input folder |
| `wait` | bool | No | Default true. False returns the job id right after queueing; follow it with `comfy_jobs`. Use for video and 3D |

A wait that runs past `COMFYOPS_TIMEOUT` returns `error_type` `timeout` with `job_id`. The job
is not stopped: follow or cancel it with `comfy_jobs`. Each output carries its full `path`.

**Returns:** `{success, prompt_id, outputs, seed, message}`. For an official template also `applied`:
which of prompt, negative_prompt, seed, size and image the template had a place for.

A template is refused before queueing with `error_type` `missing_models` (lists the files) or
`comfyui_version` (template needs a newer ComfyUI).

## comfy_workflows

Manage the local workflow depot, the official ComfyUI templates, and discover community sources.

**Operations:** list, get, validate, register, search, discover, templates, template_get

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `workflow_id` | str | For get/validate/register/template_get | Workflow id, or template id for template_get |
| `kind` | Literal | No | templates: image, video, audio, 3d or llm |
| `include_api` | bool | No | templates: also list templates that call paid partner APIs (default off) |
| `limit` | int | No | templates: maximum results (default 30) |
| `workflow_json` | str | For register | Full workflow JSON |
| `name` | str | No | Display name for register |
| `description` | str | No | Description for register |
| `query` | str | For search | Free-text search across names and descriptions |
| `tags` | str | For search/register | Comma-separated tags (e.g. "t2i,portrait,fast") |
| `source_url` | str | For register | Original source URL (CivitAI, OpenArt, etc.) |

**`templates`** searches the official templates that ship with ComfyUI (the
`comfyui-workflow-templates` package in ComfyUI's own venv; no network, works while ComfyUI is
stopped), most used first. `query` must match in every word.

**`template_get`** returns one template with the model files its active part needs (name,
folder, download URL, sha256 when the template gives one) and whether each is installed.

**`list`** marks each local workflow `runnable` and lists `missing_models`: model files the
workflow names that are in no models folder.

**`register`** stores a canvas (UI) export unchanged; it is converted to API format when it
runs, because naming widget values needs the node list of a running ComfyUI.

**`discover`** returns a list of community sources:
- ComfyUI Examples (official)
- CivitAI (model + workflow marketplace)
- OpenArt (community workflows)
- ComfyUI Registry (official registry)
- r/comfyui (Reddit)
- ComfyUI Discord

## comfy_models

Manage local models, download from Hugging Face (hash-verified), and check GPU status.

**Operations:** list_installed, download, download_template, check_vram, health

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `model_vram_gb` | float | For check_vram | Estimated VRAM requirement |
| `template` | str | For download_template | Official template id |

**`download_template`** downloads every model file the template needs and does not have yet,
into the matching ComfyUI folders. Hugging Face URLs only. It can be many GB and returns when
all files are done. With several roots in `COMFYOPS_MODELS_DIR`, files go to the existing root
with the most free space.

## comfy_jobs

Follow, wait for, cancel and list generation jobs on ComfyUI's queue. A job id is the
`prompt_id` that `comfy_generate` returns.

**Operations:** status, wait, cancel, list

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `job_id` | str | For status/wait/cancel | Job id |
| `timeout` | int | No | wait: seconds to wait before returning the current status (default 120) |
| `status` | Literal | No | list: pending, in_progress, completed, failed or cancelled |
| `limit` | int | No | list: maximum jobs, newest first (default 20) |

**Returns:** `{success, job_id, status, progress, outputs, error, message}`

- `status` is pending, in_progress, completed, failed or cancelled.
- `progress` (while running): `step`/`steps` of the current sampler, `node`, `nodes_started`,
  `nodes_total`. Only for jobs this server process queued: ComfyUI pushes progress to the
  client that queued the job, and the table is lost when the server restarts. Status and
  outputs come from ComfyUI itself and survive a restart.
- `outputs` (when ended): each file with `filename` and its full `path` on disk.
- `wait` returns `timed_out: true` when the job has not ended in time; the job keeps running.
- `cancel` interrupts a running job or removes a waiting one. A job removed while waiting is
  gone from ComfyUI: a later `status` answers `not_found`. Cancelling an ended job is not an
  error (`cancelled: false`).

Typical long job:

    comfy_generate(operation="video", workflow_id=..., prompt=..., wait=False)  -> job_id
    comfy_jobs(operation="status", job_id=...)   # repeat; or operation="wait"

## comfy_comic

Panel-by-panel cartoon generation + strip assembly (Drive 2026-11-03 two-pass hybrid).

**Operations:** generate_panel, assemble_strip

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | generate_panel or assemble_strip |
| `prompt` | str | For generate_panel | Scene prompt, dialogue excluded (art pass) |
| `verbatim_dialogue` | str | No | Short exact text <=12 words for T5 orthography |
| `style_preset` | Literal | No | vintage_pulp, modern_graphic_novel, ligne_claire |
| `template` | str | No | flux_dev_panel (default) or flux_clean_balloon |
| `width` / `height` | int | No | Panel dims, default 1024x1024 |
| `seed` | int | No | Reproducibility seed |
| `panel_paths` | list[str] | For assemble_strip | Local PNGs left-to-right (4 for grid_2x2) |
| `layout` | Literal | No | horizontal_strip or grid_2x2 |
| `gutter_width` | int | No | Gutter px, default 24 |

**Returns generate_panel:** `{success, panel_path, markdown_preview, seed_used}`
**Returns assemble_strip:** `{success, strip_path, dimensions}`

Execution is WS-first (`/ws` streaming via `comfy_ws.py`) with `/history` poll fallback.
Artifacts persist to disk (`data/artifacts/comics/`) — zero base64 in JSON-RPC.

**Templates:** `flux_dev_panel` (scene + short text), `flux_clean_balloon`
(empty balloon space, dialogue composited deterministically in pass 2).

## comfy_library

Browse and record generations.

**Operations:** recent, search, record

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `limit` | int | No | Max results (default 20) |
| `query` | str | For search | Search text across prompts |
| `prompt_id` | str | For record | Prompt ID to record |

## comfy_agentic_assist

Multi-step agentic generation planning via MCP sampling (SEP-1577).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `goal` | str | Yes | Natural language description of what to generate |

Requires a host with MCP sampling. Falls back to structured manual sequence when unavailable.

## Prefab Cards

| Card | Description |
|------|-------------|
| `show_comfyops_status_card` | Live ComfyUI health, VRAM, workflow count, model count |
| `show_generation_card` | Single generation result with prompt, seed, outputs |

