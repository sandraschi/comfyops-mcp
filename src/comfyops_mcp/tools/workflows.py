"""comfy_workflows portmanteau - list, get, validate, register, search, discover."""

import json
import logging
from pathlib import Path
from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import config as _cfg
from comfyops_mcp import official_templates as _tpl
from comfyops_mcp.comfyui_manager import get_workflow_depot
from comfyops_mcp.workflow_utils import is_ui_format

logger = logging.getLogger(__name__)

_COMMUNITY_SOURCES = [
    {"name": "ComfyUI Examples", "url": "https://comfyanonymous.github.io/ComfyUI_examples/", "type": "official"},
    {"name": "CivitAI", "url": "https://civitai.com", "type": "marketplace"},
    {"name": "OpenArt", "url": "https://openart.ai/workflows", "type": "community"},
    {"name": "ComfyUI Registry", "url": "https://registry.comfy.org", "type": "registry"},
    {"name": "r/comfyui", "url": "https://www.reddit.com/r/comfyui/", "type": "community"},
    {"name": "ComfyUI Discord", "url": "https://discord.gg/comfyui", "type": "community"},
]


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": True})
    async def comfy_workflows(
        operation: Annotated[
            Literal["list", "get", "validate", "register", "search", "discover", "templates", "template_get"],
            "Operation to perform.",
        ],
        workflow_id: Annotated[
            str | None, "Workflow ID for get/validate/register, template id for template_get."
        ] = None,
        workflow_json: Annotated[str | None, "JSON string for register."] = None,
        name: Annotated[str | None, "Display name for register."] = None,
        description: Annotated[str | None, "Description for register."] = None,
        query: Annotated[str | None, "Search text for search operation."] = None,
        tags: Annotated[str | None, "Comma-separated tags for search/register."] = None,
        source_url: Annotated[str | None, "Original source URL for register."] = None,
        kind: Annotated[
            Literal["image", "video", "audio", "3d", "llm"] | None, "Media kind filter for templates."
        ] = None,
        include_api: Annotated[bool, "templates: also list templates that call paid partner APIs."] = False,
        limit: Annotated[int, "templates: maximum results."] = 30,
    ) -> dict:
        """Manage workflows: the local depot and the official ComfyUI templates.

        `templates` searches the several hundred official templates that ship with
        ComfyUI (image, video, 3D, audio), most used first. `template_get` shows one
        template with the model files it needs and whether each is installed. Run a
        template with comfy_generate(workflow_id=<template id>).

        ## Return Format
        {"success": bool, "workflows": [...], "workflow": {...}, "templates": [...],
         "template": {...}, "models": [...], "sources": [...], "message": str}

        ## Examples
            comfy_workflows(operation="templates", kind="3d")
            comfy_workflows(operation="templates", query="text to video", kind="video")
            comfy_workflows(operation="template_get", workflow_id="image_flux2_klein_text_to_image")
            comfy_workflows(operation="list")
            comfy_workflows(operation="search", query="flux", tags="video")
            comfy_workflows(operation="discover")
            comfy_workflows(operation="register", workflow_id="my-wf",
                            workflow_json='{"3":{"class_type":"KSampler",...}}',
                            tags="t2i,portrait", source_url="https://civitai.com/...")
        """
        if operation == "discover":
            return {
                "success": True,
                "sources": _COMMUNITY_SOURCES,
                "message": f"{len(_COMMUNITY_SOURCES)} community sources for finding workflows. "
                "Use comfy_workflows/register to add any you find.",
            }

        if operation == "templates":
            if _tpl.templates_dir() is None:
                return {
                    "success": False,
                    "error": "Official templates not found. They ship in ComfyUI's own Python environment.",
                    "error_type": "not_installed",
                    "suggestions": ["Check COMFYOPS_COMFYUI_DIR, or run scripts/install-comfyui.ps1."],
                }
            found = _tpl.search_templates(query, kind, local_only=not include_api, limit=limit)
            return {
                "success": True,
                "templates": found,
                "message": f"{len(found)} official template(s). Details: template_get. Run: comfy_generate.",
            }

        if operation == "template_get":
            entry = _tpl.get_entry(workflow_id or "")
            workflow = _tpl.load_template(workflow_id or "")
            if entry is None or workflow is None:
                return {
                    "success": False,
                    "error": f"Template '{workflow_id}' not found.",
                    "suggestions": ["comfy_workflows(operation='templates', query=...)"],
                }
            models = _tpl.template_models(workflow)
            missing = [m["name"] for m in models if not m["installed"]]
            return {
                "success": True,
                "template": _tpl.summarize(entry),
                "models": models,
                "ready": not missing,
                "message": (
                    "All model files are installed."
                    if not missing
                    else f"{len(missing)} of {len(models)} model file(s) missing. "
                    f"Fetch them with comfy_models(operation='download_template', template='{workflow_id}')."
                ),
            }

        if operation == "list":
            depot = get_workflow_depot()
            return {"success": True, "workflows": depot, "message": f"{len(depot)} workflows in local depot."}

        if operation == "search":
            depot = get_workflow_depot()
            query_lower = (query or "").lower()
            tag_list = [t.strip().lower() for t in (tags or "").split(",") if t.strip()]
            results = []
            for wf in depot:
                name_match = query_lower in wf["name"].lower()
                desc_match = query_lower in wf["description"].lower()
                id_match = query_lower in wf["id"].lower()
                wf_tags = [t.strip().lower() for t in wf.get("params", {}).get("tags", "").split(",")]
                if not query_lower:
                    name_match = desc_match = id_match = True
                tag_match = any(t in wf_tags for t in tag_list) if tag_list else True
                if (name_match or desc_match or id_match) and tag_match:
                    results.append(wf)
            return {
                "success": True,
                "workflows": results,
                "message": f"Found {len(results)} workflows matching '{query or tags}'.",
            }

        if operation == "get":
            if not workflow_id:
                return {"success": False, "error": "workflow_id required."}
            wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
            if not wf_path.exists():
                available = [w["id"] for w in get_workflow_depot()]
                return {
                    "success": False,
                    "error": f"Workflow '{workflow_id}' not found in local depot.",
                    "suggestions": [
                        f"Available locally: {', '.join(available[:10])}",
                        "Try comfy_workflows/discover to find more from the community.",
                    ],
                }
            workflow = json.loads(wf_path.read_text(encoding="utf-8"))
            meta = workflow.get("_meta", {})
            sidecar = wf_path.with_suffix(".md")
            docs = sidecar.read_text(encoding="utf-8") if sidecar.exists() else ""
            return {
                "success": True,
                "workflow": {
                    "id": workflow_id,
                    "name": meta.get("name", workflow_id),
                    "description": meta.get("description", ""),
                    "model_type": meta.get("model_type", "image"),
                    "params": meta.get("params", {}),
                    "tags": meta.get("tags", ""),
                    "source_url": meta.get("source_url", ""),
                    "docs": docs,
                    "node_count": len([k for k in workflow if not k.startswith("_")]),
                },
            }

        if operation == "validate":
            if not workflow_id:
                return {"success": False, "error": "workflow_id required."}
            wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
            if not wf_path.exists():
                return {"success": False, "error": f"Workflow '{workflow_id}' not found."}
            try:
                data = json.loads(wf_path.read_text(encoding="utf-8"))
                nodes = [k for k in data if not k.startswith("_")]
                return {
                    "success": True,
                    "valid": True,
                    "node_count": len(nodes),
                    "message": f"Workflow '{workflow_id}' has {len(nodes)} nodes.",
                }
            except json.JSONDecodeError as e:
                return {"success": False, "error": f"Invalid JSON: {e}"}

        if operation == "register":
            if not workflow_id or not workflow_json:
                return {"success": False, "error": "workflow_id and workflow_json required."}
            try:
                data = json.loads(workflow_json)
            except json.JSONDecodeError as e:
                return {"success": False, "error": f"Invalid JSON: {e}"}
            # A canvas export is stored as it is and converted when it runs:
            # naming its widget values needs the node list of a running ComfyUI.
            meta = data.setdefault("_meta", {})
            if name:
                meta["name"] = name
            if description:
                meta["description"] = description
            if tags:
                meta["tags"] = tags
            if source_url:
                meta["source_url"] = source_url
            wf_path = Path(_cfg.WORKFLOWS_DIR) / f"{workflow_id}.json"
            wf_path.parent.mkdir(parents=True, exist_ok=True)
            wf_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            return {
                "success": True,
                "message": f"Registered workflow '{workflow_id}' in local depot.",
                "workflow_id": workflow_id,
                "node_count": len(data["nodes"] if is_ui_format(data) else [k for k in data if not k.startswith("_")]),
                "suggestions": [
                    "Run comfy_workflows/search to find it in the depot.",
                    "Add a sidecar .md file at workflows/{id}.md for human docs.",
                ],
            }

        return {"success": False, "error": f"Unknown operation: {operation}"}
