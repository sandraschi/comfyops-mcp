"""REST route for the Colorize page. Replies are HTTP 200 with `ok`, and `error` plus `error_type`."""

from __future__ import annotations

import base64
import binascii
import re
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from comfyops_mcp import config as _cfg
from comfyops_mcp.colorize import _SUFFIXES, colorize
from comfyops_mcp.rest_server import _body

_MAX_BYTES = 60 * 1024 * 1024


def _fail(error: str, error_type: str = "validation") -> JSONResponse:
    return JSONResponse({"ok": False, "error": error, "error_type": error_type})


def _save_upload(name: str, data_url: str) -> Path | str:
    """Write a picture the browser sent into the data folder. Returns its path, or an error sentence."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name).strip("._") or "photo.png"
    if Path(safe).suffix.lower() not in _SUFFIXES:
        return f"'{Path(safe).suffix}' is not a picture format this can read."
    try:
        data = base64.b64decode(data_url.split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        return "The picture did not arrive intact."
    if not data or len(data) > _MAX_BYTES:
        return "The picture is empty or larger than 60 MB."
    folder = Path(_cfg.DATA_DIR) / "colorize_in"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / safe
    path.write_bytes(data)
    return path


async def colorize_post(request: Request) -> JSONResponse:
    """Body: {path} for a file here, {name, data} with a data: URL, or {immich_asset_id, immich_filename}."""
    body = await _body(request)
    path = str(body.get("path") or "")
    if body.get("immich_asset_id"):
        path = f"immich:{body['immich_asset_id']}"
    if not path:
        if not body.get("data"):
            return _fail("Choose a photograph first.")
        saved = _save_upload(str(body.get("name") or "photo.png"), str(body["data"]))
        if isinstance(saved, str):
            return _fail(saved)
        path = str(saved)
    seed = body.get("seed")
    return JSONResponse(
        await colorize(
            path,
            hint=str(body.get("hint") or ""),
            seed=seed if isinstance(seed, int) else None,
            immich_filename=str(body.get("immich_filename") or ""),
        )
    )


ROUTES = [Route("/api/colorize", endpoint=colorize_post, methods=["POST"])]
