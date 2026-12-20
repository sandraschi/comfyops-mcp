"""ComfyUI itself: find it, start and stop it, read its log, install and update it.

Install and update take minutes and download gigabytes, so they run as one
background task whose state and output `task_state()` reports.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import string
import subprocess
import time
from pathlib import Path

import httpx

from comfyops_mcp import comfyui_manager as mgr
from comfyops_mcp import config as _cfg
from comfyops_mcp import official_templates as _tpl

logger = logging.getLogger(__name__)

REPO_URL = "https://github.com/comfyanonymous/ComfyUI.git"
INSTALL_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install-comfyui.ps1"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_task: dict | None = None


# -- what is installed -------------------------------------------------------


def find_python(comfy_dir: Path) -> Path | None:
    """ComfyUI's own interpreter (the one with torch), never this server's."""
    candidates = [
        Path(_cfg.COMFYUI_PYTHON) if _cfg.COMFYUI_PYTHON else None,
        comfy_dir / ".venv" / "Scripts" / "python.exe",
        comfy_dir / "venv" / "Scripts" / "python.exe",
        comfy_dir / ".venv" / "bin" / "python",
        comfy_dir / "venv" / "bin" / "python",
    ]
    return next((p for p in candidates if p and p.exists()), None)


def read_version(comfy_dir: Path) -> str | None:
    try:
        text = (comfy_dir / "comfyui_version.py").read_text(encoding="utf-8")
    except OSError:
        return None
    found = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return found.group(1) if found else None


def _git(comfy_dir: Path, *args: str, timeout: int = 30) -> str | None:
    if not shutil.which("git"):
        return None
    try:
        done = subprocess.run(
            ["git", "-C", str(comfy_dir), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def describe_install(comfy_dir: Path) -> dict:
    """What is at a folder: a usable ComfyUI, a broken one, or nothing."""
    info: dict = {"dir": str(comfy_dir), "installed": (comfy_dir / "main.py").exists()}
    if not info["installed"]:
        return info
    python = find_python(comfy_dir)
    info.update(
        version=read_version(comfy_dir),
        python=str(python) if python else None,
        git_branch=_git(comfy_dir, "rev-parse", "--abbrev-ref", "HEAD") if (comfy_dir / ".git").exists() else None,
    )
    info["usable"] = python is not None
    return info


def find_installs() -> list[str]:
    """Other folders that hold a ComfyUI: the usual places, not a disk scan."""
    places = [Path.home() / "ComfyUI", Path.home() / "Documents" / "ComfyUI"]
    if os.name == "nt":
        places += [Path(f"{letter}:\\ComfyUI") for letter in string.ascii_uppercase]
    configured = Path(_cfg.COMFYUI_DIR).resolve()
    found = []
    for place in places:
        try:
            if (place / "main.py").exists() and (place / "comfy").is_dir() and place.resolve() != configured:
                found.append(str(place))
        except OSError:
            continue
    return found


def latest_release(comfy_dir: Path) -> str | None:
    """Newest released version, asked from the remote. None when offline or not a git checkout."""
    out = _git(comfy_dir, "ls-remote", "--tags", "--refs", REPO_URL, "v*", timeout=30)
    if not out:
        return None
    versions = re.findall(r"refs/tags/v(\d+\.\d+\.\d+)$", out, flags=re.MULTILINE)
    return max(versions, key=_tpl.version_tuple) if versions else None


async def _foreign_comfyui() -> str | None:
    """A ComfyUI answering on its default port 8188 while ours is configured elsewhere."""
    if _cfg.COMFYUI_PORT == 8188:
        return None
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            r = await client.get("http://127.0.0.1:8188/system_stats")
        if r.status_code == 200 and "system" in r.json():
            return "http://127.0.0.1:8188"
    except (httpx.HTTPError, ValueError):
        pass
    return None


async def status(check_update: bool = False) -> dict:
    comfy_dir = Path(_cfg.COMFYUI_DIR)
    install = describe_install(comfy_dir)
    health = await mgr.check_health()
    out: dict = {
        "install": install,
        "running": bool(health.get("ok")),
        "url": _cfg.COMFYUI_URL,
        "templates_installed": _tpl.templates_dir() is not None,
    }
    if health.get("ok"):
        out["running_version"] = health.get("comfyui_version")
        out["pid"] = port_pid(_cfg.COMFYUI_PORT)
    if not install["installed"]:
        out["other_installs"] = find_installs()
    elsewhere = await _foreign_comfyui()
    if elsewhere:
        out["other_running"] = elsewhere
    if check_update and install["installed"]:
        latest = await asyncio.to_thread(latest_release, comfy_dir)
        out["latest_release"] = latest
        current = install.get("version")
        out["update_available"] = bool(latest and current and _tpl.version_tuple(latest) > _tpl.version_tuple(current))
    if _task:
        out["task"] = task_state()
    out["next_step"] = _next_step(out)
    return out


def _next_step(state: dict) -> str:
    install = state["install"]
    if state.get("task", {}).get("state") == "running":
        return f"{state['task']['operation']} is running: comfy_server(operation='status') shows its output."
    if not install["installed"]:
        if state.get("other_installs"):
            return f"Set COMFYOPS_COMFYUI_DIR to {state['other_installs'][0]}, or comfy_server(operation='install')."
        return "comfy_server(operation='install') - clones ComfyUI and installs torch (several GB)."
    if not install.get("usable"):
        return "ComfyUI has no Python environment: comfy_server(operation='install') repairs it."
    if not state["running"]:
        return "comfy_server(operation='start')"
    if state.get("update_available"):
        return f"Update to {state['latest_release']}: comfy_server(operation='stop'), then operation='update'."
    return "Ready: comfy_workflows(operation='templates') lists what can run."


# -- start and stop ----------------------------------------------------------


def port_pid(port: int) -> int | None:
    """Process id of whatever listens on a local TCP port (Windows only)."""
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.search(rf"^\s*TCP\s+\S+:{port}\s+\S+\s+LISTENING\s+(\d+)\s*$", out, flags=re.MULTILINE)
    return int(found.group(1)) if found else None


def kill_tree(pid: int) -> bool:
    """End a process and its children. A venv's python.exe is a launcher whose child does the work."""
    if os.name == "nt":
        done = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True, creationflags=_NO_WINDOW
        )
        return done.returncode == 0
    try:
        os.kill(pid, 15)
        return True
    except OSError:
        return False


async def _busy_jobs() -> int:
    from comfyops_mcp import jobs

    count = 0
    for state in ("in_progress", "pending"):
        listed = await jobs.list_jobs(state, 100)
        count += len(listed.get("jobs", [])) if listed.get("ok") else 0
    return count


async def stop(force: bool = False) -> dict:
    """Stop the ComfyUI on the configured port. Refuses while jobs are queued unless `force`."""
    health = await mgr.check_health()
    pid = port_pid(_cfg.COMFYUI_PORT)
    proc = mgr._comfyui_proc
    if pid is None and proc is not None and proc.poll() is None:
        pid = proc.pid
    if pid is None:
        mgr._comfyui_proc = None
        return {"ok": True, "stopped": False, "message": "ComfyUI is not running."}
    if not health.get("ok") and not force:
        return {
            "ok": False,
            "error": f"Port {_cfg.COMFYUI_PORT} is held by process {pid}, which does not answer as ComfyUI.",
            "error_type": "not_comfyui",
            "suggestions": ["It may still be starting. force=True ends that process anyway."],
        }
    if health.get("ok") and not force:
        busy = await _busy_jobs()
        if busy:
            return {
                "ok": False,
                "error": f"{busy} job(s) are running or waiting.",
                "error_type": "busy",
                "suggestions": ["comfy_jobs(operation='list', status='in_progress')", "force=True stops anyway."],
            }
    if not kill_tree(pid):
        return {"ok": False, "error": f"Could not end process {pid}.", "error_type": "process"}
    mgr._comfyui_proc = None
    mgr._health_cache = None
    for _ in range(20):
        if port_pid(_cfg.COMFYUI_PORT) is None:
            break
        await asyncio.sleep(0.5)
    return {"ok": True, "stopped": True, "pid": pid, "message": f"Stopped ComfyUI (process {pid})."}


async def start(timeout: int = 180) -> dict:
    if _task and _task["state"] == "running":
        return {"ok": False, "error": f"{_task['operation']} is still running.", "error_type": "busy"}
    result = await mgr.ensure_comfyui_running(timeout)
    if result.get("ok"):
        return {
            "ok": True,
            "started": result.get("started", False),
            "pid": port_pid(_cfg.COMFYUI_PORT) or result.get("pid"),
            "version": result.get("comfyui_version"),
            "message": result.get("message", ""),
        }
    result.setdefault("error_type", "start")
    tail = read_log(15)
    if tail.get("ok"):
        result["log_tail"] = tail["lines"]
    return result


# -- log ---------------------------------------------------------------------


def log_path() -> Path:
    """ComfyUI writes its own log per port into its user folder."""
    return Path(_cfg.COMFYUI_DIR) / "user" / f"comfyui_{_cfg.COMFYUI_PORT}.log"


def _tail(path: Path, lines: int, contains: str | None = None) -> list[str]:
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - 400_000))
        text = f.read().decode("utf-8", errors="replace")
    rows = text.splitlines()
    if contains:
        needle = contains.lower()
        rows = [r for r in rows if needle in r.lower()]
    return rows[-lines:]


def read_log(lines: int = 60, contains: str | None = None) -> dict:
    path = log_path()
    if not path.exists():
        return {"ok": False, "error": f"No log at {path}. ComfyUI has not run on this port.", "error_type": "no_log"}
    return {"ok": True, "path": str(path), "lines": _tail(path, max(1, min(lines, 500)), contains)}


# -- install and update ------------------------------------------------------


def task_state() -> dict | None:
    if not _task:
        return None
    out = {k: _task[k] for k in ("operation", "state", "log") if k in _task}
    out["seconds"] = round((_task.get("ended") or time.time()) - _task["started"])
    if "exit_code" in _task:
        out["exit_code"] = _task["exit_code"]
    log = Path(_task["log"])
    if log.exists():
        out["output_tail"] = _tail(log, 15)
    return out


def _run_steps(steps: list[list[str]], log: Path) -> int:
    with open(log, "w", encoding="utf-8", errors="replace") as out:
        for step in steps:
            out.write(f"\n> {' '.join(step)}\n")
            out.flush()
            code = subprocess.run(step, stdout=out, stderr=subprocess.STDOUT, creationflags=_NO_WINDOW).returncode
            if code != 0:
                return code
    return 0


def _launch(operation: str, steps: list[list[str]]) -> dict:
    global _task
    if _task and _task["state"] == "running":
        return {"ok": False, "error": f"{_task['operation']} is still running.", "error_type": "busy"}
    log = Path(_cfg.DATA_DIR) / f"comfyui_{operation}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    task = {"operation": operation, "state": "running", "started": time.time(), "log": str(log)}
    _task = task

    async def run():
        try:
            code = await asyncio.to_thread(_run_steps, steps, log)
        except Exception as exc:
            logger.exception("%s failed", operation)
            log.write_text(f"{exc}\n", encoding="utf-8")
            code = -1
        task.update(state="succeeded" if code == 0 else "failed", exit_code=code, ended=time.time())

    task["future"] = asyncio.ensure_future(run())
    return {
        "ok": True,
        "operation": operation,
        "state": "running",
        "log": str(log),
        "message": f"{operation} started in the background. comfy_server(operation='status') shows progress.",
    }


def install(cpu_only: bool = False) -> dict:
    """Clone ComfyUI into COMFYOPS_COMFYUI_DIR and build its environment. Repairs; deletes nothing."""
    if not INSTALL_SCRIPT.exists():
        return {"ok": False, "error": f"Installer not found at {INSTALL_SCRIPT}.", "error_type": "not_available"}
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        return {"ok": False, "error": "PowerShell is not on PATH.", "error_type": "not_available"}
    missing = [tool for tool in ("git", "uv") if not shutil.which(tool)]
    if missing:
        return {
            "ok": False,
            "error": f"Not on PATH: {', '.join(missing)}.",
            "error_type": "prerequisite",
            "suggestions": ["winget install Git.Git", "winget install astral-sh.uv"],
        }
    step = [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL_SCRIPT)]
    step += ["-ComfyDir", str(_cfg.COMFYUI_DIR)]
    if cpu_only:
        step.append("-CpuOnly")
    return _launch("install", [step])


async def update() -> dict:
    """Fast-forward the checkout to the newest code of its branch, then install its requirements."""
    comfy_dir = Path(_cfg.COMFYUI_DIR)
    install_info = describe_install(comfy_dir)
    if not install_info["installed"] or not (comfy_dir / ".git").exists():
        return {"ok": False, "error": f"No git checkout of ComfyUI at {comfy_dir}.", "error_type": "not_installed"}
    python = find_python(comfy_dir)
    missing = [tool for tool in ("git", "uv") if not shutil.which(tool)]
    if missing or python is None:
        what = ", ".join(missing) or "ComfyUI's Python environment"
        return {"ok": False, "error": f"Missing: {what}.", "error_type": "prerequisite"}
    if (await mgr.check_health()).get("ok") or port_pid(_cfg.COMFYUI_PORT):
        return {
            "ok": False,
            "error": "ComfyUI is running. Its files cannot be replaced safely while it runs.",
            "error_type": "running",
            "suggestions": ["comfy_server(operation='stop')"],
        }
    if install_info.get("git_branch") in (None, "HEAD"):
        return {
            "ok": False,
            "error": "The checkout is not on a branch, so there is nothing to fast-forward.",
            "error_type": "detached",
            "suggestions": [f"git -C {comfy_dir} checkout master"],
        }
    git = ["git", "-C", str(comfy_dir)]
    result = _launch(
        "update",
        [
            [*git, "pull", "--ff-only"],
            ["uv", "pip", "install", "--python", str(python), "-r", str(comfy_dir / "requirements.txt")],
        ],
    )
    if result.get("ok"):
        result["from_version"] = install_info.get("version")
    return result
