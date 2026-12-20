"""Projects: create, list, read, update, delete, and filing generations under them."""

from __future__ import annotations

import sqlite3
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from comfyops_mcp import jobs
from comfyops_mcp import projects as prj
from comfyops_mcp.tools import library
from comfyops_mcp.tools.generate import register_tools as register_generate
from comfyops_mcp.tools.projects_tool import register_tools as register_projects
from tests.conftest import capture_tool


def _record(job_id, project_id=None, outputs=None, prompt="a fox"):
    library.record_generation(
        prompt_id=job_id, workflow_id="wf", prompt_text=prompt, seed=1, outputs=outputs, project_id=project_id
    )


class TestStore:
    def test_create_then_list_counts_generations(self, isolated_config):
        made = prj.create("Fox short", "winter fox")
        assert made["ok"] and made["project"]["generations"] == 0
        pid = made["project"]["id"]
        _record("j1", pid)
        _record("j2")
        listed = prj.list_projects()
        assert [(p["name"], p["generations"]) for p in listed["projects"]] == [("Fox short", 1)]
        assert listed["unfiled_generations"] == 1

    def test_names_are_unique_whatever_the_case(self, isolated_config):
        prj.create("Fox short")
        again = prj.create("fox SHORT")
        assert again["error_type"] == "exists" and again["project"]["name"] == "Fox short"

    def test_empty_and_numeric_names_are_refused(self, isolated_config):
        assert prj.create("  ")["error_type"] == "validation"
        assert prj.create("42")["error_type"] == "validation"

    def test_found_by_id_or_name(self, isolated_config):
        pid = prj.create("Fox short")["project"]["id"]
        assert prj.resolve_id(str(pid)) == pid
        assert prj.resolve_id("FOX SHORT") == pid
        assert prj.resolve_id("nope") is None

    def test_get_lists_files_and_says_which_are_gone(self, isolated_config, tmp_path):
        kept = tmp_path / "kept.png"
        kept.write_bytes(b"x")
        pid = prj.create("Fox short")["project"]["id"]
        _record(
            "j1", pid, [{"filename": "kept.png", "path": str(kept)}, {"filename": "gone.glb", "path": "Z:/gone.glb"}]
        )
        got = prj.get("fox short")
        assert got["project"]["generations"] == 1
        item = got["items"][0]
        assert item["job_id"] == "j1" and item["prompt"] == "a fox"
        assert [(f["filename"], f["exists"]) for f in item["outputs"]] == [("kept.png", True), ("gone.glb", False)]

    def test_unknown_project_names_the_ones_that_exist(self, isolated_config):
        prj.create("Fox short")
        missing = prj.get("cat")
        assert missing["error_type"] == "not_found" and missing["projects"] == ["Fox short"]

    def test_update_renames_and_keeps_what_is_not_given(self, isolated_config):
        prj.create("Fox short", "winter fox")
        prj.create("Other")
        out = prj.update("Fox short", name="Fox film")
        assert out["project"]["name"] == "Fox film" and out["project"]["description"] == "winter fox"
        assert prj.update("Fox film", description="")["project"]["description"] == ""
        assert prj.update("Fox film", name="other")["error_type"] == "exists"
        assert prj.update("Fox film", name="FOX FILM")["ok"] is True
        assert prj.update("Fox film")["error_type"] == "validation"

    def test_delete_keeps_generations_and_files(self, isolated_config, tmp_path):
        kept = tmp_path / "kept.png"
        kept.write_bytes(b"x")
        pid = prj.create("Fox short")["project"]["id"]
        _record("j1", pid, [{"filename": "kept.png", "path": str(kept)}])
        out = prj.delete("Fox short")
        assert out == {"ok": True, "deleted": "Fox short", "generations_released": 1}
        assert kept.is_file()
        listed = prj.list_projects()
        assert listed["projects"] == [] and listed["unfiled_generations"] == 1

    def test_assign_moves_a_generation_in_and_out(self, isolated_config):
        prj.create("A")
        prj.create("B")
        _record("j1")
        assert prj.assign("j1", "A")["project"] == "A"
        assert prj.assign("j1", "b")["project"] == "B"
        assert prj.get("A")["items"] == [] and len(prj.get("B")["items"]) == 1
        assert prj.assign("j1", None)["project"] is None
        assert prj.get("B")["items"] == []
        assert prj.assign("nope", "A")["error_type"] == "not_found"
        assert prj.assign("j1", "C")["error_type"] == "not_found"

    def test_database_from_before_projects_gains_the_column(self, isolated_config):
        with sqlite3.connect(str(library._db_path())) as conn:
            conn.execute(
                "CREATE TABLE generations (id INTEGER PRIMARY KEY AUTOINCREMENT, prompt_id TEXT UNIQUE, "
                "workflow_id TEXT, prompt TEXT, seed INTEGER, model TEXT, params TEXT, outputs TEXT, created_at TEXT)"
            )
            conn.execute("INSERT INTO generations (prompt_id, prompt) VALUES ('old', 'kept')")
        pid = prj.create("Fox short")["project"]["id"]
        assert prj.assign("old", pid)["ok"] is True
        assert prj.get("Fox short")["items"][0]["prompt"] == "kept"


class TestTool:
    async def test_create_get_update_delete(self, isolated_config):
        tool = capture_tool(register_projects, "comfy_projects")
        made = await tool(operation="create", name="Fox short", description="winter fox")
        assert made["success"] is True and made["project"]["name"] == "Fox short"
        _record("j1")
        assert (await tool(operation="add", project="Fox short", job_id="j1"))["success"] is True
        got = await tool(operation="get", project="fox short")
        assert got["items"][0]["job_id"] == "j1"
        assert (await tool(operation="list"))["projects"][0]["generations"] == 1
        assert (await tool(operation="remove", job_id="j1"))["success"] is True
        renamed = await tool(operation="update", project="Fox short", name="Fox film")
        assert renamed["project"]["name"] == "Fox film"
        gone = await tool(operation="delete", project="Fox film")
        assert gone["success"] is True and gone["deleted"] == "Fox film"

    async def test_missing_arguments_and_unknown_project(self, isolated_config):
        tool = capture_tool(register_projects, "comfy_projects")
        assert (await tool(operation="get"))["error_type"] == "validation"
        assert (await tool(operation="add", project="x"))["error_type"] == "validation"
        assert (await tool(operation="add", job_id="j"))["error_type"] == "validation"
        missing = await tool(operation="delete", project="nope")
        assert missing["success"] is False and missing["error_type"] == "not_found"
        assert missing["suggestions"]


def _generate_patches(stack, outputs):
    base = "comfyops_mcp.tools.generate."
    for name, value in {
        "ensure_comfyui_running": {"ok": True},
        "check_vram": {"ok": True, "vram_free": 10, "required": 6},
        "get_object_info": {"ok": True, "object_info": {"KSampler": {}, "CheckpointLoaderSimple": {}}},
        "ensure_workflow_nodes": {"ok": True, "valid": True, "installed": []},
        "queue_prompt": {"ok": True, "prompt_id": "abc"},
        "wait_for_result": {"ok": True, "outputs": outputs, "prompt_id": "abc"},
    }.items():
        stack.enter_context(patch(base + name, new=AsyncMock(return_value=value)))
    stack.enter_context(patch("comfyops_mcp.jobs.ensure_watcher", new=AsyncMock(return_value=True)))


class TestGenerateIntoProject:
    async def test_result_is_filed_under_the_project(self, isolated_config):
        prj.create("Fox short")
        tool = capture_tool(register_generate, "comfy_generate")
        with ExitStack() as stack:
            _generate_patches(stack, [{"filename": "x.png", "path": "Z:/x.png"}])
            result = await tool(
                operation="image", workflow_id="test-workflow", prompt="a cat", seed=7, project="fox short"
            )
        assert result["success"] is True
        items = prj.get("Fox short")["items"]
        assert [(i["job_id"], i["prompt"], i["seed"]) for i in items] == [("abc", "a cat", 7)]

    async def test_unknown_project_stops_before_anything_is_queued(self, isolated_config):
        tool = capture_tool(register_generate, "comfy_generate")
        with ExitStack() as stack:
            _generate_patches(stack, [])
            from comfyops_mcp.tools import generate

            result = await tool(operation="image", workflow_id="test-workflow", prompt="a cat", project="nope")
            generate.queue_prompt.assert_not_awaited()
            generate.ensure_comfyui_running.assert_not_awaited()
        assert result["error_type"] == "not_found"
        assert "create" in result["suggestions"][0]

    async def test_unwaited_job_is_filed_when_it_completes(self, isolated_config):
        pid = prj.create("Fox short")["project"]["id"]
        tool = capture_tool(register_generate, "comfy_generate")
        with ExitStack() as stack:
            _generate_patches(stack, [])
            queued = await tool(
                operation="image", workflow_id="test-workflow", prompt="a cat", seed=7, project="Fox short", wait=False
            )
        assert queued["status"] == "queued"
        record = jobs.settled("abc")
        assert record["project_id"] == pid
        library.record_generation(prompt_id="abc", outputs=[], **record)
        assert prj.get("Fox short")["items"][0]["job_id"] == "abc"
