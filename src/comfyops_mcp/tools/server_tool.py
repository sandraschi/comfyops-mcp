"""comfy_server portmanteau - status, start, stop, restart, logs, install, update of ComfyUI."""

from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import comfyui_server as _srv


def _reply(result: dict) -> dict:
    ok = result.pop("ok")
    return {"success": ok, **result}


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": False})
    async def comfy_server(
        operation: Annotated[
            Literal["status", "start", "stop", "restart", "logs", "install", "update"], "Operation to perform."
        ],
        check_update: Annotated[bool, "status: also ask GitHub for the newest ComfyUI release."] = False,
        force: Annotated[
            bool, "stop/restart: stop even with jobs queued, or when the port owner does not answer."
        ] = False,
        lines: Annotated[int, "logs: how many of the last lines (max 500)."] = 60,
        contains: Annotated[str | None, "logs: only lines containing this text, e.g. 'error'."] = None,
        cpu_only: Annotated[bool, "install: CPU torch instead of CUDA (no NVIDIA GPU)."] = False,
    ) -> dict:
        """Find, start, stop, install and update the ComfyUI this server drives, and read its log.

        Start with `status`: it says whether ComfyUI is installed at
        COMFYOPS_COMFYUI_DIR, its version, whether it is running, other ComfyUI
        folders found on this machine, and `next_step` - the call to make next.

        `install` and `update` run in the background (minutes, several GB for a
        first install) and return at once; `status` shows the task's state and
        the end of its output. `install` clones ComfyUI and builds its Python
        environment; on an existing folder it repairs and deletes nothing. It
        downloads no models. `update` needs ComfyUI stopped: it fast-forwards
        the git checkout and installs the new requirements.

        `stop` refuses while jobs are running or waiting unless force=True.

        ## Return Format
        {"success": bool, "install": {...}, "running": bool, "next_step": str,
         "task": {"operation", "state", "output_tail"}, "lines": [...],
         "error": str, "error_type": str}

        ## Examples
            comfy_server(operation="status", check_update=True)
            comfy_server(operation="start")
            comfy_server(operation="logs", contains="error")
            comfy_server(operation="stop")
            comfy_server(operation="update")
        """
        if operation == "status":
            return {"success": True, **await _srv.status(check_update)}
        if operation == "start":
            return _reply(await _srv.start())
        if operation == "stop":
            return _reply(await _srv.stop(force))
        if operation == "restart":
            stopped = await _srv.stop(force)
            if not stopped["ok"]:
                return _reply(stopped)
            return _reply(await _srv.start())
        if operation == "logs":
            return _reply(_srv.read_log(lines, contains))
        if operation == "install":
            return _reply(_srv.install(cpu_only))
        return _reply(await _srv.update())
