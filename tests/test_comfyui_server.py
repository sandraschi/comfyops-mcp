"""ComfyUI lifecycle: status, start, stop, logs, install, update."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from comfyops_mcp import comfyui_server as srv
from comfyops_mcp import config as cfg
from comfyops_mcp.tools.server_tool import register_tools
from tests.conftest import capture_tool

UP = {"ok": True, "comfyui_version": "0.46.0"}
DOWN = {"ok": False, "error": "refused"}


@pytest.fixture
def comfy(tmp_path, isolated_config):
    """A folder that looks like an installed ComfyUI, on a port nothing listens on."""
    root = tmp_path / "ComfyUI"
    (root / "comfy").mkdir(parents=True)
    (root / ".venv" / "Scripts").mkdir(parents=True)
    (root / ".venv" / "Scripts" / "python.exe").write_bytes(b"")
    (root / "main.py").write_text("", encoding="utf-8")
    (root / "requirements.txt").write_text("", encoding="utf-8")
    (root / "comfyui_version.py").write_text('# generated\n__version__ = "0.46.0"\n', encoding="utf-8")
    (root / "user").mkdir()
    with (
        patch.multiple(cfg, COMFYUI_DIR=str(root), COMFYUI_PORT=11999, COMFYUI_PYTHON=""),
        patch.object(srv, "_task", None),
        patch.object(srv, "_foreign_comfyui", new=AsyncMock(return_value=None)),
        patch.object(srv, "find_installs", return_value=[]),
    ):
        yield root


def health(value):
    return patch.object(srv.mgr, "check_health", new=AsyncMock(return_value=value))


class TestStatus:
    async def test_installed_and_stopped(self, comfy):
        with health(DOWN):
            state = await srv.status()
        assert state["install"]["version"] == "0.46.0"
        assert state["install"]["usable"] is True
        assert state["running"] is False
        assert state["next_step"] == "comfy_server(operation='start')"

    async def test_not_installed_points_at_a_found_folder(self, comfy, tmp_path):
        with (
            patch.object(cfg, "COMFYUI_DIR", str(tmp_path / "nowhere")),
            patch.object(srv, "find_installs", return_value=["E:\\ComfyUI"]),
            health(DOWN),
        ):
            state = await srv.status()
        assert state["install"] == {"dir": str(tmp_path / "nowhere"), "installed": False}
        assert state["other_installs"] == ["E:\\ComfyUI"]
        assert "E:\\ComfyUI" in state["next_step"]

    async def test_not_installed_anywhere(self, comfy, tmp_path):
        with patch.object(cfg, "COMFYUI_DIR", str(tmp_path / "nowhere")), health(DOWN):
            assert "operation='install'" in (await srv.status())["next_step"]

    async def test_folder_without_python_needs_repair(self, comfy):
        (comfy / ".venv" / "Scripts" / "python.exe").unlink()
        with health(DOWN):
            state = await srv.status()
        assert state["install"]["usable"] is False
        assert "repairs" in state["next_step"]

    async def test_update_available(self, comfy):
        with health(UP), patch.object(srv, "latest_release", return_value="0.49.3"), patch.object(srv, "port_pid"):
            state = await srv.status(check_update=True)
        assert state["update_available"] is True
        assert "0.49.3" in state["next_step"]

    async def test_offline_update_check_is_not_an_update(self, comfy):
        with health(UP), patch.object(srv, "latest_release", return_value=None), patch.object(srv, "port_pid"):
            state = await srv.status(check_update=True)
        assert state["update_available"] is False

    def test_latest_release_picks_the_highest_version(self, comfy):
        refs = "a\trefs/tags/v0.9.2\nb\trefs/tags/v0.49.3\nc\trefs/tags/v0.46.0\nd\trefs/tags/latest"
        with patch.object(srv, "_git", return_value=refs):
            assert srv.latest_release(comfy) == "0.49.3"


class TestStop:
    async def test_not_running(self, comfy):
        with health(DOWN), patch.object(srv, "port_pid", return_value=None):
            assert (await srv.stop())["stopped"] is False

    async def test_refuses_while_jobs_are_queued(self, comfy):
        kill = patch.object(srv, "kill_tree")
        with health(UP), patch.object(srv, "port_pid", return_value=4242), kill as killed:
            with patch.object(srv, "_busy_jobs", new=AsyncMock(return_value=2)):
                result = await srv.stop()
        assert result["error_type"] == "busy"
        killed.assert_not_called()

    async def test_refuses_a_port_owner_that_is_not_comfyui(self, comfy):
        with health(DOWN), patch.object(srv, "port_pid", return_value=4242), patch.object(srv, "kill_tree") as killed:
            result = await srv.stop()
        assert result["error_type"] == "not_comfyui"
        killed.assert_not_called()

    async def test_stops_the_port_owner_and_its_children(self, comfy):
        pids = iter([4242, None])
        with (
            health(UP),
            patch.object(srv, "port_pid", side_effect=lambda _p: next(pids)),
            patch.object(srv, "_busy_jobs", new=AsyncMock(return_value=0)),
            patch.object(srv, "kill_tree", return_value=True) as killed,
        ):
            result = await srv.stop()
        assert result == {"ok": True, "stopped": True, "pid": 4242, "message": "Stopped ComfyUI (process 4242)."}
        killed.assert_called_once_with(4242)

    async def test_force_skips_the_job_check(self, comfy):
        pids = iter([4242, None])
        busy = AsyncMock(return_value=5)
        with (
            health(UP),
            patch.object(srv, "port_pid", side_effect=lambda _p: next(pids)),
            patch.object(srv, "_busy_jobs", new=busy),
            patch.object(srv, "kill_tree", return_value=True),
        ):
            assert (await srv.stop(force=True))["stopped"] is True
        busy.assert_not_awaited()


class TestStart:
    async def test_failure_carries_the_log_tail(self, comfy):
        (comfy / "user" / "comfyui_11999.log").write_text("boot\nImportError: torch\n", encoding="utf-8")
        failed = AsyncMock(return_value={"ok": False, "error": "did not become ready"})
        with patch.object(srv.mgr, "ensure_comfyui_running", new=failed):
            result = await srv.start()
        assert result["error_type"] == "start"
        assert result["log_tail"] == ["boot", "ImportError: torch"]

    async def test_refused_during_an_install(self, comfy):
        with patch.object(srv, "_task", {"operation": "install", "state": "running"}):
            assert (await srv.start())["error_type"] == "busy"


class TestLogs:
    def test_tail_and_filter(self, comfy):
        rows = [f"line {i}" for i in range(100)] + ["Traceback ERROR here", "done"]
        (comfy / "user" / "comfyui_11999.log").write_text("\n".join(rows), encoding="utf-8")
        assert srv.read_log(3)["lines"] == ["line 99", "Traceback ERROR here", "done"]
        assert srv.read_log(10, contains="error")["lines"] == ["Traceback ERROR here"]

    def test_no_log(self, comfy):
        assert srv.read_log()["error_type"] == "no_log"


class TestInstallAndUpdate:
    async def test_update_refuses_while_running(self, comfy):
        (comfy / ".git").mkdir()
        with health(UP), patch.object(srv.shutil, "which", return_value="x"), patch.object(srv, "_launch") as launch:
            result = await srv.update()
        assert result["error_type"] == "running"
        launch.assert_not_called()

    async def test_update_needs_a_git_checkout(self, comfy):
        with health(DOWN):
            assert (await srv.update())["error_type"] == "not_installed"

    async def test_update_pulls_then_installs_requirements(self, comfy):
        (comfy / ".git").mkdir()
        with (
            health(DOWN),
            patch.object(srv, "port_pid", return_value=None),
            patch.object(srv.shutil, "which", return_value="x"),
            patch.object(srv, "_git", return_value="master"),
            patch.object(srv, "_launch", return_value={"ok": True}) as launch,
        ):
            result = await srv.update()
        steps = launch.call_args.args[1]
        assert steps[0] == ["git", "-C", str(comfy), "pull", "--ff-only"]
        assert steps[1][:4] == ["uv", "pip", "install", "--python"]
        assert steps[1][-1] == str(comfy / "requirements.txt")
        assert result["from_version"] == "0.46.0"

    async def test_update_refuses_a_detached_checkout(self, comfy):
        (comfy / ".git").mkdir()
        with (
            health(DOWN),
            patch.object(srv, "port_pid", return_value=None),
            patch.object(srv.shutil, "which", return_value="x"),
            patch.object(srv, "_git", return_value="HEAD"),
        ):
            assert (await srv.update())["error_type"] == "detached"

    def test_install_names_missing_prerequisites(self, comfy):
        with patch.object(srv.shutil, "which", side_effect=lambda t: None if t == "uv" else "x"):
            result = srv.install()
        assert result["error_type"] == "prerequisite" and "uv" in result["error"]

    def test_install_runs_the_repo_script_on_the_configured_folder(self, comfy):
        with (
            patch.object(srv.shutil, "which", return_value="pwsh"),
            patch.object(srv, "_launch", return_value={"ok": True}) as launch,
        ):
            srv.install(cpu_only=True)
        operation, steps = launch.call_args.args
        assert operation == "install"
        assert steps[0][-4:] == [str(srv.INSTALL_SCRIPT), "-ComfyDir", str(comfy), "-CpuOnly"]

    async def test_background_task_reports_state_and_output(self, comfy):
        def fake_steps(steps, log):
            log.write_text("cloning\ndone\n", encoding="utf-8")
            return 0

        with patch.object(srv, "_run_steps", new=fake_steps):
            started = srv._launch("update", [["x"]])
            assert started["state"] == "running"
            assert srv._launch("install", [["y"]])["error_type"] == "busy"
            await asyncio.wait_for(srv._task["future"], 5)
            state = srv.task_state()
        assert state["state"] == "succeeded" and state["exit_code"] == 0
        assert state["output_tail"] == ["cloning", "done"]

    async def test_failed_step_stops_the_run(self, comfy, tmp_path):
        import sys

        log = tmp_path / "run.log"
        steps = [
            [sys.executable, "-c", "import sys; print('one'); sys.exit(3)"],
            [sys.executable, "-c", "print('two')"],
        ]
        assert srv._run_steps(steps, log) == 3
        text = log.read_text(encoding="utf-8")
        assert "one" in text and "two" not in text.replace("print('two')", "")


class TestTool:
    async def test_restart_does_not_start_when_stop_refused(self, comfy):
        tool = capture_tool(register_tools, "comfy_server")
        start = AsyncMock()
        with (
            patch.object(srv, "stop", new=AsyncMock(return_value={"ok": False, "error_type": "busy"})),
            patch.object(srv, "start", new=start),
        ):
            result = await tool(operation="restart")
        assert result == {"success": False, "error_type": "busy"}
        start.assert_not_awaited()

    async def test_status_shape(self, comfy):
        tool = capture_tool(register_tools, "comfy_server")
        with health(DOWN):
            result = await tool(operation="status")
        assert result["success"] is True and result["running"] is False and "ok" not in result
