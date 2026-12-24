"""REST routes for importing ComfyUI's existing output files into the library.

Every reply is HTTP 200 with `ok`, and `error` plus `error_type` when it is not.
"""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from comfyops_mcp import library_import as _imp


async def import_scan(_request: Request) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_imp.scan))


async def import_run(_request: Request) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(_imp.run))


ROUTES = [
    Route("/api/library/import", endpoint=import_scan),
    Route("/api/library/import", endpoint=import_run, methods=["POST"]),
]
