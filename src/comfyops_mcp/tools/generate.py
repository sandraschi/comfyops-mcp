"""comfy_generate portmanteau - image, video, model_3d, upscale, inpaint, edit."""

import json
import logging
import random
from pathlib import Path
from typing import Annotated, Literal

from fastmcp import Context, FastMCP

from comfyops_mcp import config as _cfg
from comfyops_mcp import jobs as _jobs
from comfyops_mcp import official_templates as _tpl
from comfyops_mcp import projects as _projects
from comfyops_mcp.comfyui_manager import (
    check_vram,
    ensure_comfyui_running,
    get_object_info,
    queue_prompt,
    upload_image,
    wait_for_result,
)
from comfyops_mcp.manager_install import ensure_workflow_nodes
from comfyops_mcp.tools.library import record_generation
from comfyops_mcp.workflow_utils import normalize_for_prompt

logger = logging.getLogger(__name__)

_MODEL_VRAM_MAP = {
    "flux-klein-t2i": 6.0,
    "flux2-klein-t2i": 8.0,
    "flux-dev-t2i": 12.0,
    "flux-schnell-t2i": 12.0,
    "qwen-t2i-text": 8.0,
    "qwen-image-21-omni-fp8": 12.0,
    "zimage-fast": 5.0,
    "sdxl-lora-t2i": 5.5,
    "sdxl-t2i": 7.0,
    "sd15-t2i": 2.5,
    "sd15-img2img": 2.5,
    "sd15-inpaint": 2.5,
    "sd35-t2i": 12.0,
    "hidream-t2i": 14.0,
    "pixart-t2i": 4.0,
    "lumina2-t2i": 10.0,
    "hunyuan-image-t2i": 10.0,
    "wan21-t2v": 20.0,
    "wan22-t2v": 20.0,
    "wan22-i2v": 20.0,
    "hunyuan-t2v": 20.0,
    "hunyuan-i2v": 20.0,
    "ltx-fast-t2v": 8.0,
    "cosmos-t2v": 20.0,
    "mochi-t2v": 12.0,
    "esrgan-upscale": 2.0,
    "supir-restore": 8.0,
    "flux-inpaint": 10.0,
    "flux_dev_panel": 12.0,
    "flux_clean_balloon": 12.0,
    "longcat-t2v": 16.0,
    "longcat-extend": 16.0,
    "minimax-h3-t2v": 20.0,
    "minimax-h3-i2v": 20.0,
}


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": False})
    async def comfy_generate(
        operation: Annotated[
            Literal["image", "video", "model_3d", "upscale", "inpaint", "edit", "colorize"],
            "What to make. model_3d turns one image into a 3D model file (GLB). colorize adds colour to a "
            "black and white photograph given as a file path in image_input.",
        ],
        workflow_id: Annotated[
            str | None,
            "Workflow id from comfy_workflows list, or an official template id. Omit to let the server pick an "
            "official template that fits the operation and whose models are installed.",
        ] = None,
        prompt: Annotated[str, "Text prompt. Not used by model_3d."] = "",
        seconds: Annotated[float | None, "video: length in seconds."] = None,
        seed: Annotated[int | None, "Random seed for reproducibility. Omit for random."] = None,
        size: Annotated[str | None, "Image size as WxH (e.g. '1024x1024')."] = None,
        negative_prompt: Annotated[str | None, "Negative prompt."] = None,
        image_input: Annotated[
            str | None, "Input image for i2v/inpaint/edit/upscale: local file path or base64."
        ] = None,
        auto_install_nodes: Annotated[bool | None, "Install missing custom nodes via ComfyUI-Manager."] = None,
        project: Annotated[str | None, "File the result under this project (name or id from comfy_projects)."] = None,
        wait: Annotated[
            bool, "False: return the job id right after queueing (use for video and 3D); follow it with comfy_jobs."
        ] = True,
        ctx: Context = None,
    ) -> dict:
        """Generate image, video, or upscale via a curated ComfyUI workflow.

        ## RATIONALE
        Consolidated portmanteau: all generation modes share the same ComfyUI
        workflow submission and result polling pipeline. The operation
        discriminator selects the workflow type.

        ## Return Format
        {"success": bool, "prompt_id": str, "outputs": [{"filename", "path", ...}],
         "seed": int, "message": str}
        With wait=False, or when the wait runs past COMFYOPS_TIMEOUT (error_type
        "timeout"), there are no outputs yet: the job keeps running and "job_id"
        goes to comfy_jobs (status, wait, cancel).

        ## Examples
            comfy_generate(operation="image", workflow_id="flux-klein-t2i",
                           prompt="a cat surfing on a pizza slice", seed=42)
            comfy_generate(operation="upscale", workflow_id="esrgan-upscale",
                           prompt="", image_input="<base64>")
            comfy_generate(operation="video", prompt="waves at dusk", seconds=3, wait=False)
            comfy_generate(operation="model_3d", image_input="C:/pics/chair.png", wait=False)
            comfy_generate(operation="colorize", image_input="C:/scans/grandma_1952.jpg",
                           prompt="her dress was dark green")

        colorize takes a file path in image_input, or "immich:<asset id>" for a
        photograph in Immich (needs immich-mcp running), and, optionally, what is known
        about the colours in prompt. It keeps the photograph's own lightness at
        its own size and adds only colour, so no shape or face is redrawn. It
        returns "colorized", "original" (a copy) and "model_picture" (the edit
        model's own re-render, for comparison). The colours are a guess.

        Without workflow_id the server picks the most used official template
        for the task (text or image input decides between text-to-X and
        image-to-X) among those whose models are installed, and returns its id
        as "workflow_id" plus "verified": whether that template has been run
        and checked through this server. If none is ready, error_type
        "no_ready_template" lists the closest ones and how to download them.
        """
        project_id = None
        if project:
            project_id = _projects.resolve_id(project)
            if project_id is None:
                return {
                    "success": False,
                    "error": f"No project '{project}'.",
                    "error_type": "not_found",
                    "suggestions": [f"comfy_projects(operation='create', name='{project}')"],
                }

        if operation == "colorize":
            from comfyops_mcp.colorize import colorize

            result = await colorize(image_input or "", hint=prompt, seed=seed, project_id=project_id)
            return {"success": result.pop("ok"), "workflow_id": "colorize", **result}

        boot = await ensure_comfyui_running()
        if not boot.get("ok"):
            return {
                "success": False,
                "error": boot.get("error", "ComfyUI unavailable"),
                "error_type": "connection",
                "suggestions": boot.get("suggestions", ["Set COMFYOPS_COMFYUI_DIR."]),
            }

        picked = None
        if not workflow_id:
            if operation == "model_3d" and not image_input:
                return {
                    "success": False,
                    "error": "model_3d needs image_input: one picture of the object.",
                    "error_type": "validation",
                }
            nodes = await get_object_info()
            picked = _tpl.pick(operation, bool(image_input), boot.get("comfyui_version"), nodes.get("object_info"))
            if not picked["template"]:
                closest = picked["candidates"]
                return {
                    "success": False,
                    "error": f"No official '{picked['task']}' template has all its model files installed.",
                    "error_type": "no_ready_template",
                    "candidates": closest,
                    "suggestions": [
                        f"comfy_models(operation='download_template', template='{c['id']}')" for c in closest
                    ],
                }
            workflow_id = picked["template"]

        found = resolve_workflow(workflow_id, boot.get("comfyui_version"))
        if not found["ok"]:
            return {"success": False, **{k: v for k, v in found.items() if k != "ok"}}
        workflow, is_template = found["workflow"], found["is_template"]

        if not is_template:
            # Templates have no VRAM estimate here; ComfyUI offloads by itself.
            vram = await check_vram(_MODEL_VRAM_MAP.get(workflow_id, 6.0))
            if not vram["ok"]:
                return {
                    "success": False,
                    "error": vram["error"],
                    "error_type": "vram",
                    "suggestions": ["Close other GPU apps (LM Studio, Ollama).", "Try a smaller model workflow."],
                }

        if image_input:
            uploaded = await upload_image(image_input)
            if not uploaded["ok"]:
                return {"success": False, "error": uploaded["error"], "error_type": "image_input"}
            image_input = uploaded["name"]

        seed_val = seed if seed is not None else random.randint(0, 2**32 - 1)
        params = (prompt, seed_val, size, negative_prompt, image_input, seconds)

        info = await get_object_info()
        if is_template and not info.get("ok"):
            return {
                "success": False,
                "error": info.get("error", "ComfyUI node list unavailable"),
                "error_type": "connection",
            }
        api_wf, applied = to_prompt(workflow, is_template, info.get("object_info") if info.get("ok") else None, *params)
        if info.get("ok"):
            node_check = await ensure_workflow_nodes(
                api_wf if is_template else workflow, auto_install=auto_install_nodes
            )
            if not node_check.get("valid"):
                return {
                    "success": False,
                    "error": node_check.get("error") or node_check.get("message", "Missing nodes"),
                    "error_type": "missing_nodes",
                    "missing_types": node_check.get("still_missing") or node_check.get("missing_types", []),
                    "installed": node_check.get("installed", []),
                    "unmapped_types": node_check.get("unmapped_types", []),
                    "suggestions": [
                        "comfy_nodes/resolve - map class_types to Manager packages.",
                        "comfy_nodes/install - install by package name.",
                        "Add _meta.required_packs to workflow JSON.",
                    ],
                }
            if node_check.get("installed"):
                info = await get_object_info()
                api_wf, applied = to_prompt(
                    workflow, is_template, info.get("object_info") if info.get("ok") else None, *params
                )

        await _jobs.ensure_watcher()
        result = await queue_prompt(api_wf)
        if not result["ok"]:
            return {"success": False, "error": result["error"], "error_type": "comfyui"}

        prompt_id = result["prompt_id"]
        record = {
            "workflow_id": workflow_id,
            "prompt_text": prompt,
            "seed": seed_val,
            "model": workflow_id,
            "project_id": project_id,
        }
        still_running = {
            "prompt_id": prompt_id,
            "job_id": prompt_id,
            "seed": seed_val,
            "suggestions": [
                f"comfy_jobs(operation='status', job_id='{prompt_id}') - progress, then outputs.",
                f"comfy_jobs(operation='cancel', job_id='{prompt_id}')",
            ],
        }
        if applied is not None:
            still_running["applied"] = applied
        if picked:
            still_running.update(workflow_id=workflow_id, verified=picked["verified"])
        _jobs.track(prompt_id, len(api_wf), record)
        if not wait:
            return {"success": True, "status": "queued", "message": "Queued; not waiting.", **still_running}

        generation = await wait_for_result(prompt_id, _cfg.GENERATION_TIMEOUT)

        if generation.get("timed_out"):
            return {
                "success": False,
                "error": f"Still running after {_cfg.GENERATION_TIMEOUT}s. The job was not stopped.",
                "error_type": "timeout",
                **still_running,
            }
        _jobs.settled(prompt_id)
        if not generation["ok"]:
            return {"success": False, "error": generation["error"], "error_type": "generation", "prompt_id": prompt_id}

        record_generation(
            prompt_id=prompt_id,
            workflow_id=workflow_id,
            prompt_text=prompt,
            seed=seed_val,
            model=workflow_id,
            outputs=generation.get("outputs", []),
            project_id=project_id,
        )
        response = {
            "success": True,
            "prompt_id": prompt_id,
            "outputs": generation.get("outputs", []),
            "seed": seed_val,
            "message": f"Generated {len(generation.get('outputs', []))} file(s) with seed {seed_val}.",
        }
        if applied is not None:
            response["applied"] = applied
        if picked:
            response.update(workflow_id=workflow_id, verified=picked["verified"])
        return response


def resolve_workflow(workflow_id: str, comfyui_version: str | None = None) -> dict:
    """Find a workflow by id: the local depot first, then the official templates.

    A template is refused here when it needs a newer ComfyUI or model files that
    are not installed, so the caller never queues a job that cannot run.
    """
    wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
    if wf_path.exists():
        return {"ok": True, "workflow": json.loads(wf_path.read_text(encoding="utf-8")), "is_template": False}

    workflow = _tpl.load_template(workflow_id)
    if workflow is None:
        return {
            "ok": False,
            "error": f"Workflow '{workflow_id}' not found.",
            "error_type": "not_found",
            "suggestions": [
                "comfy_workflows(operation='list') - local depot.",
                "comfy_workflows(operation='templates', query=...) - official ComfyUI templates.",
            ],
        }

    needed = (_tpl.get_entry(workflow_id) or {}).get("minComfyUIVersion", "")
    if needed and comfyui_version and _tpl.version_tuple(comfyui_version) < _tpl.version_tuple(needed):
        return {
            "ok": False,
            "error": f"Template '{workflow_id}' needs ComfyUI {needed} or newer; {comfyui_version} is installed.",
            "error_type": "comfyui_version",
        }
    missing = [m for m in _tpl.template_models(workflow) if not m["installed"]]
    if missing:
        return {
            "ok": False,
            "error": f"Template '{workflow_id}' needs {len(missing)} model file(s) that are not installed.",
            "error_type": "missing_models",
            "missing_models": [{"name": m["name"], "directory": m["directory"]} for m in missing],
            "suggestions": [f"comfy_models(operation='download_template', template='{workflow_id}')"],
        }
    return {"ok": True, "workflow": workflow, "is_template": True}


def to_prompt(workflow, is_template, object_info, prompt, seed, size, negative_prompt, image_input, seconds=None):
    """API prompt with the caller's parameters written in. Returns (prompt, applied or None)."""
    api_wf = normalize_for_prompt(workflow, object_info)
    if is_template:
        applied = _tpl.apply_params(
            api_wf, prompt or None, negative_prompt, seed, size, image_input, seconds, object_info
        )
        return api_wf, applied
    return _apply_params(api_wf, prompt, seed, size, negative_prompt, image_input), None


def _apply_params(workflow, prompt, seed, size, negative_prompt, image_input):
    wf = json.loads(json.dumps(workflow))
    clip_encountered = 0
    for node_id, node in wf.items():
        if node_id.startswith("_"):
            continue
        cls = node.get("class_type", "")
        inputs = node.get("inputs", {})
        if cls in (
            "CLIPTextEncode",
            "CLIPTextEncodeFlux",
            "TextEncodeQwenImageEdit",
            "TextEncodeHunyuanVideo_ImageToVideo",
        ):
            if "text" in inputs or "clip_l" in inputs or "prompt" in inputs or "t5xxl" in inputs:
                clip_encountered += 1
                text = prompt if clip_encountered == 1 else (negative_prompt or "")
                if "text" in inputs:
                    inputs["text"] = text
                if "clip_l" in inputs:
                    inputs["clip_l"] = text
                if "t5xxl" in inputs:
                    inputs["t5xxl"] = text
                if "prompt" in inputs:
                    inputs["prompt"] = text
                if "user_prompt" in inputs:
                    inputs["user_prompt"] = text
        elif cls == "CLIPTextEncodeSDXL":
            clip_encountered += 1
            text = prompt if clip_encountered == 1 else (negative_prompt or "")
            inputs["text_g"] = text
            inputs["text_l"] = text
        elif cls == "CLIPTextEncodeHunyuanDiT":
            clip_encountered += 1
            text = prompt if clip_encountered == 1 else (negative_prompt or "")
            inputs["bert"] = text
            inputs["mt5xl"] = text
        elif cls == "CLIPTextEncodeLumina2":
            clip_encountered += 1
            inputs["user_prompt"] = prompt if clip_encountered == 1 else (negative_prompt or "")
        elif cls == "RandomNoise":
            if "noise_seed" in inputs:
                inputs["noise_seed"] = seed
        elif cls in ("KSampler", "SamplerCustom") or (cls == "FluxEraseNode" and "seed" in inputs):
            if "seed" in inputs:
                inputs["seed"] = seed
        elif (
            cls
            in (
                "EmptyLatentImage",
                "EmptySD3LatentImage",
                "EmptyFlux2LatentImage",
                "EmptyHunyuanImageLatent",
                "EmptyHunyuanLatentVideo",
                "EmptyHunyuanVideo15Latent",
                "EmptyLTXVLatentVideo",
                "EmptyCosmosLatentVideo",
                "EmptyMochiLatentVideo",
                "EmptyHiDreamO1LatentImage",
                "EmptyQwenImageLayeredLatentImage",
            )
            and size
        ):
            parts = size.split("x")
            if len(parts) == 2:
                inputs["width"] = int(parts[0])
                inputs["height"] = int(parts[1])
        elif (
            cls in ("WanImageToVideo", "Wan22ImageToVideoLatent", "HunyuanVideo15ImageToVideo", "HunyuanImageToVideo")
            and size
        ):
            parts = size.split("x")
            if len(parts) == 2:
                inputs["width"] = int(parts[0])
                inputs["height"] = int(parts[1])
        elif cls == "LoadImage" and image_input:
            inputs["image"] = image_input
    return wf
