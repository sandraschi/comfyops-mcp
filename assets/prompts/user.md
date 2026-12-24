# comfyops-mcp - User Guide

This guide shows how to use comfyops-mcp by talking to your assistant. You do not need to know ComfyUI. You say what you want, the assistant calls the tools, and the results land as files on your own disk. Each chapter explains what happens behind a request, which tool calls are made, and what a good answer looks like.

Throughout, tool calls are written the way the assistant makes them, for example `comfy_generate(operation="image", prompt="a red fox in fresh snow")`. You never type these yourself; they are shown so you can follow what is going on and ask for the right thing.

## 1. What you have

comfyops-mcp connects your assistant to a ComfyUI installation on your own computer. ComfyUI is the engine that turns prompts into pictures, videos and 3D models using model files and your graphics card. This server is the layer on top that picks a ready-made workflow, fills in your prompt, queues the job, follows it and tells you where the file is.

Three things run on your machine:

- ComfyUI itself, on port 11086. It works in the background. You do not have to look at it.
- The comfyops backend, on port 11087. This is what your assistant talks to.
- The dashboard, on port 11088. A web page with a ComfyUI panel, a generate form, a gallery, and lists of workflows and models.

A question that comes up often: "I do not see ComfyUI anywhere. Is it running?" ComfyUI has no window of its own here. It is a background process, and the server starts it when a generation needs it. Ask "is ComfyUI running?" and the assistant checks. If you do want to see ComfyUI's own node editor, the dashboard shows an "Open ComfyUI" button while ComfyUI runs.

What it costs: nothing for the software and no account. You pay in disk space (ComfyUI with its libraries is about 5 GB, models come on top), in graphics memory, and in waiting time. An NVIDIA card with 8 GB of memory or more is recommended. Without one, generation still works on the processor, but a single picture takes minutes.

## 2. First run - finding out where you stand

Start every new setup with one sentence:

> "Check my ComfyUI setup."

The assistant calls `comfy_server(operation="status")`. The answer tells it whether ComfyUI is installed in the folder the server expects, which version it is, whether it is running, whether the official templates are present, and a field called `next_step` that names the call to make next. A good assistant reads that field to you in plain words instead of guessing.

There are four situations.

**Nothing is installed, and nothing was found.** The assistant explains that installing ComfyUI means cloning it, building its Python environment and downloading its libraries, several GB in total, and asks whether to go ahead.

**Nothing is installed where the server looks, but a ComfyUI folder exists elsewhere.** The status lists it under other installs. The fix is a setting, not a tool call: the `COMFYOPS_COMFYUI_DIR` entry in the server's `.env` file has to point at that folder, and the server has to be restarted. The assistant can tell you the exact folder it found; you make the change.

**ComfyUI is installed but stopped.** That is normal. The assistant can start it now, or simply go ahead with your first picture, because a generation boots ComfyUI by itself.

**ComfyUI is running.** You are ready for the model check in chapter 4.

Example dialogue:

> You: Check my ComfyUI setup.
>
> Assistant: ComfyUI is installed at the configured folder and is on a git branch, but it is not running right now. The official templates are installed. The next step is to start it. Shall I?
>
> You: Yes.
>
> Assistant: Started. ComfyUI answers on port 11086. Your card reports 24 GB of graphics memory, most of it free.

Behind the second answer are two calls: `comfy_server(operation="start")` and `comfy_models(operation="health")`.

If you like a visual summary, ask "show me the status card". The assistant calls `show_comfyops_status_card()` and you get a small card with connected or offline, the number of workflows, the number of model files and the free graphics memory.

## 3. Installing, starting, stopping and updating ComfyUI

All of this is one tool, `comfy_server`, with different operations.

### Installing

> "Install ComfyUI for me."

The assistant confirms the size with you and then calls `comfy_server(operation="install")`. The installer runs in the background: it clones ComfyUI, creates a Python 3.12 environment, installs torch with CUDA support and ComfyUI's requirements. It needs git, uv and PowerShell on the machine; if one is missing the call says which. The call returns at once, so the assistant then polls `comfy_server(operation="status")` and reads the task state: running, succeeded or failed, with the last lines of the installer's output.

Things worth knowing:

- The installer downloads no models. After it finishes you have an engine with nothing to drive. Chapter 4 covers models.
- On an existing ComfyUI folder the installer repairs and deletes nothing. It is safe to run again when an install was interrupted.
- With no NVIDIA card, say so. The assistant then uses `comfy_server(operation="install", cpu_only=True)`, which installs the processor-only libraries.
- Only one install or update runs at a time.
- The same install is available as a button in the dashboard's ComfyUI panel, with the output shown live.

Example dialogue:

> You: Install ComfyUI.
>
> Assistant: That will clone ComfyUI into the configured folder and install its libraries, several GB of download, and it takes a while. It installs no models. Go ahead?
>
> You: Go ahead.
>
> Assistant: The install is running in the background. I will check on it.
>
> Assistant: Still running; the last lines show the torch download.
>
> Assistant: The install succeeded. ComfyUI is installed and not running yet. Next step: start it.

### Starting, stopping, restarting

- "Start ComfyUI" - `comfy_server(operation="start")`. It waits until ComfyUI answers. If the start fails, the reply carries the end of ComfyUI's log, and the assistant should show you the lines that matter.
- "Stop ComfyUI" - `comfy_server(operation="stop")`. It refuses while jobs are running or waiting, so you do not lose work by accident. If you really mean it, say "stop it anyway" and the assistant adds `force=True` after confirming with you.
- "Restart ComfyUI" - `comfy_server(operation="restart")`, the same rules. A restart is the standard cure after installing custom nodes or when ComfyUI behaves strangely.

Stopping frees the graphics memory ComfyUI holds, which is useful when you want the card for something else.

### Reading the log

> "Why did the last job fail? Show me the errors in the ComfyUI log."

The assistant calls `comfy_server(operation="logs", contains="error")`. Without a filter it returns the last 60 lines; you can ask for more, up to 500, with `lines`. A log that does not exist means ComfyUI has never run on this port.

### Updating

> "Is there a newer ComfyUI?"

`comfy_server(operation="status", check_update=True)` asks GitHub for the newest release and compares it with your installed version. If an update is available:

> "Update ComfyUI."

The update needs ComfyUI stopped, so the order is `comfy_server(operation="stop")`, then `comfy_server(operation="update")`, then polling status until the task has succeeded, then `comfy_server(operation="start")`. The update fast-forwards the ComfyUI checkout and installs the new requirements. It does not update custom nodes. Some official templates need a newer ComfyUI than the one you have; in that case the generation call says so, and updating is the fix.

## 4. Models - what is installed and what is missing

ComfyUI without model files is like a projector without film. A workflow names the files it needs (a diffusion model, a text encoder, a VAE and so on) and fails when one is absent.

### Seeing what you have

> "Which models do I have?"

`comfy_models(operation="list_installed")` scans every configured models folder and returns the files with their sizes, a count and the total size in GB. Zero files means either nothing is installed yet or the server is looking at the wrong folder.

> "How much graphics memory is free?"

`comfy_models(operation="health")` gives the ComfyUI version, total and free memory. `comfy_models(operation="check_vram", model_vram_gb=12)` answers the narrower question "would a 12 GB job fit right now".

### Getting what a template needs

The simplest way to get models is to let an official template tell you what it needs.

> "What do I need for the Flux 2 klein text to image template?"

The assistant calls `comfy_workflows(operation="template_get", workflow_id="image_flux2_klein_text_to_image")`. The answer lists each model file with its folder, where it downloads from, and whether it is already installed. If files are missing:

> "Download them."

`comfy_models(operation="download_template", template="image_flux2_klein_text_to_image")` fetches every file the template needs and does not have yet and puts each into the right ComfyUI folder. It reports each file as already installed, downloaded, skipped or failed. Two cautions: it can be many GB, and the call only returns when all files are done, so it can sit there for a long time. A good assistant tells you the number of files and the size before starting and asks for a yes.

Only Hugging Face downloads are made. A file whose address is somewhere else is listed as skipped, and you fetch that one by hand.

### Downloading one file

> "Download the Flux 2 klein diffusion model from Hugging Face."

For a single file the assistant uses `comfy_models(operation="download", ...)` with the repo, the file name and the target folder, for example `hf_repo="black-forest-labs/FLUX.2-klein-4b-fp8"`, `filename="flux-2-klein-4b-fp8.safetensors"`, `target="diffusion_models"`. Allowed targets are checkpoints, diffusion_models, loras, text_encoders, vae, upscale_models, clip, clip_vision, controlnet and embeddings; anything else is refused.

If you give a sha256 hash, the file is verified and a mismatch deletes the download. Without a hash the reply says plainly that the file is unverified. When the file sits in a subfolder of the repo, the assistant sets `dest_name` to the bare file name so the file lands directly in the target folder.

Some repos are gated and need a Hugging Face token. The token is a server setting (`COMFYOPS_HF_TOKEN` in the `.env` file). Do not paste a token into the chat; set it in the file and restart the server.

### The verified starter set

The repo's onboarding guide names a starter set for text to image of about 11.7 GB:

| File | Folder | Repo |
|------|--------|------|
| `flux-2-klein-4b-fp8.safetensors` | diffusion_models | `black-forest-labs/FLUX.2-klein-4b-fp8` |
| `qwen_3_4b.safetensors` | text_encoders | `Comfy-Org/flux2-klein` |
| `flux2-vae.safetensors` | vae | `Comfy-Org/flux2-dev` |

With those three in place the depot workflow `flux2-klein-t2i` runs.

### Models from Civitai

This server does not search or download from the Civitai catalog. That is the job of a separate server, civitai-mcp. If you say "get me that LoRA from Civitai", the right answer is that civitai-mcp does the search and download into the ComfyUI models folders, and comfyops-mcp then uses the file. If civitai-mcp is not connected, you can also copy a model file into the matching ComfyUI models subfolder by hand.

### A second drive

If your models live on more than one drive, the server can list several folders (separated by a semicolon in `COMFYOPS_MODELS_DIR`), and downloads go to the one with the most free space. But ComfyUI itself only loads folders declared in its own extra model paths file. A model the server can see and ComfyUI cannot load is almost always that file missing an entry.

## 5. Making a picture

> "Make a picture of a red fox in fresh snow."

The assistant calls `comfy_generate(operation="image", prompt="a red fox in fresh snow")`. No workflow is named, so the server picks an official text to image template whose model files are all installed. The reply names the template it chose, says whether that template has been verified through this server, gives the seed and lists the output files with full paths.

A good answer reads like this:

> Assistant: Done. I used the template image_minimax_h3_t2i (verified), seed 1830457712. The file is at D:\ComfyUI\output\... .png.

What you can add in plain words:

- **Size**: "in 1024 by 1024", "portrait, 832 by 1216". This becomes `size="832x1216"`.
- **Things to avoid**: "no text, no watermark" becomes `negative_prompt`. Not every model family uses a negative prompt; for an official template the reply's `applied` field says whether it landed.
- **A seed**: "use seed 42". Same seed and same workflow give the same picture, which is how you reproduce a result or change one detail while keeping the rest.
- **A specific workflow**: "use the SDXL workflow" becomes `workflow_id="sdxl-t2i"`.
- **A project**: "file it under fox short" becomes `project="fox short"`. See chapter 9.

### When no template is ready

If no text to image template has all its models, the reply is not a crash but a list: the closest templates, which files each is missing and how big they are, and the download call for each. The assistant should present that as a choice:

> Assistant: Nothing for text to image is ready yet. The closest option needs three files, about 12 GB in total. Shall I download them?

### Variations

> "Give me four variations."

There is no batch parameter. The assistant makes four calls with four different seeds and reports four files and four seeds. If you like number three, say "keep the seed of the third one and make the fox look left" and the assistant reuses that seed with the changed prompt.

### Choosing from the local depot

The repo ships a depot of curated workflows. Their ids are file names, for example `flux2-klein-t2i`, `flux-schnell-t2i`, `flux-dev-t2i`, `sd15-t2i`, `sdxl-t2i`, `sdxl-lora-t2i`, `sd35-t2i`, `zimage-fast`, `pixart-t2i`, `lumina2-t2i`, `hidream-t2i`, `hunyuan-image-t2i`, `qwen-t2i-text`. Not every one can run on your machine; that depends on your model files. Ask:

> "Which workflows can I actually run?"

`comfy_workflows(operation="list")` marks each workflow runnable or lists the model files it is missing. Of the depot, `flux2-klein-t2i` and `sd15-t2i` are the ones the repo documents as verified; the rest are curated but depend on your files and have not all been proven end to end.

Before a depot workflow runs, the server checks free graphics memory against an estimate for that workflow, for example about 2.5 GB for `sd15-t2i`, 7 GB for `sdxl-t2i`, 8 GB for `flux2-klein-t2i`, 12 GB for `flux-dev-t2i`. If too little is free, the job is refused instead of crashing halfway.

## 6. Editing, inpainting and upscaling

These three start from a picture you already have. Give the full path of the file.

**Edit** changes a picture according to a prompt.

> "Take C:/pics/fox.png and make it night with a full moon."

`comfy_generate(operation="edit", image_input="C:/pics/fox.png", prompt="night scene, full moon")`. Without a workflow id the server picks an image edit template; the verified one is `image_flux2_klein_image_edit_4b_distilled`, which the reference machine ran in 17 seconds. The depot also has `sd15-img2img`.


**Colorize** adds colour to a black and white photograph.

> "Colorize C:/scans/grandma_1952.jpg. Her dress was dark green."

`comfy_generate(operation="colorize", image_input="C:/scans/grandma_1952.jpg", prompt="her dress was dark green")`. The photograph itself is kept: every face, shape and grain stays as it is, at its own size, and only colour is added. You get the colorized picture, a copy of the original and the model's own re-render for comparison. The colours are a plausible guess. If one is wrong, say what it should be and run it again. The dashboard has the same on its Colorize page, with a slider between before and after.
**Inpaint** repaints part of a picture.

> "Inpaint C:/pics/room.png: put a green armchair in the empty corner."

`comfy_generate(operation="inpaint", image_input="C:/pics/room.png", prompt="a green armchair in the corner")`. Depot workflows: `flux-inpaint`, `sd15-inpaint`. The tool has a single image input and no separate mask parameter. How the area to repaint is decided therefore depends on the workflow you choose; ask the assistant to show the workflow's notes with `comfy_workflows(operation="get", workflow_id="flux-inpaint")` first.

**Upscale** makes a picture bigger, and restore cleans up a damaged or soft one.

> "Upscale C:/pics/old_scan.png."

`comfy_generate(operation="upscale", image_input="C:/pics/old_scan.png")`, or with a depot workflow `workflow_id="esrgan-upscale"` (light, about 2 GB) or `workflow_id="supir-restore"` (heavier, about 8 GB). The repo marks the depot's upscale and restore workflows as curated and not yet verified end to end, so treat the first result as a test.

The input image is uploaded to ComfyUI's input folder. A wrong path comes back as an image input error, not as a silent failure.

## 7. Making a video

Video takes minutes, so it is done differently: the job is queued and you get a job id back straight away.

> "Make a three second video of waves at dusk."

`comfy_generate(operation="video", prompt="waves at dusk", seconds=3, wait=False)` returns a job id at once. Then the assistant follows it:

`comfy_jobs(operation="status", job_id="...")` returns at once and, while the job runs, shows progress: the sampler step, the node being worked on, and how many nodes have started out of the total.

`comfy_jobs(operation="wait", job_id="...", timeout=300)` blocks for up to five minutes and returns as soon as the job ends. If the time runs out first, the reply says so and the job simply keeps running.

When the status is completed, the reply lists the output files with their paths.

**From a picture.** "Bring C:/pics/fox.png to life: the fox turns its head, two seconds." becomes `comfy_generate(operation="video", image_input="C:/pics/fox.png", prompt="the fox turns its head", seconds=2, wait=False)`. The verified image to video template is `video_minimax_h3_i2v`; on the reference machine two seconds were asked for, 2.3 seconds came out at 640 by 640 and 24 frames per second with audio, in 134 seconds of run time.

**About length.** `seconds` only works where the template has a place for a length. Many official video templates have one, some do not. The reply's `applied` field says whether your length landed. Templates also round to their own frame grid, so the result can be a little longer or shorter than asked.

**Depot video workflows.** `wan21-t2v`, `wan22-t2v`, `wan22-i2v`, `hunyuan-t2v`, `hunyuan-i2v`, `ltx-fast-t2v`, `mochi-t2v`, `cosmos-t2v`, `longcat-t2v`, `longcat-extend`, `minimax-h3-t2v`, `minimax-h3-i2v`. Most are estimated at 16 to 20 GB of graphics memory; `ltx-fast-t2v` at about 8 GB. The repo marks the depot's video workflows as curated and not yet verified end to end. The official templates picked automatically are the better-proven path.

Example dialogue:

> You: Animate C:/pics/fox.png, two seconds, the fox turns its head.
>
> Assistant: Queued as job 8e8262ea. I picked the template video_minimax_h3_i2v (verified). This usually takes a couple of minutes; I will follow it.
>
> Assistant: Running: step 6 of 20.
>
> Assistant: Finished. The video is at D:\ComfyUI\output\... .mp4. The template accepted the length; the clip came out at 2.3 seconds.

## 8. Making a 3D model

> "Make a 3D model from C:/pics/chair.png."

`comfy_generate(operation="model_3d", image_input="C:/pics/chair.png", wait=False)`. A 3D run needs exactly one picture of the object and no prompt. The result is a GLB file, a common 3D format that game engines, 3D editors and most viewers open.

The verified template is `3d_pixal3d_trellis2_image_to_model`. On the reference machine it took 271 seconds and produced a GLB of about 700 thousand triangles with PBR textures, 63 MB in size.

Tips for the input picture, from how image to 3D works in general: one object, fully visible, plain background, even light. A cluttered photo gives a cluttered model.

The output list of a 3D run contains the saved model first and then around ten preview images that nodes left in ComfyUI's temp folder. The assistant should point you to the GLB, not to the previews.

A nice chain is picture, then video, then model, all filed in one project:

> "Create a project called fox short. Make a picture of a red fox in fresh snow in it. Then make a two second video from that picture, and a 3D model from the same picture."

That is one `comfy_projects` create, one `comfy_generate` image with `project="fox short"`, and then a video and a model_3d call that use the first result's path as `image_input`, both with `wait=False` and the same project.

## 9. Jobs - the queue

Your graphics card does one job at a time. Everything you queue waits in line in ComfyUI.

- "What is running?" - `comfy_jobs(operation="list", status="in_progress")`
- "What is waiting?" - `comfy_jobs(operation="list", status="pending")`
- "What failed today?" - `comfy_jobs(operation="list", status="failed")`
- "Show the last jobs" - `comfy_jobs(operation="list", limit=10)`
- "How far is the video?" - `comfy_jobs(operation="status", job_id="...")`
- "Cancel it" - `comfy_jobs(operation="cancel", job_id="...")`

Cancel interrupts a running job or removes a waiting one. A job removed while it was still waiting disappears from ComfyUI entirely, so asking for its status afterwards gives "not found"; that is expected. Cancelling something that already finished does nothing and is not an error.

**The timeout is not a failure.** When you make something with the normal waiting call and it takes longer than the server's wait limit (300 seconds unless changed with `COMFYOPS_TIMEOUT`), the reply says "timeout" and includes the job id. The job was not stopped. The assistant should follow it with `comfy_jobs` and must not submit it a second time; otherwise the card does the work twice.

**Progress has a memory limit.** Step-by-step progress exists only for jobs that this server process queued, and it is forgotten when the server restarts. Status and output files come from ComfyUI and survive a restart.

## 10. Projects - keeping things together

A project is a name, a description and a list of generations. It owns no files and moves no files. Its use is getting everything that belongs together back in one answer, with the full path of every output.

> "Create a project called fox short for the winter fox clip and model."

`comfy_projects(operation="create", name="fox short", description="winter fox clip and model")`

> "Make a picture of a red fox in snow, in the fox short project."

`comfy_generate(operation="image", prompt="a red fox in snow", project="fox short")`. If the project name has a typo, the call is refused before anything is queued, and the reply suggests creating it.

> "What is in fox short?"

`comfy_projects(operation="get", project="fox short")` lists the generations newest first, each with its job id, workflow, prompt, seed, time and output files. Every file carries its path and a flag saying whether it still exists on disk, so you find out at once if something was moved or deleted.

Other requests:

- "List my projects" - `comfy_projects(operation="list")`, which also says how many generations are filed nowhere.
- "Add yesterday's job to fox short" - `comfy_projects(operation="add", project="fox short", job_id="...")`. If you do not know the job id, ask the assistant to search the library first.
- "Take that one out of the project" - `comfy_projects(operation="remove", job_id="...")`.
- "Rename fox short to winter fox" - `comfy_projects(operation="update", project="fox short", name="winter fox")`.
- "Change the description" - the same operation with `description`.
- "Delete the project" - `comfy_projects(operation="delete", project="winter fox")`. Only the project goes. The generations stay in the library, unfiled, and no file is deleted.

Rules: names are unique regardless of upper or lower case, a name made only of digits is refused because it would be mistaken for an id, and a generation is in one project at most. For jobs queued without waiting, the filing happens when the job is first seen completed through `comfy_jobs`.

Projects exist only through your assistant. The dashboard has no project page.

## 11. The library and the gallery

Every finished generation is recorded: job id, workflow, prompt, seed, output files, time.

> "What did I make recently?"

`comfy_library(operation="recent", limit=10)`

> "Find the generations with a lighthouse in the prompt."

`comfy_library(operation="search", query="lighthouse")`. The search looks at the prompt text.

This is also how you recover a seed: "what seed did the lighthouse picture use?" is a library search, and with the seed and the workflow id you can reproduce or vary the picture.

`comfy_library(operation="record", ...)` writes an entry by hand. You rarely need it, because the generation tools record on their own. It is there for a result made outside these tools that you want in the history.

`comfy_library(operation="import_outputs")` brings in everything ComfyUI made on its own: each picture, video or 3D file in its output folder that the library does not list becomes an entry. For PNG files the prompt, seed and model are read from the file. Other files come in with file name and date only. `scan_outputs` tells you first how many files that would be. The dashboard has the same import as a button on the Gallery and Projects pages.

For a nicer summary of one result ask "show that as a card": `show_generation_card(prompt=..., seed=..., workflow_id=..., outputs=[...])`.

The dashboard's gallery page shows the same library for people: sorting, filtering by workflow or date, exporting the list as CSV or JSON, and deleting records in batches. Deleting there removes records only; the files stay on disk. Those gallery actions are in the dashboard, not in the assistant's tools.

## 12. Official templates - the big catalogue

ComfyUI ships with several hundred official templates for pictures, video, audio and 3D. This server can search them, check what they need and run them. Searching works even while ComfyUI is stopped.

> "What official video templates are there?"

`comfy_workflows(operation="templates", kind="video")` lists them, most used first. Kinds are image, video, audio, 3d and llm.

> "Find an official template for text to video."

`comfy_workflows(operation="templates", query="text to video", kind="video")`. Every word of the query has to match.

> "Show more results."

Add `limit`, for example `limit=60`. The default is 30.

> "Include the ones that use paid services."

By default, templates that call paid partner services are hidden, because they cost money on the partner's side and need the partner's account. `include_api=True` lists them as well. Decide knowingly before running one.

> "Tell me about that template."

`comfy_workflows(operation="template_get", workflow_id="video_minimax_h3_i2v")` gives the details and the model files it needs with their installed state.

> "Run it."

`comfy_generate(operation="video", workflow_id="video_minimax_h3_i2v", image_input="C:/pics/fox.png", seconds=2, wait=False)`. A template with missing files is refused before queueing, with the list of files and the download call. A template that needs a newer ComfyUI is refused with that message.

After a template run, look at what was applied. A template only takes the inputs it has a place for; the reply says which of prompt, negative prompt, seed, size, image and seconds landed.

## 13. Your own workflows

If you or someone else built a workflow in ComfyUI's node editor, you can add it to the depot and run it by name.

> "Register this workflow as my-portrait." (with the JSON pasted or read from a file)

`comfy_workflows(operation="register", workflow_id="my-portrait", workflow_json="...", name="My portrait", description="...", tags="t2i,portrait", source_url="...")`. Both export formats work: the API format, and the normal canvas save, which is stored as it is and converted when it runs. Registering under an id that already exists replaces that workflow, so pick a new id unless replacing is what you want.

Then:

- "Is it valid?" - `comfy_workflows(operation="validate", workflow_id="my-portrait")` checks that the file parses and counts the nodes.
- "Show its details" - `comfy_workflows(operation="get", workflow_id="my-portrait")`.
- "Find my portrait workflows" - `comfy_workflows(operation="search", query="portrait")` or by tag with `tags="portrait"`.
- "Where can I find more workflows?" - `comfy_workflows(operation="discover")` names community places: the official examples, CivitAI, OpenArt, the ComfyUI Registry, the ComfyUI subreddit and Discord. It lists the places; it does not fetch anything from them.

## 14. Custom nodes

Community workflows often use node types that plain ComfyUI does not have. These come in packages installed with ComfyUI-Manager. The tool is `comfy_nodes`.

> "Is ComfyUI-Manager installed?"

`comfy_nodes(operation="status")`.

> "Does my-portrait need extra nodes?"

`comfy_nodes(operation="ensure", workflow_id="my-portrait", auto_install=False)` checks the workflow against the running ComfyUI and reports what is missing without installing anything.

> "Which packages provide ImpactInt and VHS_LoadVideo?"

`comfy_nodes(operation="resolve", missing_types="ImpactInt,VHS_LoadVideo")` maps node types to package names.

> "Install them."

`comfy_nodes(operation="install", packages="ComfyUI-Impact-Pack,ComfyUI-VideoHelperSuite")`. After the install, ComfyUI is restarted. A package that is not in the Manager catalog can be installed from its git address with `comfy_nodes(operation="install_git", git_url="...")`.

Two things to keep in mind. A custom node is third-party code that runs inside ComfyUI with full access to your machine, so install only what you trust, and expect the assistant to ask before it does. And the restart after an install interrupts whatever ComfyUI was doing, so do not install nodes in the middle of a long video job.

By default the server installs missing nodes automatically when a generation needs them. If you prefer to be asked every time, say so; the assistant can pass `auto_install_nodes=False` on generation calls, and the server-wide default is the `COMFYOPS_AUTO_INSTALL_NODES` setting.

## 15. Comics

`comfy_comic` makes comic panels one at a time and glues them into a strip.

> "Draw a comic panel: an explorer finds a golden idol in a cavern, vintage pulp style, and he says STOP!"

`comfy_comic(operation="generate_panel", prompt="explorer finds a golden idol in a cavern", verbatim_dialogue="STOP!", style_preset="vintage_pulp")`. The reply gives the panel's file path, a preview line and the seed used.

How to get good panels:

- Describe the scene in the prompt and keep the spoken text out of it. The dialogue goes in its own field.
- Keep dialogue very short, twelve words at most and preferably a few. Image models misspell long text.
- Three styles exist: `vintage_pulp`, `modern_graphic_novel` and `ligne_claire`. Use one style for the whole strip.
- Two templates exist. `flux_dev_panel` draws the scene with the short text in a speech balloon. `flux_clean_balloon` draws the scene with empty balloon space and no text; the lettering is then added afterwards in an image editor or another tool, which gives exact spelling. This tool does not do that lettering step.
- Panels are 1024 by 1024 unless you ask for other `width` and `height`.
- Both templates use the FLUX dev model set and want about 12 GB of free graphics memory.

> "Put the three panels into a strip."

`comfy_comic(operation="assemble_strip", panel_paths=["...1.png", "...2.png", "...3.png"])` lays them out left to right with a white gutter and black borders. For a square page of four, use `layout="grid_2x2"`, which needs exactly four panels. `gutter_width` sets the spacing. Assembly needs no graphics card.

One practical warning: the assembled strip is always saved under the same file name in the comics folder of the server's data directory. Assemble a second strip and the first is replaced. Copy a strip you want to keep before making the next.

## 16. Asking for a plan

> "Plan a cinematic aerial shot of a cyberpunk city for me."

`comfy_agentic_assist(goal="Create a cinematic aerial shot of a cyberpunk city")` asks your chat application's own model to write a plan: which workflow, a detailed prompt, parameters. It only plans; nothing is generated by this call. It needs a chat application that supports MCP sampling. Where that is missing, the call says so, and the assistant plans the steps itself with the other tools, which works just as well.

## 17. Troubleshooting

**"ComfyUI not reachable" or a connection error.** Ask for a status check. Typical causes: ComfyUI is not installed where the server looks, it is stopped and could not boot, or another program holds port 11086. The status call's next step and the ComfyUI log (`comfy_server(operation="logs", contains="error")`) tell which.

**ComfyUI starts and dies.** The start reply contains the end of the log. Usual suspects are a broken Python environment (running install again repairs it without deleting anything) and a graphics driver or torch mismatch.

**"Only X GB VRAM free, need about Y GB."** The memory guard refused the job. Close other programs that use the graphics card, such as local chat model runners, or choose a smaller workflow. "How much VRAM is free?" shows the current state. Stopping and starting ComfyUI also releases what it holds.

**"No official template has all its model files installed."** Nothing is broken; models are missing. The reply lists candidates and their download calls. Pick one and let the assistant download it.

**"Template needs N model files that are not installed."** The same, for a template you named. `download_template` fixes it.

**"Template needs ComfyUI X or newer."** Update ComfyUI: stop, update, start.

**"Workflow not found."** The id matches neither a depot file nor an official template. Depot ids are file names without the extension; ask for the list.

**Missing nodes.** The workflow uses custom nodes that are not installed. See chapter 14.

**A generation "timed out".** It is still running. Follow the job id. If your jobs regularly take longer than the wait limit, use the no-wait style, or raise `COMFYOPS_TIMEOUT` in the `.env` file.

**A model is listed but ComfyUI says it cannot find it.** The server lists a folder that ComfyUI itself does not load. Declare the folder in ComfyUI's extra model paths file.

**A download failed with a hash mismatch.** The file did not match the expected sha256 and was deleted. Try again; if it repeats, the hash or the file name is wrong.

**A gated Hugging Face repo refuses the download.** A token is needed in the server's `.env` file as `COMFYOPS_HF_TOKEN`, and the model's terms must be accepted on the Hugging Face website with that account.

**The first picture takes much longer than the next.** The first run loads the model and the text encoder into graphics memory. Later runs with the same model are faster.

**The result ignores my size, negative prompt or length.** For official templates, the reply's applied field shows what the template accepted. A template without a place for an input simply does not use it.

**Stop refuses with "busy".** Jobs are queued. Cancel them or wait, or confirm a forced stop.

**Install or update says "busy".** Another install or update task is still running. Check status.

**The dashboard page is blank.** The dashboard on port 11088 cannot reach the backend on port 11087. Check that the backend is running.

**"Address already in use" at startup.** A leftover process holds one of the three ports. The repo's start script clears such leftovers; run it again.

## 18. Longer example dialogues

### From nothing to a first picture

> You: I just set this up. Can you make me a picture?
>
> Assistant: Let me check the setup first. ComfyUI is installed and stopped, the templates are present. I count zero model files, so nothing can generate yet. For text to image the closest official template needs three files, about 12 GB. Shall I download them?
>
> You: Yes.
>
> Assistant: Downloading; this call returns when all three are done.
>
> Assistant: All three downloaded and verified. What should the picture show?
>
> You: A lighthouse in a storm, portrait format.
>
> Assistant: Done, seed 774120993, 832 by 1216. The file is at D:\ComfyUI\output\... .png. The first run took longer because the model had to load.

Calls in order: `comfy_server` status, `comfy_models` list_installed, `comfy_generate` image (which returned the candidates), `comfy_models` download_template, `comfy_generate` image with `size="832x1216"`.

### A queued evening

> You: Queue three videos from the pictures in my fox project, two seconds each, and tell me when they are done.
>
> Assistant: The project has three pictures; all three files still exist. I queued three image to video jobs without waiting. They run one after another. I will check on them.
>
> Assistant: The first is finished, the second is at step 11 of 20, the third is waiting.
>
> You: Cancel the third.
>
> Assistant: Removed from the queue before it started.

Calls: `comfy_projects` get, three `comfy_generate` video calls with `wait=False` and `project`, `comfy_jobs` list, `comfy_jobs` status, `comfy_jobs` cancel.

### Reproducing a result

> You: Last week I made a harbour at dawn that I liked. Make it again, wider.
>
> Assistant: I found it in the library: workflow flux2-klein-t2i, seed 55102347. Running it again with the same seed at 1344 by 768. Note that a different size changes the composition even with the same seed; if you want the identical picture, I keep the original size.

Calls: `comfy_library` search, then `comfy_generate` image with `workflow_id`, `seed` and `size`.

### A workflow from a friend

> You: A friend sent me this workflow file. Can we use it?
>
> Assistant: I registered it as friend-portrait; it has 24 nodes. It uses two node types that your ComfyUI does not have. They come from one Manager package. Installing it runs third-party code and restarts ComfyUI. Install?
>
> You: Yes.
>
> Assistant: Installed and restarted. The workflow's nodes are all present now. It also names a checkpoint you do not have; that one is on Civitai, which is handled by the separate civitai-mcp server, not by this one.

Calls: `comfy_workflows` register, `comfy_nodes` ensure with `auto_install=False`, `comfy_nodes` install, `comfy_nodes` ensure, `comfy_workflows` list.

## 19. Good habits

- Start a session with a status check. It takes a second and prevents most confusion.
- Let the server choose the template unless you have a reason. The automatic choice prefers what is installed and verified.
- Use the no-wait style for video and 3D, and for anything you queue in bulk.
- Put related work in a project from the start. Filing afterwards is possible but needs job ids.
- Note seeds for results you like. The library keeps them, but saying "keep that seed" in the moment is quicker.
- Ask what a download will cost in GB before saying yes.
- Results are local files. Nothing leaves your machine through this server, and it has no function to post or send your results anywhere.
- When something fails, ask for the error text and the log lines. The messages are written to be read.
