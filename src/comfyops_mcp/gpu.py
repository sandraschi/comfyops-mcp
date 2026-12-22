"""Who holds the graphics memory, and handing it over on request.

Nothing here runs by itself. Language models leave the card only through
release(), which needs the exact model named and confirm=True: the dashboard
asks the person first, and an MCP client must have been told to.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import time
from collections import deque

import httpx

from comfyops_mcp import comfyui_manager as _comfy
from comfyops_mcp import config as _cfg

logger = logging.getLogger(__name__)

GB = 1024**3
SOURCES = ("ollama", "lmstudio", "comfyui")

# What release() took off the card, newest first, so it can be put back.
_released: deque[dict] = deque(maxlen=10)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_OTHERS_SCRIPT = (
    "$s=(Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples;"
    "$s | Where-Object { $_.CookedValue -gt 200MB } | Sort-Object CookedValue -Descending | Select-Object -First 12 |"
    " ForEach-Object { if($_.InstanceName -match 'pid_(\\d+)'){ $id=[int]$Matches[1];"
    " [pscustomobject]@{pid=$id;name=(Get-Process -Id $id -ErrorAction SilentlyContinue).ProcessName;"
    "bytes=[int64]$_.CookedValue} } } | ConvertTo-Json -Compress"
)


def _run(cmd: list[str], timeout: float) -> str:
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW, check=False)
    return done.stdout if done.returncode == 0 else ""


def _card() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    query = "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu"
    try:
        line = _run(["nvidia-smi", query, "--format=csv,noheader,nounits"], 10).strip().splitlines()[0]
        name, total, used, free, load = (part.strip() for part in line.split(","))
        return {
            "name": name,
            "total_gb": round(int(total) / 1024, 1),
            "used_gb": round(int(used) / 1024, 1),
            "free_gb": round(int(free) / 1024, 1),
            "load_percent": int(load) if load.isdigit() else None,
        }
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired) as exc:
        logger.warning("nvidia-smi: %s", exc)
        return None


def _programs() -> list[dict]:
    """Programs with more than 200 MB on the card. Windows only: nvidia-smi hides per-process use there."""
    if os.name != "nt":
        return []
    try:
        raw = _run(["powershell", "-NoProfile", "-Command", _OTHERS_SCRIPT], 15).strip()
        rows = json.loads(raw) if raw else []
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        logger.warning("GPU process list: %s", exc)
        return []
    rows = rows if isinstance(rows, list) else [rows]
    return [
        {"pid": r["pid"], "name": r.get("name") or "unknown", "gb": round(r["bytes"] / GB, 1)}
        for r in rows
        if isinstance(r, dict)
    ]


async def _get(url: str) -> dict | None:
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            r = await client.get(url)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


async def _ollama() -> list[dict]:
    data = await _get(f"{_cfg.OLLAMA_URL}/api/ps") or {}
    return [
        {
            "source": "ollama",
            "id": m["name"],
            "label": m["name"],
            "gb": round(m.get("size_vram", 0) / GB, 1),
            "until": m.get("expires_at"),
        }
        for m in data.get("models", [])
        if m.get("size_vram", 0) > 0
    ]


async def _lmstudio() -> list[dict]:
    data = await _get(f"{_cfg.LMSTUDIO_URL}/api/v1/models") or {}
    return [
        {
            "source": "lmstudio",
            "id": inst.get("id") or m["key"],
            "label": m.get("display_name") or m["key"],
            "key": m["key"],
            # LM Studio reports the file size, not what it put on the card.
            "gb": round((m.get("size_bytes") or 0) / GB, 1),
            "estimate": True,
        }
        for m in data.get("models", [])
        for inst in m.get("loaded_instances") or []
    ]


async def _comfyui() -> list[dict]:
    health = await _comfy.check_health()
    if not health.get("ok"):
        return []
    devices = health.get("cuda_devices") or [{}]
    held = (devices[0].get("torch_vram_total") or 0) / GB
    if held < 0.3:
        return []
    label = f"ComfyUI: {_comfy.kept_loaded()}" if _comfy.kept_loaded() else "ComfyUI"
    return [{"source": "comfyui", "id": "comfyui", "label": label, "gb": round(held, 1)}]


async def status(programs: bool = False) -> dict:
    """The card, the models on it, and (slower) every other program using it."""
    card, ollama, lmstudio, comfy = await asyncio.gather(asyncio.to_thread(_card), _ollama(), _lmstudio(), _comfyui())
    result = {
        "ok": True,
        "card": card,
        "models": [*ollama, *lmstudio, *comfy],
        "released": list(_released),
        "kept_loaded": _comfy.kept_loaded(),
    }
    if programs:
        result["programs"] = await asyncio.to_thread(_programs)
    return result


async def _unload(entry: dict) -> str | None:
    """Take one model off the card. Returns an error text, or None when it went."""
    if entry["source"] == "comfyui":
        _comfy.keep_loaded(None)
        return None if (await _comfy.free_vram()).get("ok") else "ComfyUI did not answer."
    if entry["source"] == "ollama":
        # keep_alive 0 lets a request that is running finish first.
        url, body = f"{_cfg.OLLAMA_URL}/api/generate", {"model": entry["id"], "keep_alive": 0}
    else:
        url, body = f"{_cfg.LMSTUDIO_URL}/api/v1/models/unload", {"instance_id": entry["id"]}
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(url, json=body)
    except httpx.HTTPError as exc:
        return str(exc) or type(exc).__name__
    return None if r.status_code == 200 else f"HTTP {r.status_code}: {r.text[:200]}"


async def release(items: list[dict], confirm: bool = False) -> dict:
    """Unload exactly the named models: [{"source": "ollama", "id": "name"}]."""
    if not items:
        return {"ok": False, "error": "Name the models to unload.", "error_type": "nothing_named"}
    now = await status()
    held = {(m["source"], m["id"]): m for m in now["models"]}
    wanted, missing = [], []
    for item in items:
        entry = held.get((item.get("source"), item.get("id")))
        if entry:
            wanted.append(entry)
        else:
            missing.append(f"{item.get('source')}: {item.get('id')}")
    if missing:
        return {"ok": False, "error": f"Not on the card any more: {', '.join(missing)}", "error_type": "not_loaded"}
    if not confirm:
        return {
            "ok": False,
            "error": "Unloading interrupts whoever uses these models. Ask the person, then send confirm=true.",
            "error_type": "confirm",
            "would_unload": wanted,
        }
    errors = []
    for entry in wanted:
        problem = await _unload(entry)
        if problem:
            errors.append(f"{entry['label']}: {problem}")
        elif entry["source"] != "comfyui":
            _released.appendleft({**entry, "at": time.time()})
    before = (now["card"] or {}).get("free_gb")
    after = now
    for _ in range(20):  # drivers give the memory back a moment later
        await asyncio.sleep(0.5)
        after = await status()
        gone = {(m["source"], m["id"]) for m in after["models"]}
        if not any((e["source"], e["id"]) in gone for e in wanted):
            break
    free = (after["card"] or {}).get("free_gb")
    return {
        "ok": not errors,
        "error": "; ".join(errors) or None,
        "free_before_gb": before,
        "free_after_gb": free,
        "message": f"{free} GB free now (was {before} GB)." if free is not None else "Unloaded.",
        **{k: after[k] for k in ("card", "models", "released")},
    }


async def restore(source: str, model_id: str) -> dict:
    """Load a model that release() took off the card."""
    entry = next((r for r in _released if (r["source"], r["id"]) == (source, model_id)), None)
    if not entry:
        return {"ok": False, "error": f"{model_id} was not unloaded from here.", "error_type": "not_found"}
    if source == "ollama":
        url, body = f"{_cfg.OLLAMA_URL}/api/generate", {"model": entry["id"]}
    else:
        url, body = f"{_cfg.LMSTUDIO_URL}/api/v1/models/load", {"model": entry.get("key") or entry["id"]}
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            r = await client.post(url, json=body)
    except httpx.HTTPError as exc:
        return {"ok": False, "error": str(exc) or type(exc).__name__, "error_type": "connection"}
    if r.status_code != 200:
        return {"ok": False, "error": f"HTTP {r.status_code}: {r.text[:200]}", "error_type": "load"}
    _released.remove(entry)
    return {"ok": True, "message": f"{entry['label']} is loaded again."}
