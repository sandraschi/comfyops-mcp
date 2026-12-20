"""REST routes for the ComfyUI lifecycle: what the dashboard's install and start buttons call."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse

from comfyops_mcp import comfyui_server as _srv


async def _body(request: Request) -> dict:
    if not request.headers.get("content-type", "").startswith("application/json"):
        return {}
    try:
        data = await request.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _reply(result: dict) -> JSONResponse:
    """Always 200: the dashboard reads `ok`, `error` and `error_type` from the body."""
    return JSONResponse(result)


async def api_comfyui_status(request: Request) -> JSONResponse:
    check_update = request.query_params.get("check_update", "").lower() in ("1", "true", "yes")
    return JSONResponse({"ok": True, **await _srv.status(check_update)})


async def api_comfyui_start(_request: Request) -> JSONResponse:
    return _reply(await _srv.start())


async def api_comfyui_stop(request: Request) -> JSONResponse:
    return _reply(await _srv.stop(bool((await _body(request)).get("force"))))


async def api_comfyui_restart(request: Request) -> JSONResponse:
    stopped = await _srv.stop(bool((await _body(request)).get("force")))
    if not stopped["ok"]:
        return _reply(stopped)
    return _reply(await _srv.start())


async def api_comfyui_install(request: Request) -> JSONResponse:
    return _reply(_srv.install(bool((await _body(request)).get("cpu_only"))))
