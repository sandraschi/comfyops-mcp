"""REST routes for the dashboard's GPU and Cast pages."""

from __future__ import annotations

import asyncio
import random

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from comfyops_mcp import casting as _cast
from comfyops_mcp import comfyui_manager as _comfy
from comfyops_mcp import gpu as _gpu
from comfyops_mcp import nanobanana as _nb
from comfyops_mcp.rest_server import _body
from comfyops_mcp.tools.generate import _MODEL_VRAM_MAP, resolve_workflow, to_prompt

# Workflows worth keeping on the card, smallest useful picture for the warm-up.
KEEPABLE = {
    "flux2-klein-t2i": "FLUX.2 klein 4B (Apache 2.0, results may be published)",
    "qwen-image-21-omni-fp8": "Qwen-Image 2.1 (research licence, do not publish results)",
    "sd15-t2i": "Stable Diffusion 1.5",
}


async def gpu_status(request: Request) -> JSONResponse:
    result = await _gpu.status(programs=request.query_params.get("programs") == "1")
    result["keepable"] = [{"id": k, "label": v, "gb": _MODEL_VRAM_MAP.get(k, 6.0)} for k, v in KEEPABLE.items()]
    return JSONResponse(result)


async def gpu_release(request: Request) -> JSONResponse:
    body = await _body(request)
    return JSONResponse(await _gpu.release(body.get("items") or [], confirm=body.get("confirm") is True))


async def gpu_restore(request: Request) -> JSONResponse:
    body = await _body(request)
    return JSONResponse(await _gpu.restore(str(body.get("source")), str(body.get("id"))))


async def load_and_keep(workflow_id: str) -> dict:
    """Start ComfyUI if needed, run one tiny picture so the model loads, and leave it on the card."""
    if workflow_id not in KEEPABLE:
        return {"ok": False, "error": f"'{workflow_id}' cannot be kept loaded.", "error_type": "not_found"}
    boot = await _comfy.ensure_comfyui_running()
    if not boot.get("ok"):
        return {"ok": False, "error": boot.get("error", "ComfyUI did not start."), "error_type": "connection"}
    room = await _comfy.check_vram(_MODEL_VRAM_MAP.get(workflow_id, 6.0))
    if not room.get("ok"):
        return {"ok": False, "error": room.get("error"), "error_type": "vram"}
    found = resolve_workflow(workflow_id, boot.get("comfyui_version"))
    if not found["ok"]:
        return {"ok": False, "error": found.get("error"), "error_type": found.get("error_type")}
    info = await _comfy.get_object_info()
    graph, _applied = to_prompt(
        found["workflow"],
        found["is_template"],
        info.get("object_info") if info.get("ok") else None,
        "a plain grey square",
        random.randint(0, 2**32 - 1),
        "512x512",
        None,
        None,
    )
    before = _comfy.kept_loaded()
    _comfy.keep_loaded(workflow_id)
    queued = await _comfy.queue_prompt(graph)
    done = await _comfy.wait_for_result(queued["prompt_id"]) if queued.get("ok") else queued
    if not done.get("ok"):
        _comfy.keep_loaded(before)
        return {"ok": False, "error": done.get("error"), "error_type": "generation"}
    return {"ok": True, "message": f"{KEEPABLE[workflow_id]} is loaded and stays until you unload it."}


async def gpu_load(request: Request) -> JSONResponse:
    return JSONResponse(await load_and_keep(str((await _body(request)).get("workflow_id"))))


async def spend(_request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, **_nb.budget()})


async def spend_limit(request: Request) -> JSONResponse:
    body = await _body(request)
    usd = body.get("usd")
    if isinstance(usd, bool) or not isinstance(usd, int | float):
        return JSONResponse({"ok": False, "error": "Send usd as a number.", "error_type": "limit"})
    return JSONResponse(_nb.set_limit(float(usd), str(body.get("note") or "dashboard")))


async def key_check(_request: Request) -> JSONResponse:
    return JSONResponse(await _nb.check_key())


async def key_save(request: Request) -> JSONResponse:
    return JSONResponse(await _nb.save_key(str((await _body(request)).get("key") or "")))


async def cast_list(_request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "cast": _cast.list_cast()})


async def cast_get(request: Request) -> JSONResponse:
    try:
        return JSONResponse(_cast.get(request.path_params["slug"]))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc), "error_type": "not_found"})


async def cast_candidates(request: Request) -> JSONResponse:
    """Starts the round and answers at once; the page follows it through cast_get."""
    slug, body = request.path_params["slug"], await _body(request)
    try:
        task = _cast.start_candidates(slug, body.get("only"))
        done, _pending = await asyncio.wait({task}, timeout=1.0)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc), "error_type": "not_found"})
    # Refusals (no budget, nothing to do) come back within the second.
    return JSONResponse(task.result() if done else {"ok": True, "started": True, "character": _cast.get(slug)})


async def cast_pick(request: Request) -> JSONResponse:
    body = await _body(request)
    try:
        return JSONResponse(_cast.pick(request.path_params["slug"], str(body.get("id"))))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc), "error_type": "not_found"})


async def cast_file(request: Request) -> Response:
    try:
        path = _cast.picture_path(request.path_params["slug"], request.path_params["name"])
    except ValueError:
        path = None
    return FileResponse(path) if path else JSONResponse({"ok": False, "error": "No such picture."}, status_code=404)


ROUTES = [
    Route("/api/gpu", endpoint=gpu_status),
    Route("/api/gpu/release", endpoint=gpu_release, methods=["POST"]),
    Route("/api/gpu/restore", endpoint=gpu_restore, methods=["POST"]),
    Route("/api/gpu/load", endpoint=gpu_load, methods=["POST"]),
    Route("/api/spend", endpoint=spend),
    Route("/api/spend/limit", endpoint=spend_limit, methods=["POST"]),
    Route("/api/spend/key", endpoint=key_check),
    Route("/api/spend/key", endpoint=key_save, methods=["POST"]),
    Route("/api/cast", endpoint=cast_list),
    Route("/api/cast/{slug}", endpoint=cast_get),
    Route("/api/cast/{slug}/candidates", endpoint=cast_candidates, methods=["POST"]),
    Route("/api/cast/{slug}/pick", endpoint=cast_pick, methods=["POST"]),
    Route("/api/cast/{slug}/file/{name:path}", endpoint=cast_file),
]
