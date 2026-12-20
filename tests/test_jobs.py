"""Jobs: status, progress, cancel, list, and comfy_generate without waiting."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from comfyops_mcp import comfyui_manager as mgr
from comfyops_mcp import config as cfg
from comfyops_mcp import jobs
from comfyops_mcp.tools.generate import register_tools as register_generate
from comfyops_mcp.tools.jobs_tool import register_tools as register_jobs
from comfyops_mcp.tools.library import _db_path, _init_db
from tests.conftest import capture_tool, mock_response

DONE = {
    "id": "j1",
    "status": "completed",
    "execution_start_time": 1000,
    "execution_end_time": 5500,
    "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "sub", "type": "output"}]}},
}
FAILED = {
    "id": "j1",
    "status": "failed",
    "execution_error": {"node_id": "3", "node_type": "KSampler", "exception_message": "CUDA out of memory\n"},
    "outputs": {},
}


@pytest.fixture(autouse=True)
def clean_tables():
    jobs._progress.clear()
    jobs._pending_records.clear()
    yield
    jobs._progress.clear()
    jobs._pending_records.clear()


def get_recent(_limit):
    import sqlite3

    _init_db()
    with sqlite3.connect(str(_db_path())) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute("SELECT prompt_id, prompt FROM generations")]


def ev(kind, **data):
    return {"type": kind, "data": {"prompt_id": "j1", **data}}


class TestProgress:
    def test_steps_and_nodes(self):
        jobs.track("j1", 7)
        assert jobs.progress_of("j1") is None
        jobs.on_event(ev("execution_cached", nodes=["1", "2"]))
        jobs.on_event(ev("executing", node="3"))
        jobs.on_event(ev("progress", node="3", value=4, max=20))
        assert jobs.progress_of("j1") == {"nodes_started": 3, "nodes_total": 7, "node": "3", "step": 4, "steps": 20}

    def test_next_node_clears_the_step_counter(self):
        jobs.track("j1", 7)
        jobs.on_event(ev("progress", node="3", value=20, max=20))
        jobs.on_event(ev("executing", node="8"))
        assert jobs.progress_of("j1") == {"nodes_started": 2, "nodes_total": 7, "node": "8"}

    @pytest.mark.parametrize("kind", ["execution_success", "execution_error", "execution_interrupted"])
    def test_end_of_job_drops_it(self, kind):
        jobs.track("j1", 7)
        jobs.on_event(ev("executing", node="3"))
        jobs.on_event(ev(kind))
        assert "j1" not in jobs._progress

    def test_events_without_a_job_are_ignored(self):
        jobs.on_event({"type": "status", "data": {"status": {}}})
        jobs.on_event({"type": "progress"})
        assert jobs._progress == {}


class TestGetJob:
    async def test_completed_has_paths_and_duration(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, DONE))
        with patch.object(cfg, "COMFYUI_DIR", "X:/Comfy"):
            job = await jobs.get_job("j1")
        assert job["status"] == "completed"
        assert job["seconds"] == 4.5
        assert Path(job["outputs"][0]["path"]) == Path("X:/Comfy/output/sub/a.png")
        mock_comfy_client.get.assert_awaited_with("/api/jobs/j1", timeout=30)

    async def test_failed_names_the_node(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, FAILED))
        job = await jobs.get_job("j1")
        assert job["ok"] is True
        assert job["error"] == "KSampler (node 3): CUDA out of memory"

    async def test_running_carries_progress(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, {"id": "j1", "status": "in_progress"}))
        jobs.track("j1", 5)
        jobs.on_event(ev("progress", node="3", value=2, max=8))
        job = await jobs.get_job("j1")
        assert job["progress"]["step"] == 2
        assert "outputs" not in job

    async def test_unknown_job(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(404, {"error": "Job not found"}))
        assert (await jobs.get_job("nope"))["error_type"] == "not_found"

    async def test_finished_job_writes_its_library_row_once(self, mock_comfy_client, isolated_config):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, DONE))
        jobs.track("j1", 5, {"workflow_id": "wf", "prompt_text": "a fox", "seed": 3, "model": "wf"})
        await jobs.get_job("j1")
        await jobs.get_job("j1")
        rows = get_recent(10)
        assert [(r["prompt_id"], r["prompt"]) for r in rows] == [("j1", "a fox")]
        assert jobs._pending_records == {}


class TestCancelAndList:
    async def test_cancel(self, mock_comfy_client):
        mock_comfy_client.post = AsyncMock(return_value=mock_response(200, {"cancelled": True}))
        jobs.track("j1", 5, {"workflow_id": "wf", "prompt_text": "", "seed": 1})
        assert await jobs.cancel_job("j1") == {"ok": True, "job_id": "j1", "cancelled": True}
        mock_comfy_client.post.assert_awaited_with("/api/jobs/j1/cancel", timeout=30)
        assert jobs._pending_records == {}

    async def test_cancel_of_an_ended_job_is_not_an_error(self, mock_comfy_client):
        mock_comfy_client.post = AsyncMock(return_value=mock_response(200, {"cancelled": False}))
        assert (await jobs.cancel_job("j1"))["cancelled"] is False

    async def test_list(self, mock_comfy_client):
        body = {"jobs": [DONE, FAILED], "pagination": {"total": 40}}
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, body))
        result = await jobs.list_jobs("completed", 2)
        assert [j["status"] for j in result["jobs"]] == ["completed", "failed"]
        assert result["total"] == 40
        mock_comfy_client.get.assert_awaited_with("/api/jobs", params={"limit": 2, "status": "completed"}, timeout=30)


class TestWait:
    async def test_returns_when_the_job_ends(self):
        states = [{"ok": True, "status": "pending"}, {"ok": True, "status": "in_progress"}, {"ok": True, **DONE}]
        with (
            patch.object(jobs, "get_job", new=AsyncMock(side_effect=states)),
            patch("comfyops_mcp.jobs.asyncio.sleep", new=AsyncMock()),
        ):
            assert (await jobs.wait_for_job("j1", 60))["status"] == "completed"

    async def test_timeout_is_reported_not_raised(self):
        with (
            patch.object(jobs, "get_job", new=AsyncMock(return_value={"ok": True, "status": "in_progress"})),
            patch("comfyops_mcp.jobs.asyncio.sleep", new=AsyncMock()),
        ):
            job = await jobs.wait_for_job("j1", 0)
        assert job["timed_out"] is True and job["status"] == "in_progress"


class TestManager:
    async def test_queue_names_this_process_as_the_client(self, mock_comfy_client):
        await mgr.queue_prompt({"3": {"class_type": "KSampler", "inputs": {}}})
        assert mock_comfy_client.post.await_args.kwargs["json"]["client_id"] == jobs.CLIENT_ID

    async def test_failed_job_with_partial_outputs_is_a_failure(self, mock_comfy_client):
        history = {
            "p": {
                "outputs": {"9": {"images": [{"filename": "half.png"}]}},
                "status": {"status_str": "error", "completed": False, "messages": [["execution_error", {}]]},
            }
        }
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, history))
        with patch("comfyops_mcp.comfyui_manager.asyncio.sleep", new_callable=AsyncMock):
            result = await mgr.wait_for_result("p", timeout=5)
        assert result["ok"] is False and "cancelled" not in result

    async def test_interrupted_job_is_reported_as_cancelled(self, mock_comfy_client):
        history = {"p": {"outputs": {}, "status": {"status_str": "error", "messages": [["execution_interrupted", {}]]}}}
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, history))
        with patch("comfyops_mcp.comfyui_manager.asyncio.sleep", new_callable=AsyncMock):
            result = await mgr.wait_for_result("p", timeout=5)
        assert result["cancelled"] is True


def _generate_patches(wait_result=None):
    base = "comfyops_mcp.tools.generate."
    waiter = AsyncMock(return_value=wait_result or {"ok": True, "outputs": []})
    return waiter, (
        patch(base + "ensure_comfyui_running", new=AsyncMock(return_value={"ok": True})),
        patch(base + "check_vram", new=AsyncMock(return_value={"ok": True})),
        patch(base + "get_object_info", new=AsyncMock(return_value={"ok": False})),
        patch(base + "queue_prompt", new=AsyncMock(return_value={"ok": True, "prompt_id": "j1"})),
        patch(base + "wait_for_result", new=waiter),
        patch("comfyops_mcp.jobs.ensure_watcher", new=AsyncMock(return_value=True)),
    )


class TestGenerate:
    async def test_wait_false_returns_the_job_id_at_once(self, isolated_config):
        tool = capture_tool(register_generate, "comfy_generate")
        waiter, patches = _generate_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            result = await tool(operation="video", workflow_id="test-workflow", prompt="a fox", seed=5, wait=False)
        assert result["success"] is True and result["job_id"] == "j1" and result["status"] == "queued"
        waiter.assert_not_awaited()
        assert jobs._pending_records["j1"]["prompt_text"] == "a fox"
        assert get_recent(10) == []

    async def test_timeout_leaves_the_job_running_and_followable(self, isolated_config):
        tool = capture_tool(register_generate, "comfy_generate")
        _, patches = _generate_patches({"ok": False, "error": "Timeout after 2s", "timed_out": True})
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            result = await tool(operation="video", workflow_id="test-workflow", prompt="a fox")
        assert result["error_type"] == "timeout" and result["job_id"] == "j1"
        assert "j1" in jobs._pending_records

    async def test_finished_wait_owes_nothing(self, isolated_config):
        tool = capture_tool(register_generate, "comfy_generate")
        _, patches = _generate_patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            result = await tool(operation="image", workflow_id="test-workflow", prompt="a fox")
        assert result["success"] is True
        assert jobs._pending_records == {} and jobs._progress == {}


class TestTool:
    async def test_status_message_shows_the_step(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(200, {"id": "j1", "status": "in_progress"}))
        jobs.track("j1", 5)
        jobs.on_event(ev("progress", node="3", value=2, max=8))
        tool = capture_tool(register_jobs, "comfy_jobs")
        result = await tool(operation="status", job_id="j1")
        assert result["success"] is True
        assert result["message"] == "Running: step 2 of 8 in node 3."

    async def test_job_id_is_required(self):
        tool = capture_tool(register_jobs, "comfy_jobs")
        assert (await tool(operation="cancel"))["error_type"] == "validation"

    async def test_unknown_job_is_a_failure(self, mock_comfy_client):
        mock_comfy_client.get = AsyncMock(return_value=mock_response(404, {}))
        tool = capture_tool(register_jobs, "comfy_jobs")
        result = await tool(operation="status", job_id="nope")
        assert result["success"] is False and "ok" not in result
