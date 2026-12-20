"""REST bridge for comfyops webapp - mirrors MCP tool behavior."""

from __future__ import annotations

import json
import logging
import random
import sqlite3
from pathlib import Path

import httpx
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from comfyops_mcp import config as _cfg
from comfyops_mcp.comfyui_manager import (
    check_health,
    check_vram,
    ensure_comfyui_running,
    get_object_info,
    get_workflow_depot,
    list_models,
    queue_prompt,
    upload_image,
    wait_for_result,
)
from comfyops_mcp.manager_install import (
    ensure_workflow_nodes,
    fetch_manager_catalog,
    install_git_url,
    install_packages,
    manager_status,
)
from comfyops_mcp.tools.generate import _MODEL_VRAM_MAP, resolve_workflow, to_prompt
from comfyops_mcp.tools.library import record_generation
from comfyops_mcp.workflow_utils import normalize_for_prompt, parse_workflow_json, validate_node_types

logger = logging.getLogger(__name__)


def _library_db() -> Path:
    return Path(_cfg.DATA_DIR) / "library.sqlite3"


def _library_recent(limit: int = 20) -> list[dict]:
    dbp = _library_db()
    if not dbp.exists():
        return []
    with sqlite3.connect(str(dbp)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT prompt_id, workflow_id, prompt, seed, model, outputs, created_at "
            "FROM generations ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    items = []
    for r in rows:
        try:
            outputs = json.loads(r["outputs"] or "[]")
        except json.JSONDecodeError:
            outputs = []
        items.append(
            {
                "prompt_id": r["prompt_id"],
                "prompt": r["prompt"],
                "seed": r["seed"],
                "workflow_id": r["workflow_id"],
                "model": r["model"],
                "date": r["created_at"],
                "outputs": outputs,
            }
        )
    return items


_PROMPT_TEMPLATES: list[dict] = [
    {
        "category": "photo",
        "label": "Cinematic portrait",
        "prompt": "cinematic portrait of a weathered sailor, dramatic rim lighting, shallow depth of field, 85mm, film grain",
    },
    {
        "category": "photo",
        "label": "Golden hour landscape",
        "prompt": "breathtaking golden hour landscape, rolling hills with morning mist, god rays through clouds, ultra detailed, 8k",
    },
    {
        "category": "photo",
        "label": "Macro nature",
        "prompt": "extreme macro photograph of a dew-covered spider web, sparkling water droplets, bokeh background, high detail",
    },
    {
        "category": "photo",
        "label": "Street photography",
        "prompt": "moody street photography in a rainy Tokyo alley, neon reflections on wet asphalt, candid moment, cinematic color grade",
    },
    {
        "category": "fantasy",
        "label": "Epic fantasy scene",
        "prompt": "epic fantasy scene, ancient ruined citadel on a floating island, dragons circling, volumetric clouds, painterly detail",
    },
    {
        "category": "fantasy",
        "label": "Sci-fi starship",
        "prompt": "interior of a massive sci-fi starship hangar, engineers at work, holographic displays, industrial lighting, concept art",
    },
    {
        "category": "fantasy",
        "label": "Cybernetic character",
        "prompt": "cybernetic assassin character design, chrome and carbon fiber armor, glowing teal accents, full body, concept art sheet",
    },
    {
        "category": "fantasy",
        "label": "Mythical creature",
        "prompt": "white phoenix spreading its wings over a frozen lake at dawn, ice crystals in the air, majestic, hyper detailed",
    },
    {
        "category": "anime",
        "label": "Anime heroine",
        "prompt": "anime heroine with silver hair and crimson eyes, dynamic pose, detailed eyes, vibrant colors, high quality 2D illustration",
    },
    {
        "category": "anime",
        "label": "Studio Ghibli style",
        "prompt": "whimsical ghibli-style village, curious children exploring a forest shrine, soft watercolor palette, warm sunlight",
    },
    {
        "category": "anime",
        "label": "Cyberpunk anime city",
        "prompt": "cyberpunk anime city street at night, holographic billboards, flying cars, rain, neon purple and cyan, detailed background",
    },
    {
        "category": "product",
        "label": "Product hero shot",
        "prompt": "premium product photography of a matte black mechanical keyboard, dramatic studio lighting, floating keys, clean gradient background",
    },
    {
        "category": "product",
        "label": "Food advertising",
        "prompt": "appetizing gourmet burger commercial shot, melted cheese pull, steam rising, warm studio light, shallow depth of field",
    },
    {
        "category": "video",
        "label": "Drone landscape pan",
        "prompt": "aerial drone shot slowly panning over a fjord, sheer cliffs, turquoise water, birds below, smooth camera movement",
    },
    {
        "category": "video",
        "label": "Character walk cycle",
        "prompt": "character walking through a busy market street, camera tracking alongside, natural motion, cinematic lighting, 24fps",
    },
    {
        "category": "video",
        "label": "Nature macro motion",
        "prompt": "time-lapse of a blooming flower, petals opening in slow motion, dew drops, dark background, ultra smooth",
    },
]


async def api_comfyui_health(_request: Request) -> JSONResponse:
    health = await check_health()
    if not health.get("ok"):
        return JSONResponse(
            {
                "ok": False,
                "error": health.get("error"),
                "message": health.get("error"),
            }
        )
    vram_total = (health.get("vram_total", 0) or 0) / (1024**3)
    vram_free = (health.get("vram_free", 0) or 0) / (1024**3)
    devices = health.get("cuda_devices") or []
    return JSONResponse(
        {
            "ok": True,
            "comfyui_version": health.get("comfyui_version", "unknown"),
            "cuda_devices": len(devices),
            "vram_total_gb": round(vram_total, 1),
            "vram_free_gb": round(vram_free, 1),
            "message": (
                f"ComfyUI {health.get('comfyui_version', '?')} - {round(vram_free, 1)}/{round(vram_total, 1)} GB VRAM."
            ),
        }
    )


async def api_comfyui_ensure(request: Request) -> JSONResponse:
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    timeout = int(body.get("timeout_seconds", 120))
    result = await ensure_comfyui_running(timeout=timeout)
    return JSONResponse(result, status_code=200 if result.get("ok") else 503)


async def api_workflows_list(_request: Request) -> JSONResponse:
    depot = get_workflow_depot()
    return JSONResponse({"success": True, "workflows": depot, "message": f"{len(depot)} workflows."})


async def api_workflows_get(request: Request) -> JSONResponse:
    workflow_id = request.path_params["workflow_id"]
    wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
    if not wf_path.exists():
        return JSONResponse({"success": False, "error": f"Workflow '{workflow_id}' not found."}, status_code=404)
    workflow = json.loads(wf_path.read_text(encoding="utf-8"))
    meta = workflow.get("_meta", {})
    sidecar = wf_path.with_suffix(".md")
    docs = sidecar.read_text(encoding="utf-8") if sidecar.exists() else ""
    return JSONResponse(
        {
            "success": True,
            "workflow": {
                "id": workflow_id,
                "name": meta.get("name", workflow_id),
                "description": meta.get("description", ""),
                "model_type": meta.get("model_type", "image"),
                "params": meta.get("params", {}),
                "docs": docs,
                "node_count": len([k for k in workflow if not k.startswith("_")]),
            },
        }
    )


async def api_workflows_validate(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"success": False, "error": "Invalid JSON body."}, status_code=400)

    workflow_id = body.get("workflow_id")
    raw = body.get("workflow_json")
    if workflow_id and not raw:
        wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
        if not wf_path.exists():
            return JSONResponse({"success": False, "error": "workflow not found."}, status_code=404)
        workflow = json.loads(wf_path.read_text(encoding="utf-8"))
    elif raw:
        workflow = parse_workflow_json(raw)
    else:
        return JSONResponse({"success": False, "error": "workflow_id or workflow_json required."}, status_code=400)

    info = await get_object_info()
    if not info.get("ok"):
        api_wf = normalize_for_prompt(workflow)
        return JSONResponse(
            {
                "success": True,
                "valid": True,
                "node_count": len(api_wf),
                "comfyui_reachable": False,
                "message": f"{len(api_wf)} nodes (ComfyUI offline - custom node check skipped).",
            }
        )

    report = validate_node_types(workflow, info["object_info"])
    return JSONResponse({"success": True, "comfyui_reachable": True, **report})


async def api_models_list(_request: Request) -> JSONResponse:
    models = await list_models()
    total_gb = sum(m["size_mb"] for m in models) / 1024
    return JSONResponse(
        {
            "success": True,
            "models": models,
            "count": len(models),
            "total_size_gb": round(total_gb, 1),
            "message": f"{len(models)} model files ({total_gb:.1f} GB).",
        }
    )


async def api_vram(request: Request) -> JSONResponse:
    model_vram_gb = float(request.query_params.get("model_vram_gb", "4.0"))
    result = await check_vram(model_vram_gb)
    status = 200 if result.get("ok") else 503
    return JSONResponse(result, status_code=status)


async def api_generate(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"success": False, "error": "Invalid JSON."}, status_code=400)

    workflow_id = body.get("workflow_id", "")
    prompt = body.get("prompt", "")
    seed = body.get("seed")
    size = body.get("size")
    negative_prompt = body.get("negative_prompt")
    image_input = body.get("image_input")
    ensure = body.get("ensure_comfyui", True)
    auto_install_nodes = body.get("auto_install_nodes")

    if not workflow_id:
        return JSONResponse({"success": False, "error": "workflow_id required."}, status_code=400)

    comfyui_version = None
    if ensure:
        boot = await ensure_comfyui_running()
        if not boot.get("ok"):
            return JSONResponse(
                {
                    "success": False,
                    "error": boot.get("error", "ComfyUI not running"),
                    "error_type": "connection",
                },
                status_code=503,
            )
        comfyui_version = boot.get("comfyui_version")

    found = resolve_workflow(workflow_id, comfyui_version)
    if not found["ok"]:
        status = 404 if found.get("error_type") == "not_found" else 409
        return JSONResponse({"success": False, **{k: v for k, v in found.items() if k != "ok"}}, status_code=status)
    workflow, is_template = found["workflow"], found["is_template"]

    if not is_template:
        vram = await check_vram(_MODEL_VRAM_MAP.get(workflow_id, 6.0))
        if not vram.get("ok"):
            return JSONResponse(
                {
                    "success": False,
                    "error": vram.get("error"),
                    "error_type": "vram",
                },
                status_code=503,
            )

    if image_input:
        uploaded = await upload_image(image_input)
        if not uploaded["ok"]:
            return JSONResponse(
                {"success": False, "error": uploaded["error"], "error_type": "image_input"}, status_code=400
            )
        image_input = uploaded["name"]

    seed_val = int(seed) if seed is not None else random.randint(0, 2**32 - 1)
    params = (prompt, seed_val, size, negative_prompt, image_input)

    info = await get_object_info()
    if is_template and not info.get("ok"):
        return JSONResponse({"success": False, "error": info.get("error"), "error_type": "connection"}, status_code=503)
    api_wf, _applied = to_prompt(workflow, is_template, info.get("object_info") if info.get("ok") else None, *params)

    if info.get("ok"):
        node_check = await ensure_workflow_nodes(api_wf if is_template else workflow, auto_install=auto_install_nodes)
        if not node_check.get("valid"):
            return JSONResponse(
                {
                    "success": False,
                    "error": node_check.get("error") or node_check.get("message"),
                    "error_type": "missing_nodes",
                    "missing_types": node_check.get("still_missing") or node_check.get("missing_types", []),
                    "installed": node_check.get("installed", []),
                    "unmapped_types": node_check.get("unmapped_types", []),
                },
                status_code=422,
            )
        if node_check.get("installed"):
            info = await get_object_info()
            api_wf, _applied = to_prompt(
                workflow, is_template, info.get("object_info") if info.get("ok") else None, *params
            )

    result = await queue_prompt(api_wf)
    if not result.get("ok"):
        return JSONResponse(
            {
                "success": False,
                "error": result.get("error"),
                "error_type": "comfyui",
            },
            status_code=502,
        )

    prompt_id = result["prompt_id"]
    generation = await wait_for_result(prompt_id, _cfg.GENERATION_TIMEOUT)
    if not generation.get("ok"):
        return JSONResponse(
            {
                "success": False,
                "error": generation.get("error"),
                "error_type": "generation",
                "prompt_id": prompt_id,
            },
            status_code=502,
        )

    outputs = generation.get("outputs", [])
    record_generation(
        prompt_id=prompt_id,
        workflow_id=workflow_id,
        prompt_text=prompt,
        seed=seed_val,
        model=workflow_id,
        outputs=outputs,
    )
    return JSONResponse(
        {
            "success": True,
            "prompt_id": prompt_id,
            "outputs": outputs,
            "seed": seed_val,
            "message": f"Generated {len(outputs)} file(s) with seed {seed_val}.",
        }
    )


async def api_gallery_recent(request: Request) -> JSONResponse:
    limit = int(request.query_params.get("limit", "20"))
    items = _library_recent(limit)
    return JSONResponse({"success": True, "items": items})


def _row_to_item(r) -> dict:
    try:
        outputs = json.loads(r["outputs"] or "[]")
    except json.JSONDecodeError:
        outputs = []
    return {
        "prompt_id": r["prompt_id"],
        "workflow_id": r["workflow_id"],
        "prompt": r["prompt"],
        "seed": r["seed"],
        "model": r["model"],
        "outputs": outputs,
        "date": r["created_at"],
    }


def _library_query(
    *,
    limit: int = 20,
    offset: int = 0,
    workflow_id: str = "",
    model: str = "",
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    sort: str = "date_desc",
) -> tuple[list[dict], int]:
    """Filtered, sorted, paginated gallery query. Returns (items, total)."""
    dbp = _library_db()
    if not dbp.exists():
        return [], 0
    where: list[str] = []
    params: list = []
    if workflow_id:
        where.append("workflow_id = ?")
        params.append(workflow_id)
    if model:
        where.append("model = ?")
        params.append(model)
    if q:
        where.append("(prompt LIKE ? OR workflow_id LIKE ? OR model LIKE ?)")
        params += [f"%{q}%"] * 3
    if date_from:
        where.append("created_at >= ?")
        params.append(date_from if "T" in date_from else f"{date_from}T00:00:00")
    if date_to:
        where.append("created_at <= ?")
        params.append(date_to if "T" in date_to else f"{date_to}T23:59:59")
    wsql = f"WHERE {' AND '.join(where)}" if where else ""
    order = {
        "date_desc": "created_at DESC, id DESC",
        "date_asc": "created_at ASC, id ASC",
        "prompt": "prompt ASC, created_at DESC",
        "seed": "seed ASC, created_at DESC",
        "workflow": "workflow_id ASC, created_at DESC",
        "model": "model ASC, created_at DESC",
    }.get(sort, "created_at DESC, id DESC")
    with sqlite3.connect(str(dbp)) as conn:
        conn.row_factory = sqlite3.Row
        total = conn.execute(f"SELECT COUNT(*) AS c FROM generations {wsql}", params).fetchone()["c"]
        rows = conn.execute(
            f"SELECT prompt_id, workflow_id, prompt, seed, model, outputs, created_at "
            f"FROM generations {wsql} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return [_row_to_item(r) for r in rows], total


async def api_gallery_list(request: Request) -> JSONResponse:
    qp = request.query_params
    try:
        limit = min(max(int(qp.get("limit", "20")), 1), 200)
        offset = max(int(qp.get("offset", "0")), 0)
    except ValueError:
        return JSONResponse({"success": False, "error": "limit/offset must be integers."}, status_code=400)
    items, total = _library_query(
        limit=limit,
        offset=offset,
        workflow_id=qp.get("workflow_id", ""),
        model=qp.get("model", ""),
        q=qp.get("q", ""),
        date_from=qp.get("date_from", ""),
        date_to=qp.get("date_to", ""),
        sort=qp.get("sort", "date_desc"),
    )
    return JSONResponse(
        {
            "success": True,
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(items) < total,
        }
    )


async def api_gallery_delete(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"success": False, "error": "Invalid JSON body."}, status_code=400)
    ids = body.get("prompt_ids") or []
    if not isinstance(ids, list) or not ids:
        return JSONResponse({"success": False, "error": "prompt_ids required (non-empty list)."}, status_code=400)
    dbp = _library_db()
    deleted = 0
    if dbp.exists():
        with sqlite3.connect(str(dbp)) as conn:
            for pid in ids[:200]:
                deleted += conn.execute("DELETE FROM generations WHERE prompt_id = ?", (pid,)).rowcount
    return JSONResponse(
        {
            "success": True,
            "deleted": deleted,
            "message": f"Deleted {deleted} generation record(s). Output files on disk are kept.",
        }
    )


async def api_gallery_export(request: Request) -> JSONResponse | Response:
    qp = request.query_params
    fmt = qp.get("format", "json").lower()
    items, _ = _library_query(
        limit=200,
        offset=0,
        workflow_id=qp.get("workflow_id", ""),
        model=qp.get("model", ""),
        q=qp.get("q", ""),
        date_from=qp.get("date_from", ""),
        date_to=qp.get("date_to", ""),
        sort=qp.get("sort", "date_desc"),
    )
    if fmt == "csv":
        import csv
        import io

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["prompt_id", "workflow_id", "prompt", "seed", "model", "created_at", "outputs"])
        for it in items:
            writer.writerow(
                [
                    it["prompt_id"],
                    it["workflow_id"],
                    it["prompt"],
                    it["seed"],
                    it["model"],
                    it["date"],
                    ";".join(o.get("filename", "") for o in it["outputs"]),
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="gallery.csv"'},
        )
    return JSONResponse({"success": True, "items": items, "total": len(items)})


async def api_gallery_related(request: Request) -> JSONResponse:
    pid = request.path_params.get("prompt_id", "")
    dbp = _library_db()
    if not dbp.exists():
        return JSONResponse({"success": False, "error": "Library empty."}, status_code=404)
    with sqlite3.connect(str(dbp)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT prompt_id, workflow_id, prompt, seed, model, outputs, created_at "
            "FROM generations WHERE prompt_id = ?",
            (pid,),
        ).fetchone()
        if row is None:
            return JSONResponse({"success": False, "error": "Generation not found."}, status_code=404)
        base = _row_to_item(row)
        rel_rows = conn.execute(
            "SELECT prompt_id, workflow_id, prompt, seed, model, outputs, created_at "
            "FROM generations "
            "WHERE (workflow_id = ? OR model = ?) AND prompt_id != ? "
            "ORDER BY created_at DESC LIMIT 24",
            (base["workflow_id"], base["model"], pid),
        ).fetchall()
    items = [_row_to_item(r) for r in rel_rows]
    return JSONResponse(
        {
            "success": True,
            "base": base,
            "crossconnects": {
                "workflow": base["workflow_id"],
                "model": base["model"],
                "same_workflow_count": sum(1 for i in items if i["workflow_id"] == base["workflow_id"]),
                "same_model_count": sum(1 for i in items if i["model"] == base["model"]),
            },
            "items": items,
            "count": len(items),
        }
    )


async def api_output_file(request: Request) -> FileResponse | JSONResponse:
    """Serve a generation output file from ComfyUI's output directory."""
    rel = request.path_params.get("path", "")
    if not rel:
        return JSONResponse({"success": False, "error": "path required."}, status_code=400)

    comfyui_dir = Path(_cfg.COMFYUI_DIR)
    out_root = (comfyui_dir / "output").resolve()
    target = (out_root / rel).resolve()
    if not target.is_relative_to(out_root) or not target.is_file():
        return JSONResponse({"success": False, "error": "File not found."}, status_code=404)
    return FileResponse(target)


async def api_prompt_templates(_request: Request) -> JSONResponse:
    """Return curated prompt templates grouped by category for the Generate page."""
    return JSONResponse({"success": True, "templates": _PROMPT_TEMPLATES, "count": len(_PROMPT_TEMPLATES)})


async def api_prompt_enhance(request: Request) -> JSONResponse:
    """AI-refine a prompt via local Ollama (fallback: return input unchanged)."""
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"success": False, "error": "Invalid JSON."}, status_code=400)

    prompt = (body.get("prompt") or "").strip()
    workflow_id = body.get("workflow_id") or ""
    style = body.get("style") or ""
    if not prompt:
        return JSONResponse({"success": False, "error": "prompt required."}, status_code=400)

    ollama = _cfg.OLLAMA_URL
    system = (
        "You are an expert AI image/video prompt engineer. Rewrite the user's prompt into a "
        "detailed, high-quality generation prompt. Keep it under 120 words, one paragraph, "
        "no commentary, no quotes, no explanation - output only the prompt."
    )
    if style:
        system += f" Incorporate the style/direction: {style}."

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(
                f"{ollama}/api/chat",
                json={
                    "model": _cfg.LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": f"Workflow: {workflow_id}\nPrompt: {prompt}"},
                    ],
                    "stream": False,
                    "keep_alive": 0,
                    "options": {"temperature": 0.7},
                },
            )
            if r.status_code != 200:
                return JSONResponse(
                    {"success": False, "error": f"Ollama HTTP {r.status_code}", "enhanced": prompt}, status_code=502
                )
            data = r.json()
            enhanced = (data.get("message") or {}).get("content", "").strip()
            if not enhanced:
                return JSONResponse(
                    {"success": False, "error": "Empty Ollama response.", "enhanced": prompt}, status_code=502
                )
            return JSONResponse({"success": True, "enhanced": enhanced, "original": prompt, "provider": "ollama"})
    except Exception as e:
        return JSONResponse(
            {"success": False, "error": f"Ollama unreachable: {e}", "enhanced": prompt, "provider": "none"},
            status_code=503,
        )


async def api_nodes_status(_request: Request) -> JSONResponse:
    return JSONResponse({"success": True, **manager_status()})


async def api_nodes_install(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"success": False, "error": "Invalid JSON."}, status_code=400)

    git_url = body.get("git_url")
    packages_raw = body.get("packages") or body.get("package") or ""
    names = (
        packages_raw
        if isinstance(packages_raw, list)
        else [p.strip() for p in str(packages_raw).split(",") if p.strip()]
    )

    if git_url:
        result = await install_git_url(git_url)
    elif names:
        cat = await fetch_manager_catalog()
        result = await install_packages(names, cat.get("packs") or {})
    else:
        return JSONResponse({"success": False, "error": "packages or git_url required."}, status_code=400)

    if not result.get("ok"):
        return JSONResponse({"success": False, **result}, status_code=502)

    from comfyops_mcp.manager_install import restart_comfyui_after_install

    restart = await restart_comfyui_after_install()
    return JSONResponse({"success": True, "install": result, "restart": restart})


async def api_nodes_ensure(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"success": False, "error": "Invalid JSON."}, status_code=400)

    workflow_id = body.get("workflow_id")
    raw = body.get("workflow_json")
    auto_install = body.get("auto_install_nodes")

    if workflow_id:
        wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
        if not wf_path.exists():
            return JSONResponse({"success": False, "error": "workflow not found."}, status_code=404)
        workflow = json.loads(wf_path.read_text(encoding="utf-8"))
    elif raw:
        workflow = parse_workflow_json(raw)
    else:
        return JSONResponse({"success": False, "error": "workflow_id or workflow_json required."}, status_code=400)

    result = await ensure_workflow_nodes(workflow, auto_install=auto_install)
    status = 200 if result.get("valid") else 422
    return JSONResponse({"success": result.get("ok", False), **result}, status_code=status)
