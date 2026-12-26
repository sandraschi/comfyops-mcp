# Tool Reference

Fourteen tools: twelve that take an `operation` (or, for `comfy_agentic_assist`, a goal) and two
status cards.

| Tool | Purpose |
|------|---------|
| `comfy_generate` | Make an image, video, 3D model, upscale, inpaint, edit or colorized photograph |
| `comfy_workflows` | Local workflow depot and the official ComfyUI templates |
| `comfy_models` | Installed models, downloads, VRAM, health |
| `comfy_nodes` | Find and install missing custom nodes |
| `comfy_jobs` | Follow, wait for, cancel and list jobs |
| `comfy_server` | Find, start, stop, install and update ComfyUI |
| `comfy_comic` | Comic panels and strips |
| `comfy_library` | Generation history |
| `comfy_projects` | Group generations into projects |
| `comfy_gpu` | See what is on the graphics card, unload a language model on request, load it again |
| `comfy_cast` | Design characters for animation with Nano Banana 3, inside a spending limit |
| `comfy_agentic_assist` | Plan a multi-step generation |
| `show_comfyops_status_card`, `show_generation_card` | Cards for hosts that render them |

## comfy_generate

Generate images, video, upscales, and inpaints via curated ComfyUI workflows.

**Operations:** image, video, model_3d, upscale, inpaint, edit, colorize

`colorize` adds colour to a black and white photograph. `image_input` is the file path, or
`immich:<asset id>` for a photograph in Immich (fetched through immich-mcp, which must be running;
to put the result into Immich, use immich-mcp's upload with the path in `colorized`). `prompt` is an
optional note on colours you know ("her dress was dark green"). The edit model (FLUX.2 klein 4B)
proposes a colour version, but on its own that picture redraws details. So only its colour is
used: the lightness of every pixel stays the original's, at the original's size. The reply has
`colorized`, `original` (a copy) and `model_picture` (the model's own picture, for comparison),
all under `output/colorized/` or `output/`. The source file is never changed. The colours are a
plausible guess, not a record. `workflow_id`, `size`, `negative_prompt` and `wait` are not used.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | What to make. `model_3d` turns one image into a 3D model file (GLB) |
| `workflow_id` | str | No | Workflow id from `comfy_workflows` `list`, or an official template id from `templates`. Omit to let the server pick (see below) |
| `prompt` | str | No | Text prompt. Not used by `model_3d` |
| `seconds` | float | No | video: length in seconds |
| `seed` | int | No | Random seed (same seed = same output) |
| `size` | str | No | Image size as WxH (e.g. 1024x1024) |
| `negative_prompt` | str | No | Things to avoid |
| `image_input` | str | No | Input image for i2v/inpaint/edit/upscale: local file path or base64. It is uploaded to ComfyUI's input folder |
| `auto_install_nodes` | bool | No | Install custom nodes the workflow needs through ComfyUI-Manager. Omit to follow `COMFYOPS_AUTO_INSTALL_NODES` (on by default) |
| `wait` | bool | No | Default true. False returns the job id right after queueing; follow it with `comfy_jobs`. Use for video and 3D |
| `project` | str | No | File the result under this project (name or id). An unknown project is refused before anything is queued |

A wait that runs past `COMFYOPS_TIMEOUT` returns `error_type` `timeout` with `job_id`. The job
is not stopped: follow or cancel it with `comfy_jobs`. Each output carries its full `path`.

**Returns:** `{success, prompt_id, outputs, seed, message}`. For an official template also `applied`:
which of prompt, negative_prompt, seed, size and image the template had a place for.

A template is refused before queueing with `error_type` `missing_models` (lists the files) or
`comfyui_version` (template needs a newer ComfyUI).

### Without `workflow_id`

The server picks an official template for the task. The operation and whether an image is
given decide the task:

| Operation | No image | With `image_input` |
|-----------|----------|--------------------|
| `image` | Text to Image | Image Edit |
| `edit` | - | Image Edit |
| `video` | Text to Video | Image to Video |
| `model_3d` | - | Image to 3D |
| `upscale` | - | Image Upscale |
| `inpaint` | - | Inpainting |

Only templates whose inputs the call can fill are considered (no input file, or exactly one
image), whose model files are all installed, and that the running ComfyUI is new enough for.
Among those, a verified template wins, then the most used one. The response names it as
`workflow_id` and says `verified`: whether that template has been run through this server and
its output checked. If none is ready, `error_type` is `no_ready_template`, with `candidates`
(closest templates, files missing, total size) and the `download_template` calls to make.

Verified on ComfyUI 0.46.0, RTX 4090 24 GB (2026-12-20):

| Task | Template | Run time |
|------|----------|----------|
| Text to Image | `image_minimax_h3_t2i` | 46 s |
| Image Edit | `image_flux2_klein_image_edit_4b_distilled` | 17 s |
| Image to Video | `video_minimax_h3_i2v` (2 s asked, 2.3 s made, 640x640, 24 fps, with audio) | 134 s |
| Image to 3D | `3d_pixal3d_trellis2_image_to_model` (GLB, 700k triangles, PBR textures, 63 MB) | 271 s |

`seconds` sets a video's length where the template has a place for it: a knob titled
"duration" (in seconds), or a frame count computed from the template's frame rate. 38 of the 57
local video templates have one; `applied.seconds` says whether it landed. Templates round to
their own frame grid.

`outputs` lists saved files first. Previews that nodes left in ComfyUI's temp folder follow
with `type: temp`; a 3D run has about ten of them.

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
| `hf_repo` | str | For download | Hugging Face repo id, e.g. `black-forest-labs/FLUX.1-schnell` |
| `filename` | str | For download | File name within the repo |
| `target` | str | For download | ComfyUI models subfolder: checkpoints, diffusion_models, loras, text_encoders, vae, upscale_models, clip, clip_vision, controlnet or embeddings |
| `dest_name` | str | No | download: file name to save as (default: `filename`) |
| `sha256` | str | No | download: expected hash. Without it the file is reported as unverified |
| `template` | str | For download_template | Official template id |

**`download`** fetches one file from Hugging Face into the `target` subfolder. Any other
`target` is refused with the list of allowed ones. `COMFYOPS_HF_TOKEN` (or `HF_TOKEN`) is sent
for gated repos.

**`download_template`** downloads every model file the template needs and does not have yet,
into the matching ComfyUI folders. Hugging Face URLs only. It can be many GB and returns when
all files are done. With several roots in `COMFYOPS_MODELS_DIR`, files go to the existing root
with the most free space.

## comfy_nodes

Find and install the custom nodes a workflow needs, through ComfyUI-Manager.

**Operations:** status, mappings, resolve, install, install_git, ensure

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `workflow_id` | str | For ensure/resolve (or `workflow_json`) | Id of a local workflow |
| `workflow_json` | str | For ensure/resolve (or `workflow_id`) | Raw workflow JSON |
| `missing_types` | str | No | resolve: comma-separated node class names, e.g. `ImpactInt,VHS_LoadVideo` |
| `packages` | str | For install | Comma-separated ComfyUI-Manager package names |
| `git_url` | str | For install_git | Git repository URL of a custom node |
| `auto_install` | bool | No | ensure: override `COMFYOPS_AUTO_INSTALL_NODES` |

- **`status`** reports whether ComfyUI-Manager is present and whether auto-install and
  bootstrap are switched on.
- **`mappings`** loads Manager's catalog (ComfyUI must be running) and returns how many node
  class to package mappings it has, with a sample of 40.
- **`resolve`** names the packages that provide the given node classes, or the ones a workflow
  uses. It installs nothing.
- **`install`** installs the named packages, then restarts ComfyUI.
- **`install_git`** installs a custom node from a git URL, then restarts ComfyUI.
- **`ensure`** checks a workflow against the running ComfyUI, installs what is missing (unless
  auto-install is off), restarts ComfyUI and checks again.

`install`, `install_git` and `ensure` restart ComfyUI: jobs on its queue are lost. If
ComfyUI-Manager is missing it is cloned first, unless `COMFYOPS_MANAGER_BOOTSTRAP=0`. An
install gives up after `COMFYOPS_MANAGER_INSTALL_TIMEOUT` seconds (default 600).

**Returns:** `{success, packages, mapped, message}`; `install` and `install_git` also `restart`.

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

## comfy_server

Find, start, stop, install and update the ComfyUI this server drives, and read its log.

**Operations:** status, start, stop, restart, logs, install, update

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `check_update` | bool | No | status: also ask GitHub for the newest ComfyUI release |
| `force` | bool | No | stop/restart: stop even with jobs queued, or when the port owner does not answer |
| `lines` | int | No | logs: how many of the last lines (default 60, max 500) |
| `contains` | str | No | logs: only lines containing this text, e.g. `error` |
| `cpu_only` | bool | No | install: CPU torch instead of CUDA |

- **`status`** is the place to start. It reports whether ComfyUI is installed at
  `COMFYOPS_COMFYUI_DIR` (version, Python, git branch), whether it is running (version,
  process id), whether the official templates are installed, a ComfyUI answering on the default
  port 8188, and, when nothing is installed, other ComfyUI folders in the usual places
  (`<drive>:\ComfyUI`, home, Documents). `next_step` names the call to make next.
- **`start`** starts ComfyUI with its own Python and waits until it answers. On failure the
  end of ComfyUI's log comes back as `log_tail`.
- **`stop`** ends the process that listens on the ComfyUI port, with its children. It refuses
  while jobs are running or waiting (`error_type: busy`) and when the port owner does not answer
  as ComfyUI (`not_comfyui`), unless `force=True`. Finding the port owner is Windows-only.
- **`logs`** reads ComfyUI's own log (`<ComfyUI>/user/comfyui_<port>.log`).
- **`install`** runs `scripts/install-comfyui.ps1` on `COMFYOPS_COMFYUI_DIR` in the background:
  git clone, Python 3.12 venv, CUDA torch, requirements. Several GB. On an existing folder it
  repairs and deletes nothing. It downloads no models. Needs git, uv and PowerShell.
- **`update`** needs ComfyUI stopped and a git checkout on a branch. In the background it runs
  `git pull --ff-only` and installs the new requirements with uv. It does not update custom
  nodes.

`install` and `update` return at once; `status` then carries `task` with `state` (running,
succeeded, failed) and `output_tail`. The full output is in `data/comfyui_<operation>.log`.
One task runs at a time, and its state is lost when this server restarts.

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
Artifacts persist to disk (`data/artifacts/comics/`) - zero base64 in JSON-RPC.

**Templates:** `flux_dev_panel` (scene + short text), `flux_clean_balloon`
(empty balloon space, dialogue composited deterministically in pass 2).

## comfy_library

Browse and record generations.

**Operations:** recent, search, record, scan_outputs, import_outputs

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `limit` | int | No | Max results (default 20) |
| `query` | str | For search | Search text across prompts |
| `prompt_id` | str | For record | Prompt ID to record |
| `workflow_id` | str | No | record: workflow that made it |
| `prompt_text` | str | No | record: the prompt |
| `seed_val` | int | No | record: the seed |
| `model` | str | No | record: model name |
| `outputs` | str | No | record: output files, as a JSON string |

`comfy_generate` records its own results; `record` is for generations made some other way.
`search` matches the query anywhere in the prompt.

`scan_outputs` counts the media files in ComfyUI's output folder that the library does not list.
`import_outputs` adds one entry per such file, with workflow id `imported`. Prompt, seed and model
are read from the graph ComfyUI stores in PNG files; videos, 3D files, audio and JPEG come in with
file name and date only. No file is moved or changed, and a second import adds nothing twice. The
dashboard offers the same import on the Gallery and Projects pages (`/api/library/import`).

## comfy_projects

Group generations into named projects and get their output files back.

**Operations:** create, list, get, update, delete, add, remove

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `operation` | Literal | Yes | Operation |
| `project` | str | For get, update, delete, add | Project name (case does not matter) or id |
| `name` | str | For create | The name. For update: the new name |
| `description` | str | No | create, update: what the project is for |
| `job_id` | str | For add, remove | Job id of a completed generation |
| `limit` | int | No | list: most projects. get: most generations. Default 20 |

A project is a name, a description and the generations filed under it. It owns no files.

- File a generation as it is made: `comfy_generate(..., project="fox short")`. With
  `wait=False` it is filed when `comfy_jobs` first sees the job completed.
- File one afterwards with `add`; take it out with `remove`. A generation is in one project
  at most.
- `get` returns the project and its generations, newest first: `job_id`, `workflow_id`,
  `prompt`, `seed`, `created_at` and `outputs`, each file with its `path` and `exists`
  (whether it is still on disk).
- `list` returns each project with its generation count, plus `unfiled_generations`.
- `delete` removes only the project. Its generations stay in the library, unfiled, and no
  file is deleted.

Names are unique whatever the case; a name made only of digits is refused because it would be
read as an id. Errors: `not_found` (lists existing projects), `exists`, `validation`.

Projects live in `data/library.sqlite3` next to the generations. The dashboard's Projects page
shows each project as a storyboard, in the order things were made, with a 3D viewer for models;
it uses the `/api/projects` routes (list, create, get, update, delete, add, remove, unfiled).

## comfy_gpu

The card is shared with Ollama, LM Studio and other programs. Nothing is ever unloaded
automatically: a release needs the model's exact id and `confirm=true`, given only after the
person agreed. The dashboard's **GPU** page does the same with buttons, and can also load a
picture model and keep it on the card between pictures.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `operation` | `status`, `release`, `restore` | required | What to do |
| `source` | `ollama`, `lmstudio`, `comfyui` | none | Who holds the model (release, restore) |
| `model_id` | str | none | The id from `status` (release, restore) |
| `confirm` | bool | false | release: the person said yes to this model |
| `programs` | bool | false | status: also list every program on the card |

REST: `GET /api/gpu`, `POST /api/gpu/release`, `/api/gpu/restore`, `/api/gpu/load`.

## comfy_cast

A character starts as a brief with several variants. `candidates` buys one picture per
variant from Nano Banana 3 (about 5 cents each at 2K), the person picks one, and that picture
is the master for everything drawn later. Files live in `data/cast/<slug>`, which git ignores.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `operation` | `list`, `get`, `brief`, `candidates`, `pick`, `budget` | required | What to do |
| `slug` | str | none | The character's id |
| `name`, `about`, `variants` | str, str, list | none | brief: who she is and the looks to try |
| `size` | `1K`, `2K`, `4K` | `2K` | brief: picture size |
| `only` | list | none | candidates: just these variant ids |
| `pick` | str | none | pick: the chosen variant |

Money: every call is booked at its highest possible price before it is sent, and refused when
it would pass the limit. The limit starts at $0 and is set only on the dashboard's **Cast**
page, never through a tool. The API key is typed there too; it is checked with a free call and
stored in `.env` as `COMFYOPS_GEMINI_KEY`.

REST: `/api/spend`, `/api/spend/limit`, `/api/spend/key`, `/api/cast`, `/api/cast/<slug>`,
`/api/cast/<slug>/candidates`, `/api/cast/<slug>/pick`, `/api/cast/<slug>/file/<name>`.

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
| `show_generation_card` | Single generation result. Takes `prompt`, `seed`, `workflow_id` (all required) and `outputs` (optional list) |

