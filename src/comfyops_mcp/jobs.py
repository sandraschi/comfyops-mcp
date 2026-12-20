"""Jobs on ComfyUI's queue: status, live progress, cancel, list.

A job id is ComfyUI's prompt id. Status comes from ComfyUI's own /api/jobs
routes, so it survives a restart of this server. Progress does not: ComfyUI
only pushes it over a websocket to the client that queued the job, so one
listener runs for the life of this process and keeps the latest step per job.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

import httpx

from comfyops_mcp import comfyui_manager as mgr
from comfyops_mcp import config as _cfg

logger = logging.getLogger(__name__)

CLIENT_ID = uuid.uuid4().hex
TERMINAL = ("completed", "failed", "cancelled")

_progress: dict[str, dict] = {}
_pending_records: dict[str, dict] = {}
_watcher: asyncio.Task | None = None
_connected: asyncio.Event | None = None


def track(job_id: str, node_count: int, record: dict | None = None) -> None:
    """Remember a job this process queued: node count for progress, library row for when it ends."""
    _progress[job_id] = {"nodes_total": node_count, "seen": set()}
    if record:
        _pending_records[job_id] = record


def settled(job_id: str) -> dict | None:
    """Forget a job that has ended. Returns its library row if it was still owed."""
    _progress.pop(job_id, None)
    return _pending_records.pop(job_id, None)


def on_event(event: dict) -> None:
    """Fold one ComfyUI websocket event into the progress table."""
    data = event.get("data") or {}
    job_id = data.get("prompt_id")
    kind = event.get("type")
    if not job_id or not isinstance(data, dict):
        return
    if kind in ("execution_success", "execution_error", "execution_interrupted"):
        _progress.pop(job_id, None)
        return
    if kind == "executing" and data.get("node") is None:
        _progress.pop(job_id, None)
        return
    state = _progress.setdefault(job_id, {"nodes_total": 0, "seen": set()})
    if kind == "execution_cached":
        state["seen"].update(str(n) for n in data.get("nodes") or [])
    elif kind == "executing":
        state["seen"].add(str(data["node"]))
        state["node"] = str(data["node"])
        state.pop("step", None)
        state.pop("steps", None)
    elif kind == "progress":
        state["node"] = str(data.get("node"))
        state["seen"].add(state["node"])
        state["step"], state["steps"] = data.get("value"), data.get("max")


def progress_of(job_id: str) -> dict | None:
    """Latest known progress of a running job, or None when this process has not seen any."""
    state = _progress.get(job_id)
    if not state or not state["seen"]:
        return None
    out = {"nodes_started": len(state["seen"]), "node": state.get("node")}
    if state["nodes_total"]:
        out["nodes_total"] = state["nodes_total"]
    if state.get("steps"):
        out.update(step=state["step"], steps=state["steps"])
    return out


async def _watch() -> None:
    import websockets

    base = _cfg.COMFYUI_URL.rstrip("/").replace("http://", "ws://").replace("https://", "wss://")
    while True:
        try:
            async with websockets.connect(f"{base}/ws?clientId={CLIENT_ID}", max_size=None) as ws:
                _connected.set()
                async for raw in ws:
                    if isinstance(raw, str):
                        try:
                            on_event(json.loads(raw))
                        except (json.JSONDecodeError, KeyError, TypeError):
                            continue
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("ComfyUI progress socket closed: %s", exc)
        _connected.clear()
        await asyncio.sleep(2)


async def ensure_watcher(timeout: float = 2.0) -> bool:
    """Start the progress listener if needed. False when it could not connect in time."""
    global _watcher, _connected
    if _watcher is None or _watcher.done():
        _connected = asyncio.Event()
        _watcher = asyncio.create_task(_watch())
    try:
        await asyncio.wait_for(_connected.wait(), timeout)
        return True
    except TimeoutError:
        return False


async def stop_watcher() -> None:
    global _watcher
    if _watcher is not None:
        _watcher.cancel()
        _watcher = None


def _error_text(error: dict | None) -> str:
    if not error:
        return "Generation failed."
    where = f"{error.get('node_type', '?')} (node {error.get('node_id', '?')})"
    return f"{where}: {error.get('exception_message', '').strip() or error.get('exception_type', 'error')}"


def _summary(job: dict) -> dict:
    out = {"job_id": job.get("id"), "status": job.get("status")}
    start, end = job.get("execution_start_time"), job.get("execution_end_time")
    if start and end:
        out["seconds"] = round((end - start) / 1000, 1)
    if job.get("status") == "failed":
        out["error"] = _error_text(job.get("execution_error"))
    return out


async def get_job(job_id: str) -> dict:
    """One job: status, outputs with file paths when finished, progress while running."""
    try:
        r = await mgr.get_client().get(f"/api/jobs/{job_id}", timeout=30)
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"ComfyUI unreachable: {exc}", "error_type": "connection"}
    if r.status_code == 404:
        return {
            "ok": False,
            "error": f"Job '{job_id}' is not on ComfyUI's queue or history.",
            "error_type": "not_found",
        }
    if r.status_code != 200:
        return {"ok": False, "error": f"ComfyUI returned HTTP {r.status_code}.", "error_type": "comfyui"}
    job = r.json()
    out = {"ok": True, **_summary(job)}
    if out["status"] in TERMINAL:
        out["outputs"] = mgr._gather_outputs(job.get("outputs") or {})
        record = settled(job_id)
        if record and out["status"] == "completed":
            from comfyops_mcp.tools.library import record_generation

            record_generation(prompt_id=job_id, outputs=out["outputs"], **record)
    elif out["status"] == "in_progress":
        progress = progress_of(job_id)
        if progress:
            out["progress"] = progress
    return out


async def cancel_job(job_id: str) -> dict:
    """Stop a running job or remove a waiting one. `cancelled` is False when it had already ended."""
    try:
        r = await mgr.get_client().post(f"/api/jobs/{job_id}/cancel", timeout=30)
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"ComfyUI unreachable: {exc}", "error_type": "connection"}
    if r.status_code != 200:
        return {"ok": False, "error": f"ComfyUI returned HTTP {r.status_code}: {r.text[:200]}", "error_type": "comfyui"}
    cancelled = bool(r.json().get("cancelled"))
    if cancelled:
        _pending_records.pop(job_id, None)
    return {"ok": True, "job_id": job_id, "cancelled": cancelled}


async def list_jobs(status: str | None = None, limit: int = 20) -> dict:
    """Newest jobs first. `status` filters: pending, in_progress, completed, failed, cancelled."""
    params: dict = {"limit": limit}
    if status:
        params["status"] = status
    try:
        r = await mgr.get_client().get("/api/jobs", params=params, timeout=30)
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"ComfyUI unreachable: {exc}", "error_type": "connection"}
    if r.status_code != 200:
        return {"ok": False, "error": f"ComfyUI returned HTTP {r.status_code}: {r.text[:200]}", "error_type": "comfyui"}
    body = r.json()
    return {
        "ok": True,
        "jobs": [_summary(j) for j in body.get("jobs", [])],
        "total": (body.get("pagination") or {}).get("total", len(body.get("jobs", []))),
    }


async def wait_for_job(job_id: str, timeout: float) -> dict:
    """Poll until the job ends or `timeout` seconds pass; the job keeps running either way."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        job = await get_job(job_id)
        if job.get("error_type") == "not_found" or job.get("status") in TERMINAL:
            return job
        if loop.time() >= deadline:
            return {**job, "job_id": job_id, "timed_out": True}
        await asyncio.sleep(1)
