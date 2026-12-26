"""REST routes for Immich on the Colorize page. Replies are HTTP 200 with `ok`, and `error` plus `error_type`."""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from comfyops_mcp import config as _cfg
from comfyops_mcp import immich as _immich
from comfyops_mcp.rest_server import _body


async def immich_status(_request: Request) -> JSONResponse:
    return JSONResponse(await _immich.status())


async def immich_search(request: Request) -> JSONResponse:
    return JSONResponse(await _immich.search(request.query_params.get("q", "")))


async def immich_thumbnail(request: Request) -> Response:
    found = await _immich.thumbnail(request.path_params["asset_id"])
    if isinstance(found, dict):
        return JSONResponse(found, status_code=404)
    return Response(content=found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=3600"})


async def immich_upload(request: Request) -> JSONResponse:
    """Body: {rel}, the path of a colorized result below ComfyUI's output folder. Only those can be sent."""
    rel = str((await _body(request)).get("rel") or "")
    root = (Path(_cfg.COMFYUI_DIR) / "output" / "colorized").resolve()
    target = (Path(_cfg.COMFYUI_DIR) / "output" / rel).resolve()
    if not rel or not target.is_relative_to(root) or not target.is_file():
        return JSONResponse(
            {"ok": False, "error": "Only a colorized result can be added to Immich.", "error_type": "validation"}
        )
    return JSONResponse(await _immich.upload(target))


ROUTES = [
    Route("/api/immich/status", endpoint=immich_status),
    Route("/api/immich/search", endpoint=immich_search),
    Route("/api/immich/thumbnail/{asset_id}", endpoint=immich_thumbnail),
    Route("/api/immich/upload", endpoint=immich_upload, methods=["POST"]),
]
