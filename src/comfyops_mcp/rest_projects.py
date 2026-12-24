"""REST routes for the Projects page: a project shown as a storyboard of what was made in it.

Every reply is HTTP 200 with `ok`, and `error` plus `error_type` when it is not.
A file is offered to the page only when it sits in ComfyUI's output folder and is
still on disk; working files from ComfyUI's temp folder are left out.
"""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from comfyops_mcp import config as _cfg
from comfyops_mcp import projects as _prj
from comfyops_mcp.rest_server import _body

_KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif"},
    "video": {".mp4", ".webm", ".mov"},
    "model": {".glb", ".gltf"},
    "audio": {".mp3", ".wav", ".flac", ".ogg"},
}


def _kind(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return next((kind for kind, suffixes in _KINDS.items() if suffix in suffixes), "file")


def _shown_files(outputs: list) -> list[dict]:
    """The files the page can show: in the output folder, on disk, with the path the file route takes."""
    root = (Path(_cfg.COMFYUI_DIR) / "output").resolve()
    shown = []
    for out in outputs:
        if not isinstance(out, dict) or not out.get("path") or not out.get("exists"):
            continue
        path = Path(out["path"]).resolve()
        if not path.is_relative_to(root):
            continue
        shown.append(
            {
                "filename": path.name,
                "rel": path.relative_to(root).as_posix(),
                "kind": _kind(path.name),
                "bytes": path.stat().st_size,
            }
        )
    return shown


def _frame(item: dict) -> dict:
    """One generation as a storyboard frame."""
    files = _shown_files(item["outputs"])
    return {
        "job_id": item["job_id"],
        "workflow_id": item["workflow_id"],
        "prompt": item["prompt"],
        "seed": item["seed"],
        "created_at": item["created_at"],
        "files": files,
        "files_missing": sum(1 for o in item["outputs"] if isinstance(o, dict) and o.get("exists") is False),
    }


def _cover(project_id: int) -> dict | None:
    """The first picture made in the project, for its card."""
    for item in _prj.get(project_id, limit=50, oldest_first=True).get("items", []):
        for file in _shown_files(item["outputs"]):
            if file["kind"] == "image":
                return file
    return None


async def projects_list(_request: Request) -> JSONResponse:
    result = _prj.list_projects()
    for project in result["projects"]:
        project["cover"] = _cover(project["id"])
    return JSONResponse(result)


async def projects_create(request: Request) -> JSONResponse:
    body = await _body(request)
    return JSONResponse(_prj.create(str(body.get("name") or ""), str(body.get("description") or "")))


async def projects_unfiled(_request: Request) -> JSONResponse:
    result = _prj.unfiled()
    return JSONResponse({"ok": True, "frames": [_frame(i) for i in result["items"]]})


async def project_get(request: Request) -> JSONResponse:
    result = _prj.get(request.path_params["ref"], limit=500, oldest_first=True)
    if not result["ok"]:
        return JSONResponse(result)
    return JSONResponse({"ok": True, "project": result["project"], "frames": [_frame(i) for i in result["items"]]})


async def project_update(request: Request) -> JSONResponse:
    body = await _body(request)
    name = body.get("name")
    description = body.get("description")
    return JSONResponse(
        _prj.update(
            request.path_params["ref"],
            name=str(name) if name is not None else None,
            description=str(description) if description is not None else None,
        )
    )


async def project_delete(request: Request) -> JSONResponse:
    return JSONResponse(_prj.delete(request.path_params["ref"]))


async def project_add(request: Request) -> JSONResponse:
    job_id = str((await _body(request)).get("job_id") or "")
    return JSONResponse(_prj.assign(job_id, request.path_params["ref"]))


async def project_remove(request: Request) -> JSONResponse:
    """Take a generation out of its project. It stays in the library and its files stay on disk."""
    job_id = str((await _body(request)).get("job_id") or "")
    return JSONResponse(_prj.assign(job_id, None))


ROUTES = [
    Route("/api/projects", endpoint=projects_list),
    Route("/api/projects", endpoint=projects_create, methods=["POST"]),
    Route("/api/projects/unfiled", endpoint=projects_unfiled),
    Route("/api/projects/{ref}", endpoint=project_get),
    Route("/api/projects/{ref}/update", endpoint=project_update, methods=["POST"]),
    Route("/api/projects/{ref}/delete", endpoint=project_delete, methods=["POST"]),
    Route("/api/projects/{ref}/add", endpoint=project_add, methods=["POST"]),
    Route("/api/projects/{ref}/remove", endpoint=project_remove, methods=["POST"]),
]
