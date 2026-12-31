"""comfyops-mcp - FastMCP server for local generative AI via ComfyUI."""

import logging
import os
import time as _time

from fastmcp import FastMCP

from comfyops_mcp.comfyui_manager import get_health_cached as _get_comfyui_health_cached

logger = logging.getLogger(__name__)

_START_TIME = _time.time()

mcp = FastMCP(
    "comfyops-mcp",
    instructions="Local generative AI engine - image, video, upscale, inpaint via ComfyUI",
    version="0.6.0",
)


def _error_response(error: str, error_type: str = "general", **kwargs) -> dict:
    logger.exception("Tool error: %s [%s]", error, error_type)
    return {"success": False, "error": error, "error_type": error_type, **kwargs}


def register_tools():
    from comfyops_mcp.tools.agentic import register_tools as reg_agentic
    from comfyops_mcp.tools.comics import register_tools as reg_comics
    from comfyops_mcp.tools.generate import register_tools as reg_gen
    from comfyops_mcp.tools.jobs_tool import register_tools as reg_jobs
    from comfyops_mcp.tools.library import register_tools as reg_lib
    from comfyops_mcp.tools.models_tool import register_tools as reg_models
    from comfyops_mcp.tools.nodes_tool import register_tools as reg_nodes
    from comfyops_mcp.tools.prefab.cards import register_prefab_cards
    from comfyops_mcp.tools.projects_tool import register_tools as reg_projects
    from comfyops_mcp.tools.server_tool import register_tools as reg_server
    from comfyops_mcp.tools.studio import register_tools as reg_studio
    from comfyops_mcp.tools.workflows import register_tools as reg_wf

    reg_gen(mcp)
    reg_wf(mcp)
    reg_models(mcp)
    reg_nodes(mcp)
    reg_lib(mcp)
    reg_agentic(mcp)
    reg_comics(mcp)
    reg_jobs(mcp)
    reg_server(mcp)
    reg_projects(mcp)
    reg_studio(mcp)
    register_prefab_cards(mcp)


async def _tool_names() -> list[str]:
    return [t.name for t in await mcp.list_tools()]


def main():
    import sys

    argv = sys.argv[1:]
    port = os.environ.get("MCP_PORT") or os.environ.get("PORT")
    if "--port" in argv:
        port = argv[argv.index("--port") + 1]
    register_tools()
    # Fleet launcher (module-serve) passes --serve; --http is an alias.
    # Explicit flags win, env (MCP_PORT/PORT) still works, otherwise stdio.
    # An explicit stdio request (Claude Desktop bundle) beats a stray PORT in the environment.
    stdio = "--stdio" in argv or os.environ.get("MCP_TRANSPORT", "").lower() == "stdio"
    if not stdio and ("--serve" in argv or "--http" in argv or port):
        _run_http(port or 11087)
    else:
        mcp.run()


def _run_http(port: int):
    import uvicorn
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.middleware.cors import CORSMiddleware
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from starlette.routing import Mount, Route

    host = os.environ.get("MCP_HOST", "127.0.0.1")

    async def health(request: Request) -> JSONResponse:
        # Cached, never blocks: a dead ComfyUI takes ~2 s to refuse the
        # connect, which exceeds the fleet launcher's 2 s probe timeout.
        comfy = await _get_comfyui_health_cached()
        return JSONResponse(
            {
                "status": "ok",
                "server": "comfyops-mcp",
                "version": "0.6.0",
                "uptime_seconds": int(_time.time() - _START_TIME),
                "tool_count": len(await _tool_names()),
                "providers": {"comfyui": comfy},
            }
        )

    async def diagnostics(request: Request) -> JSONResponse:
        await _get_comfyui_health_cached()
        tool_names = [{"name": name} for name in await _tool_names()]
        return JSONResponse(
            {
                "status": "ok",
                "server": "comfyops-mcp",
                "version": "0.6.0",
                "uptime_seconds": int(_time.time() - _START_TIME),
                "tool_count": len(tool_names),
                "tools": tool_names,
                "system": {"windows": True},
                "errors": [],
            }
        )

    from comfyops_mcp import rest_api as _rest
    from comfyops_mcp import rest_server as _rest_srv
    from comfyops_mcp.rest_colorize import ROUTES as _colorize_routes
    from comfyops_mcp.rest_immich import ROUTES as _immich_routes
    from comfyops_mcp.rest_import import ROUTES as _import_routes
    from comfyops_mcp.rest_projects import ROUTES as _project_routes
    from comfyops_mcp.rest_studio import ROUTES as _studio_routes

    app = Starlette(
        routes=[
            Route("/api/health", endpoint=health),
            Route("/api/v1/diagnostics", endpoint=diagnostics),
            Route("/api/v1/request-log", endpoint=_rest_srv.api_request_log),
            Route("/api/comfyui/health", endpoint=_rest.api_comfyui_health),
            Route("/api/comfyui/ensure", endpoint=_rest.api_comfyui_ensure, methods=["POST"]),
            Route("/api/comfyui/status", endpoint=_rest_srv.api_comfyui_status),
            Route("/api/comfyui/start", endpoint=_rest_srv.api_comfyui_start, methods=["POST"]),
            Route("/api/comfyui/stop", endpoint=_rest_srv.api_comfyui_stop, methods=["POST"]),
            Route("/api/comfyui/restart", endpoint=_rest_srv.api_comfyui_restart, methods=["POST"]),
            Route("/api/comfyui/install", endpoint=_rest_srv.api_comfyui_install, methods=["POST"]),
            Route("/api/workflows", endpoint=_rest.api_workflows_list),
            Route("/api/workflows/validate", endpoint=_rest.api_workflows_validate, methods=["POST"]),
            Route("/api/workflows/{workflow_id}", endpoint=_rest.api_workflows_get),
            Route("/api/models", endpoint=_rest.api_models_list),
            Route("/api/vram", endpoint=_rest.api_vram),
            Route("/api/generate", endpoint=_rest.api_generate, methods=["POST"]),
            Route("/api/gallery/recent", endpoint=_rest.api_gallery_recent),
            Route("/api/gallery", endpoint=_rest.api_gallery_list),
            Route("/api/gallery/delete", endpoint=_rest.api_gallery_delete, methods=["POST"]),
            Route("/api/gallery/export", endpoint=_rest.api_gallery_export),
            Route("/api/gallery/{prompt_id}/related", endpoint=_rest.api_gallery_related),
            Route("/api/output/{path:path}", endpoint=_rest.api_output_file),
            Route("/api/prompt/templates", endpoint=_rest.api_prompt_templates),
            Route("/api/prompt/enhance", endpoint=_rest.api_prompt_enhance, methods=["POST"]),
            Route("/api/nodes/status", endpoint=_rest.api_nodes_status),
            Route("/api/nodes/install", endpoint=_rest.api_nodes_install, methods=["POST"]),
            Route("/api/nodes/ensure", endpoint=_rest.api_nodes_ensure, methods=["POST"]),
            *_studio_routes,
            *_project_routes,
            *_import_routes,
            *_colorize_routes,
            *_immich_routes,
            Route("/health", endpoint=health),
            Mount("/", app=mcp.http_app()),
        ],
        middleware=[
            Middleware(_rest_srv.RequestLogMiddleware),
            Middleware(
                CORSMiddleware,
                allow_origins=[
                    f"http://127.0.0.1:{port}",
                    f"http://localhost:{port}",
                    "http://127.0.0.1:11088",
                    "http://localhost:11088",
                    "http://tauri.localhost",
                    "https://tauri.localhost",
                    "tauri://localhost",
                ],
                allow_credentials=True,
                allow_methods=["*"],
                allow_headers=["*"],
            ),
        ],
    )

    uvicorn.run(app, host=host, port=int(port), log_level="info")


if __name__ == "__main__":
    main()
