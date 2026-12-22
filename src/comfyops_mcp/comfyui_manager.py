"""ComfyUI sidecar lifecycle management and API client."""

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import subprocess
import time
from pathlib import Path

import httpx

from comfyops_mcp import config as _cfg

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None
_comfyui_proc: subprocess.Popen | None = None

# Cached health for the /health endpoint. A dead ComfyUI on a filtered port
# takes ~2.0 s to refuse the TCP connect (Windows retries), which used to sit
# on the request path and made /health miss the fleet launcher's 2 s probe
# timeout - start.ps1 then aborted before the frontend (2026-11-04).
_HEALTH_TTL = 10.0
_health_cache: dict | None = None
_health_cached_at: float = 0.0
_health_refreshing = False
_health_task: asyncio.Task | None = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=_cfg.COMFYUI_URL, timeout=30)
    return _client


async def check_health() -> dict:
    """Check if ComfyUI is running and report system stats."""
    try:
        client = get_client()
        r = await client.get("/system_stats", timeout=5)
        if r.status_code != 200:
            return {"ok": False, "error": f"HTTP {r.status_code}"}
        stats = r.json()
        devices = stats.get("system", {}).get("devices") or stats.get("devices") or []
        # v0.27+: VRAM lives on devices[0].vram_free; older builds used system.memory.free
        if devices:
            vram_free = devices[0].get("vram_free", 0)
            vram_total = devices[0].get("vram_total", 0)
        else:
            vram_free = stats.get("system", {}).get("memory", {}).get("free", 0)
            vram_total = stats.get("system", {}).get("memory", {}).get("total", 0)
        return {
            "ok": True,
            "comfyui_version": stats.get("system", {}).get("comfyui_version", "unknown"),
            "cuda_devices": devices,
            "vram_free": vram_free,
            "vram_total": vram_total,
        }
    except httpx.ConnectError as e:
        return {"ok": False, "error": f"ComfyUI not reachable at {_cfg.COMFYUI_URL}: {e}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def _refresh_health() -> None:
    global _health_cache, _health_cached_at, _health_refreshing
    try:
        _health_cache = await check_health()
    except Exception as e:  # never leave the refresher flag stuck
        _health_cache = {"ok": False, "error": str(e)}
    finally:
        _health_cached_at = time.monotonic()
        _health_refreshing = False


async def get_health_cached(ttl: float = _HEALTH_TTL) -> dict:
    """Non-blocking ComfyUI health for /health and /api/v1/diagnostics.

    Returns the last probe result immediately and refreshes it in the
    background when stale, so endpoint latency never depends on ComfyUI
    being up (a dead ComfyUI costs ~2 s to refuse the connect).
    """
    global _health_refreshing, _health_task
    if _health_cache is not None and (time.monotonic() - _health_cached_at) < ttl:
        return _health_cache
    if not _health_refreshing:
        _health_refreshing = True
        _health_task = asyncio.create_task(_refresh_health())
    return _health_cache or {"ok": False, "error": "probing ComfyUI", "pending": True}


async def check_vram(model_vram_gb: float = 4.0) -> dict:
    """Check if sufficient VRAM is available for a job.

    Returns overridden with 'ok' flags. estimate_gb is a crude heuristic -
    actual consumption depends on the model and workflow.
    """
    health = await check_health()
    if not health["ok"]:
        return {"ok": False, "vram_free": 0, "required": model_vram_gb, "error": health.get("error")}

    vram_free_gb = health.get("vram_free", 0) / (1024**3)
    if _kept:
        # Memory ComfyUI itself holds is not in the way: it swaps its own models.
        devices = health.get("cuda_devices") or [{}]
        vram_free_gb += (devices[0].get("torch_vram_total") or 0) / (1024**3)
    if vram_free_gb < model_vram_gb:
        return {
            "ok": False,
            "vram_free": round(vram_free_gb, 1),
            "required": model_vram_gb,
            "error": f"Only {vram_free_gb:.1f} GB VRAM free, need ~{model_vram_gb:.1f} GB. Make room on the GPU page.",
        }
    return {"ok": True, "vram_free": round(vram_free_gb, 1), "required": model_vram_gb}


# The workflow a person asked to keep on the card between jobs, or None.
_kept: str | None = None


def keep_loaded(workflow_id: str | None) -> None:
    global _kept
    _kept = workflow_id


def kept_loaded() -> str | None:
    return _kept


async def free_vram_after_job() -> None:
    """Give the card back after a job, unless a person asked to keep the model there."""
    if not _kept:
        await free_vram()


async def free_vram() -> dict:
    """Ask ComfyUI to unload models and free VRAM after a job.

    ComfyUI keeps the text encoder and unet resident between jobs, which makes
    the next generation's VRAM guard fail with a stale low-free reading.
    """
    try:
        client = get_client()
        r = await client.post("/free", json={"unload_models": True, "free_memory": True}, timeout=15)
        return {"ok": r.status_code == 200}
    except Exception as exc:
        logger.warning("free_vram failed: %s", exc)
        return {"ok": False}


def _image_suffix(data: bytes) -> str:
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


async def upload_image(image_input: str) -> dict:
    """Put an input image into ComfyUI's input folder and return its name.

    LoadImage takes the name of a file in that folder, never image bytes.
    Accepts a local file path, a base64 string, or a data: URL.
    """
    path = Path(image_input) if len(image_input) < 1024 else None
    try:
        is_file = bool(path) and path.is_file()
    except OSError:
        is_file = False
    if is_file:
        data = path.read_bytes()
        name = path.name
    else:
        b64 = image_input.split(",", 1)[1] if image_input.startswith("data:") else image_input
        try:
            data = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            data = b""
        if not data:
            return {"ok": False, "error": "image_input is neither an existing file path nor base64 image data."}
        name = f"comfyops_{hashlib.sha256(data).hexdigest()[:16]}{_image_suffix(data)}"
    try:
        r = await get_client().post(
            "/upload/image", files={"image": (name, data)}, data={"overwrite": "true"}, timeout=60
        )
    except Exception as e:
        return {"ok": False, "error": f"ComfyUI image upload error: {e}"}
    if r.status_code != 200:
        return {"ok": False, "error": f"ComfyUI image upload error ({r.status_code}): {r.text[:200]}"}
    stored = r.json()
    sub = stored.get("subfolder") or ""
    stored_name = stored.get("name") or name
    return {"ok": True, "name": f"{sub}/{stored_name}" if sub else stored_name}


async def queue_prompt(workflow_json: dict) -> dict:
    """Submit a workflow JSON to ComfyUI's /prompt endpoint.

    Returns prompt_id on success. The prompt_id can be used to poll
    /history/{prompt_id} for the result.
    """
    from comfyops_mcp import jobs

    client = get_client()
    # ComfyUI sends progress only to the websocket client named here.
    payload = {"prompt": workflow_json, "client_id": jobs.CLIENT_ID}
    try:
        r = await client.post("/prompt", json=payload, timeout=30)
    except httpx.HTTPStatusError as e:
        return {"ok": False, "error": f"ComfyUI prompt HTTP error: {e.response.status_code} {e.response.text[:200]}"}
    except httpx.ConnectError as e:
        return {"ok": False, "error": f"ComfyUI unreachable: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"ComfyUI prompt error: {e}"}
    if r.status_code != 200:
        err = r.text
        try:
            err = r.json().get("error", r.text)
        except json.JSONDecodeError:
            pass
        return {"ok": False, "error": f"ComfyUI prompt error ({r.status_code}): {err}"}
    result = r.json()
    prompt_id = result.get("prompt_id")
    if not prompt_id:
        return {"ok": False, "error": f"No prompt_id in response: {result}"}
    return {"ok": True, "prompt_id": prompt_id}


async def wait_for_result(prompt_id: str, timeout: int | None = None) -> dict:
    """Poll /history/{prompt_id} until the generation completes or errors.

    Returns output image/video filenames and the node execution tree.
    """
    client = get_client()
    actual_timeout = timeout if timeout is not None else _cfg.GENERATION_TIMEOUT
    start = time.time()
    while time.time() - start < actual_timeout:
        await asyncio.sleep(1)
        try:
            r = await client.get(f"/history/{prompt_id}", timeout=30)
        except (httpx.ReadTimeout, httpx.ConnectError, httpx.ReadError):
            # ComfyUI can stall its HTTP loop while loading/offloading models -
            # never crash the poll on a slow response, just retry.
            logger.warning("History poll for %s timed out - retrying", prompt_id)
            continue
        if r.status_code == 200:
            history = r.json()
            if prompt_id not in history:
                continue
            entry = history[prompt_id]
            outputs = entry.get("outputs", {})
            status = entry.get("status", {}) or {}
            status_str = status.get("status_str", "")
            completed = status.get("completed", False)
            # Failure first: a failed or cancelled job can still have partial outputs.
            if status_str in ("error", "failed"):
                messages = status.get("messages", [])
                if any(m and m[0] == "execution_interrupted" for m in messages):
                    return {"ok": False, "error": "Job was cancelled.", "cancelled": True, "prompt_id": prompt_id}
                return {"ok": False, "error": f"Generation failed: {messages}", "prompt_id": prompt_id}
            if completed or status_str == "success" or outputs:
                await free_vram_after_job()
                return {"ok": True, "outputs": _gather_outputs(outputs), "prompt_id": prompt_id}
            # Still queued/running - keep polling
    # Not a failure of the job: it is still on ComfyUI's queue.
    return {"ok": False, "error": f"Timeout after {actual_timeout}s", "timed_out": True, "prompt_id": prompt_id}


async def get_object_info() -> dict:
    """Fetch ComfyUI node registry (/object_info) for validation and UI→API conversion."""
    client = get_client()
    try:
        r = await client.get("/object_info", timeout=15)
        if r.status_code != 200:
            return {"ok": False, "error": f"HTTP {r.status_code}"}
        return {"ok": True, "object_info": r.json()}
    except httpx.ConnectError as e:
        return {"ok": False, "error": f"ComfyUI not reachable: {e}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def ensure_comfyui_running(timeout: int = 120) -> dict:
    """Start ComfyUI sidecar if needed and wait until /system_stats responds."""
    health = await check_health()
    if health.get("ok"):
        return {"ok": True, "started": False, "message": "ComfyUI already running.", **health}
    proc = start_sidecar()
    if proc is None:
        return {
            "ok": False,
            "error": f"ComfyUI not found at {Path(_cfg.COMFYUI_DIR) / 'main.py'}",
            "suggestions": ["Set COMFYOPS_COMFYUI_DIR to your ComfyUI install."],
        }
    start = time.time()
    while time.time() - start < timeout:
        await asyncio.sleep(2)
        health = await check_health()
        if health.get("ok"):
            return {
                "ok": True,
                "started": True,
                "pid": proc.pid,
                "message": f"ComfyUI ready after {int(time.time() - start)}s.",
                **health,
            }
    return {"ok": False, "error": f"ComfyUI did not become ready within {timeout}s"}


_MESH_SUFFIXES = (".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply", ".usdz", ".splat", ".spz", ".ksplat")


def _gather_outputs(outputs: dict) -> list:
    """Files a run produced (images, video, audio, 3D), each with its path on disk."""
    files = []
    for _node_id, node_output in outputs.items():
        for _key, data in node_output.items():
            if isinstance(data, list):
                for item in data:
                    # 3D savers report a bare path inside the output folder.
                    if isinstance(item, str) and item.lower().endswith(_MESH_SUFFIXES):
                        subfolder, _, name = item.replace("\\", "/").rpartition("/")
                        item = {"filename": name, "subfolder": subfolder, "type": "output"}
                    if isinstance(item, dict):
                        filename = item.get("filename")
                        if filename:
                            kind = item.get("type", "output")
                            subfolder = item.get("subfolder", "")
                            files.append(
                                {
                                    "filename": filename,
                                    "type": kind,
                                    "subfolder": subfolder,
                                    "path": str(Path(_cfg.COMFYUI_DIR) / kind / subfolder / filename),
                                }
                            )
    # Saved results first; previews that nodes left in the temp folder after them.
    return sorted(files, key=lambda f: f["type"] != "output")


async def list_models() -> list:
    """Scan the models directory (or directories) for checkpoint/LoRA/VAE files.

    COMFYOPS_MODELS_DIR accepts several roots separated by ';', so a second
    tree (ComfyUI's extra_model_paths.yaml) is listed as well as its own.
    """
    raw = str(getattr(_cfg, "MODELS_DIR", "") or "")
    roots = [Path(p.strip()) for p in raw.split(";") if p.strip()]
    roots = [r for r in roots if r.exists()]
    if not roots:
        return []
    result = []
    for models_dir in roots:
        for ext in (".safetensors", ".ckpt", ".pt", ".pth", ".bin"):
            for f in models_dir.rglob(f"*{ext}"):
                size_mb = f.stat().st_size / (1024 * 1024) if f.exists() else 0
                rel = f.relative_to(models_dir)
                result.append({"name": f.stem, "path": str(rel), "size_mb": round(size_mb, 1)})
    return sorted(result, key=lambda x: x["name"])


def get_workflow_depot() -> list:
    """List curated workflow JSONs from the workflows directory."""
    wf_dir = Path(_cfg.WORKFLOWS_DIR)
    if not wf_dir.exists():
        return []
    from comfyops_mcp.official_templates import installed_model_names, missing_model_files

    installed = installed_model_names()
    workflows = []
    for f in sorted(wf_dir.glob("*.json")):
        wf_id = f.stem
        try:
            workflow = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            logger.warning("Skipping corrupt workflow %s: %s", f.name, e)
            continue
        meta = workflow.get("_meta", {})
        sidecar = f.with_suffix(".md")
        docs = sidecar.read_text(encoding="utf-8") if sidecar.exists() else ""
        # Many depot files were written by hand and name model files nobody has.
        missing = [] if isinstance(workflow.get("nodes"), list) else missing_model_files(workflow, installed)
        workflows.append(
            {
                "id": wf_id,
                "runnable": not missing,
                "missing_models": missing,
                "name": meta.get("name", wf_id),
                "description": meta.get("description", ""),
                "model_type": meta.get("model_type", "image"),
                "params": meta.get("params", {}),
                "docs": docs[:500] if docs else "",
            }
        )
    return workflows


def start_sidecar() -> subprocess.Popen | None:
    """Launch ComfyUI as a managed subprocess.

    Returns the Popen handle, or None if comfyui main.py isn't found.
    """
    global _comfyui_proc
    comfyui_main = Path(_cfg.COMFYUI_DIR) / "main.py"
    if not comfyui_main.exists():
        logger.warning("ComfyUI not found at %s", comfyui_main)
        return None
    if _comfyui_proc and _comfyui_proc.poll() is None:
        logger.info("ComfyUI already running")
        return _comfyui_proc
    # ComfyUI must run with its own venv python (has torch) - never sys.executable
    # (that is comfyops' venv, which has no torch).
    python = _cfg.COMFYUI_PYTHON or str(Path(_cfg.COMFYUI_DIR) / ".venv" / "Scripts" / "python.exe")
    if not Path(python).exists():
        python = str(Path(_cfg.COMFYUI_DIR) / "venv" / "Scripts" / "python.exe")
    if not Path(python).exists():
        logger.warning("No python found for ComfyUI - set COMFYOPS_COMFYUI_PYTHON")
        return None
    proc = subprocess.Popen(
        [python, "-m", "main", "--listen", _cfg.COMFYUI_HOST, "--port", str(_cfg.COMFYUI_PORT)],
        cwd=_cfg.COMFYUI_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
    )
    _comfyui_proc = proc
    logger.info("Started ComfyUI (PID %d) on %s:%s", proc.pid, _cfg.COMFYUI_HOST, _cfg.COMFYUI_PORT)
    return proc


def stop_sidecar():
    global _comfyui_proc
    if _comfyui_proc and _comfyui_proc.poll() is None:
        _comfyui_proc.terminate()
        try:
            _comfyui_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _comfyui_proc.kill()
        _comfyui_proc = None


async def shutdown():
    global _client
    if _client:
        await _client.aclose()
        _client = None
