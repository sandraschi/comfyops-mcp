"""Picture, video and 3D as direct operations: template choice, video length, 3D outputs."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from comfyops_mcp import comfyui_manager as mgr
from comfyops_mcp import config as cfg
from comfyops_mcp import official_templates as tpl
from comfyops_mcp.tools.generate import register_tools as register_generate
from comfyops_mcp.ui_graph import canvas_to_api
from tests.conftest import capture_tool

INFO = {
    "LoadImage": {"input": {"required": {"image": ["STRING", {}]}}, "output": ["IMAGE"]},
    "Mesher": {"input": {"required": {"image": ["IMAGE", {}], "seed": ["INT", {}]}}, "output": ["MESH"]},
    "SaveGLB": {"input": {"required": {"mesh": ["MESH", {}]}}, "output": [], "output_node": True},
    "Sketch": {"input": {"required": {"image": ["IMAGE", {}]}}, "output": ["IMAGE"]},
    "Loader": {"input": {"required": {"name": ["STRING", {}]}}, "output": ["MODEL"]},
}
URL = "https://huggingface.co/org/repo/resolve/main/"


def _node(node_id, kind, values=None, inputs=None, models=None, title=None):
    node = {"id": node_id, "type": kind, "mode": 0, "widgets_values": values or [], "inputs": inputs or []}
    if models:
        node["properties"] = {"models": [{"name": m, "url": URL + m, "directory": "checkpoints"} for m in models]}
    if title:
        node["title"] = title
    return node


def _link(name, kind, link):
    return {"name": name, "type": kind, "link": link}


def _image_to_3d(model, extra_loader=False):
    """LoadImage -> Mesher -> SaveGLB. With extra_loader, a second LoadImage feeds a dead-end node."""
    nodes = [
        _node(1, "LoadImage", ["example.png"]),
        _node(2, "Mesher", [5, "fixed"], [_link("image", "IMAGE", 10)]),
        _node(3, "SaveGLB", inputs=[_link("mesh", "MESH", 11)]),
        _node(4, "Loader", [model], models=[model]),
    ]
    links = [[10, 1, 0, 2, 0, "IMAGE"], [11, 2, 0, 3, 0, "MESH"]]
    if extra_loader:
        nodes += [_node(8, "LoadImage", ["logo.png"]), _node(9, "Sketch", inputs=[_link("image", "IMAGE", 12)])]
        links.append([12, 8, 0, 9, 0, "IMAGE"])
    return {"nodes": nodes, "links": links}


def _entry(name, tag, usage, kind="3d", minimum=""):
    return {
        "name": name,
        "title": name,
        "tags": [tag],
        "openSource": True,
        "usage": usage,
        "minComfyUIVersion": minimum,
    }


@pytest.fixture
def library(tmp_path, isolated_config):
    root = tmp_path / "templates"
    root.mkdir()
    index = [
        {
            "type": "3d",
            "templates": [
                _entry("popular_missing", "Image to 3D", 900),
                _entry("ready_big", "Image to 3D", 500),
                _entry("ready_small", "Image to 3D", 100),
                _entry("too_new", "Image to 3D", 999, minimum="9.0.0"),
                _entry("two_inputs", "Image to 3D", 950),
                {**_entry("paid", "Image to 3D", 5000), "openSource": False},
            ],
        },
        {"type": "video", "templates": [_entry("text_video", "Text to Video", 10)]},
    ]
    (root / "index.json").write_text(json.dumps(index), encoding="utf-8")
    files = {
        "popular_missing": _image_to_3d("absent.safetensors"),
        "ready_big": _image_to_3d("have.safetensors", extra_loader=True),
        "ready_small": _image_to_3d("have.safetensors"),
        "too_new": _image_to_3d("have.safetensors"),
        "two_inputs": _image_to_3d("have.safetensors"),
        "paid": _image_to_3d("have.safetensors"),
        "text_video": {"nodes": [_node(4, "Loader", ["have.safetensors"], models=["have.safetensors"])], "links": []},
    }
    # two_inputs really uses both images.
    files["two_inputs"]["nodes"] += [
        _node(8, "LoadImage", ["b.png"]),
        _node(9, "SaveGLB", inputs=[_link("mesh", "MESH", 12)]),
    ]
    files["two_inputs"]["links"].append([12, 8, 0, 9, 0, "MESH"])
    for name, workflow in files.items():
        (root / f"{name}.json").write_text(json.dumps(workflow), encoding="utf-8")
    (isolated_config["models"] / "checkpoints").mkdir()
    (isolated_config["models"] / "checkpoints" / "have.safetensors").write_bytes(b"x")
    with patch.object(cfg, "TEMPLATES_DIR", str(root)):
        tpl._index_cache = None
        yield root
    tpl._index_cache = None


class TestPick:
    def test_most_used_ready_template_wins(self, library):
        got = tpl.pick("model_3d", True, "0.46.0", INFO)
        assert got["template"] == "ready_big"
        assert got["ready"] == ["ready_big", "ready_small"]
        assert got["task"] == "Image to 3D"

    def test_a_verified_template_beats_a_more_used_one(self, library):
        with patch.object(tpl, "VERIFIED", {"ready_small"}):
            got = tpl.pick("model_3d", True, "0.46.0", INFO)
        assert got["template"] == "ready_small" and got["verified"] is True

    def test_templates_missing_models_are_offered_not_picked(self, library):
        got = tpl.pick("model_3d", True, "0.46.0", INFO)
        assert [c["id"] for c in got["candidates"]] == ["popular_missing"]
        assert got["candidates"][0]["missing_files"] == 1

    def test_loader_on_a_dead_branch_does_not_count_as_an_input(self, library):
        # ready_big has a second LoadImage that no output depends on.
        assert tpl.input_loaders(tpl.load_template("ready_big"), INFO) == ["LoadImage"]
        assert tpl.input_loaders(tpl.load_template("two_inputs"), INFO) == ["LoadImage", "LoadImage"]
        assert tpl.input_loaders(tpl.load_template("ready_big"), None) == ["LoadImage", "LoadImage"]

    def test_nothing_fits_without_an_image(self, library):
        got = tpl.pick("model_3d", False, "0.46.0", INFO)
        assert got["template"] is None and got["candidates"] == []

    def test_text_task_takes_templates_without_inputs(self, library):
        assert tpl.pick("video", False, "0.46.0", INFO)["template"] == "text_video"
        assert tpl.pick("video", True, "0.46.0", INFO)["template"] is None

    def test_image_goes_to_the_loader_that_is_used(self, library):
        api = canvas_to_api(tpl.load_template("ready_big"), INFO)
        api["0"] = api.pop("8")  # sorts before the real one
        applied = tpl.apply_params(api, image="mine.png", object_info=INFO)
        assert applied["image"] is True
        assert api["1"]["inputs"]["image"] == "mine.png"
        assert api["0"]["inputs"]["image"] == "logo.png"


def _video(duration=None, fps=None, length=None):
    api = {"v": {"class_type": "CreateVideo", "inputs": {"fps": 16}}}
    if duration:
        api["d"] = {"class_type": duration, "inputs": {"value": 5}, "_meta": {"title": "Float (Duration)"}}
    if fps:
        api["f"] = {"class_type": "PrimitiveInt", "inputs": {"value": fps}, "_meta": {"title": "Frame rate"}}
        api["v"]["inputs"]["fps"] = ["f", 0]
    if length == "titled":
        api["n"] = {"class_type": "PrimitiveInt", "inputs": {"value": 81}, "_meta": {"title": "Length"}}
    elif length == "literal":
        api["l"] = {"class_type": "EmptyVideoLatent", "inputs": {"length": 81, "width": 640, "height": 480}}
    return api


class TestSeconds:
    def test_duration_knob_takes_seconds(self):
        api = _video(duration="PrimitiveFloat", length="literal")
        assert tpl.apply_params(api, seconds=2.5)["seconds"] is True
        assert api["d"]["inputs"]["value"] == 2.5
        assert api["l"]["inputs"]["length"] == 81

    def test_whole_number_knob_is_rounded(self):
        api = _video(duration="PrimitiveInt")
        tpl.apply_params(api, seconds=2.6)
        assert api["d"]["inputs"]["value"] == 3

    def test_frame_count_from_the_templates_frame_rate(self):
        api = _video(fps=24, length="titled")
        assert tpl.apply_params(api, seconds=2)["seconds"] is True
        assert api["n"]["inputs"]["value"] == 49

    def test_literal_length_uses_the_video_node_rate(self):
        api = _video(length="literal")
        tpl.apply_params(api, seconds=3)
        assert api["l"]["inputs"]["length"] == 49

    def test_no_place_for_it_is_reported(self):
        assert tpl.apply_params(_video(), seconds=3)["seconds"] is False

    def test_not_asked_not_reported(self):
        assert "seconds" not in tpl.apply_params(_video(duration="PrimitiveFloat"))


def test_converter_keeps_node_titles():
    wf = {"nodes": [_node(1, "LoadImage", ["a.png"], title="Reference"), _node(2, "LoadImage", ["b.png"])], "links": []}
    api = canvas_to_api(wf, INFO)
    assert api["1"]["_meta"] == {"title": "Reference"}
    assert "_meta" not in api["2"]


def test_mesh_files_reported_as_bare_paths_are_outputs():
    outputs = {
        "5": {"3d": ["3d/ComfyUI_00001_.glb"], "text": ["not a file"]},
        "6": {"result": ["model.GLB", None]},
        "7": {"images": [{"filename": "p.png", "subfolder": "", "type": "temp"}]},
    }
    with patch.object(cfg, "COMFYUI_DIR", "X:/Comfy"):
        files = mgr._gather_outputs(outputs)
    assert [(f["filename"], f["subfolder"], f["type"]) for f in files] == [
        ("ComfyUI_00001_.glb", "3d", "output"),
        ("model.GLB", "", "output"),
        ("p.png", "", "temp"),
    ]
    assert Path(files[0]["path"]) == Path("X:/Comfy/output/3d/ComfyUI_00001_.glb")


def _patches(queued):
    async def fake_queue(api_wf):
        queued["wf"] = api_wf
        return {"ok": True, "prompt_id": "j1"}

    base = "comfyops_mcp.tools.generate."
    return (
        patch(base + "ensure_comfyui_running", new=AsyncMock(return_value={"ok": True, "comfyui_version": "0.46.0"})),
        patch(base + "get_object_info", new=AsyncMock(return_value={"ok": True, "object_info": INFO})),
        patch(base + "ensure_workflow_nodes", new=AsyncMock(return_value={"valid": True})),
        patch(base + "upload_image", new=AsyncMock(return_value={"ok": True, "name": "up.png"})),
        patch(base + "queue_prompt", new=fake_queue),
        patch("comfyops_mcp.jobs.ensure_watcher", new=AsyncMock(return_value=True)),
    )


class TestGenerateWithoutWorkflow:
    async def test_3d_picks_a_template_and_feeds_it_the_image(self, library):
        tool = capture_tool(register_generate, "comfy_generate")
        queued: dict = {}
        p = _patches(queued)
        with p[0], p[1], p[2], p[3], p[4], p[5]:
            result = await tool(operation="model_3d", image_input="C:/chair.png", seed=9, wait=False)
        assert result["success"] is True
        assert result["workflow_id"] == "ready_big" and result["verified"] is False
        assert queued["wf"]["1"]["inputs"]["image"] == "up.png"
        assert queued["wf"]["2"]["inputs"]["seed"] == 9

    async def test_3d_without_an_image_is_refused(self, library):
        tool = capture_tool(register_generate, "comfy_generate")
        p = _patches({})
        with p[0], p[1], p[2], p[3], p[4], p[5]:
            result = await tool(operation="model_3d")
        assert result["error_type"] == "validation"

    async def test_no_ready_template_says_what_to_download(self, library):
        (library.parent / "models" / "checkpoints" / "have.safetensors").unlink()
        tool = capture_tool(register_generate, "comfy_generate")
        p = _patches({})
        with p[0], p[1], p[2], p[3], p[4], p[5]:
            result = await tool(operation="model_3d", image_input="C:/chair.png")
        assert result["error_type"] == "no_ready_template"
        assert [c["id"] for c in result["candidates"]] == ["popular_missing", "ready_big", "ready_small"]
        assert all("download_template" in s for s in result["suggestions"])
