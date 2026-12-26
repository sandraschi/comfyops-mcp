"""Immich as a source and a destination for photographs.

ComfyOps holds no Immich key. It talks to the web backend of immich-mcp, which
does. Three things are done there: find photographs, fetch one original, and
upload one finished file into an album. Nothing in Immich is changed or
replaced; an upload adds a new asset.
"""

from __future__ import annotations

import re
from pathlib import Path

import httpx

from comfyops_mcp import config as _cfg

PREFIX = "immich:"
ALBUM = "Colorized"
_ID = re.compile(r"^[0-9a-fA-F-]{8,64}$")


def _fail(error: str, error_type: str, **extra) -> dict:
    return {"ok": False, "error": error, "error_type": error_type, **extra}


def _unreachable() -> dict:
    return _fail(
        f"immich-mcp does not answer at {_cfg.IMMICH_MCP_URL}. Start it (start.ps1 in the immich-mcp folder), "
        "or set COMFYOPS_IMMICH_MCP_URL.",
        "immich_unreachable",
    )


def _detail(response: httpx.Response) -> str:
    try:
        return str(response.json().get("detail") or response.text)[:300]
    except ValueError:
        return response.text[:300]


async def _get(path: str, **params) -> httpx.Response | dict:
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.get(f"{_cfg.IMMICH_MCP_URL}/api/v1{path}", params=params or None)
    except httpx.HTTPError:
        return _unreachable()
    if response.status_code != 200:
        return _fail(f"Immich answered {response.status_code}: {_detail(response)}", "immich")
    return response


async def status() -> dict:
    """Whether immich-mcp answers and has an Immich key."""
    reply = await _get("/health")
    if isinstance(reply, dict):
        return {**reply, "url": _cfg.IMMICH_MCP_URL}
    configured = bool((reply.json().get("providers") or {}).get("immich_configured"))
    if not configured:
        return _fail("immich-mcp runs but has no Immich key in its .env.", "immich_not_configured")
    return {"ok": True, "url": _cfg.IMMICH_MCP_URL, "album": ALBUM}


async def search(query: str, limit: int = 24) -> dict:
    """Photographs matching a description. Videos are left out."""
    if not query.strip():
        return _fail("Say what to look for, for example 'black and white photograph'.", "validation")
    reply = await _get("/photos/search", query=query.strip(), search_type="smart", limit=max(1, min(limit, 100)))
    if isinstance(reply, dict):
        return reply
    photos = [
        {
            "id": item["id"],
            "filename": item.get("original_filename", ""),
            "date": item.get("local_date_time") or item.get("file_created_at") or "",
        }
        for item in reply.json()
        if isinstance(item, dict) and item.get("type") == "IMAGE" and not item.get("is_trashed")
    ]
    return {"ok": True, "photos": photos}


async def thumbnail(asset_id: str) -> tuple[bytes, str] | dict:
    if not _ID.match(asset_id):
        return _fail("That is not an Immich asset id.", "validation")
    reply = await _get(f"/photos/{asset_id}/thumbnail")
    if isinstance(reply, dict):
        return reply
    return reply.content, reply.headers.get("content-type", "image/webp")


_MIME_SUFFIX = {"image/jpeg": ".jpg", "image/png": ".png", "image/tiff": ".tif", "image/webp": ".webp"}


async def fetch_original(asset_id: str, filename: str = "") -> dict:
    """Save the original of one photograph into the data folder. Returns `path` and `filename`.

    `filename` is the name Immich shows for it, as a search result carries it.
    Without it the name is asked for, and if that fails the asset id is used.
    """
    if not _ID.match(asset_id):
        return _fail("That is not an Immich asset id.", "validation")
    original = await _get(f"/photos/{asset_id}/file")
    if isinstance(original, dict):
        return original
    if not filename:
        info = await _get(f"/photos/{asset_id}")
        if not isinstance(info, dict):
            filename = str(info.json().get("original_filename") or "")
    if not filename:
        mime = original.headers.get("content-type", "").split(";")[0].strip()
        filename = asset_id + _MIME_SUFFIX.get(mime, "")
    filename = Path(filename).name
    folder = Path(_cfg.DATA_DIR) / "colorize_in"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._") or f"{asset_id}.jpg"
    path = folder / safe
    path.write_bytes(original.content)
    return {"ok": True, "path": str(path), "filename": filename}


async def upload(path: Path, album: str = ALBUM) -> dict:
    """Add one file to Immich as a new asset in `album`. Nothing existing is replaced."""
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            response = await client.post(
                f"{_cfg.IMMICH_MCP_URL}/api/v1/photos/upload", params={"album_name": album}, json=[str(path)]
            )
    except httpx.HTTPError:
        return _unreachable()
    if response.status_code != 200:
        return _fail(f"Immich answered {response.status_code}: {_detail(response)}", "immich")
    done = response.json()
    if done.get("error_count"):
        return _fail("; ".join(done.get("errors") or ["The upload failed."])[:300], "immich")
    if done.get("duplicate_count") and not done.get("uploaded_count"):
        return {"ok": True, "duplicate": True, "album": album, "message": "Immich already has this exact file."}
    return {
        "ok": True,
        "duplicate": False,
        "album": album,
        "asset_ids": done.get("uploaded_assets") or [],
        "message": f"Added to Immich in the album '{album}'. The original photograph is untouched.",
    }
