"""Official template index, model lists, parameter targeting and the tool operations on top."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from comfyops_mcp import config as cfg
from comfyops_mcp import official_templates as tpl
from comfyops_mcp.tools.generate import register_tools as register_generate
from comfyops_mcp.tools.generate import resolve_workflow
from comfyops_mcp.tools.models_tool import register_tools as register_models
from comfyops_mcp.tools.workflows import register_tools as register_workflows
from tests.conftest import capture_tool

URL = "https://huggingface.co/org/repo/resolve/main/"


def _loader(node_id, name, directory, mode=0, sha=None):
    model = {"name": name, "url": URL + name, "directory": directory}
    if sha:
        model.update(hash=sha, hash_type="SHA256")
    return {"id": node_id, "type": "UNETLoader", "mode": mode, "properties": {"models": [model]}}


@pytest.fixture
def templates(tmp_path, isolated_config):
    root = tmp_path / "templates"
    root.mkdir()
    index = [
        {
            "title": "Image",
            "type": "image",
            "templates": [
                {
                    "name": "image_klein",
                    "title": "FLUX.2 Klein: Text to Image",
                    "description": "Fast text to image.",
                    "tags": ["Text to Image"],
                    "models": ["FLUX.2 Klein"],
                    "openSource": True,
                    "usage": 10,
                    "size": 2 * 1024**3,
                    "minComfyUIVersion": "0.9.2",
                },
                {"name": "api_paid", "title": "Paid image", "openSource": False, "usage": 999},
            ],
        },
        {
            "title": "3D Model",
            "type": "3d",
            "templates": [
                {
                    "name": "3d_trellis",
                    "title": "TRELLIS.2: Image to Model",
                    "description": "Image to textured GLB.",
                    "tags": ["3D"],
                    "openSource": True,
                    "usage": 50,
                    "minComfyUIVersion": "0.42.0",
                }
            ],
        },
    ]
    (root / "index.json").write_text(json.dumps(index), encoding="utf-8")
    sub = {"id": "sg", "nodes": [_loader(1, "inner.safetensors", "vae", sha="abc")]}
    klein = {
        "nodes": [
            _loader(1, "base.safetensors", "diffusion_models"),
            _loader(2, "distilled.safetensors", "diffusion_models", mode=4),
            {"id": 3, "type": "sg", "mode": 0},
            {"id": 4, "type": "sg", "mode": 4},
        ],
        "links": [],
        "definitions": {"subgraphs": [sub]},
    }
    (root / "image_klein.json").write_text(json.dumps(klein), encoding="utf-8")
    (root / "3d_trellis.json").write_text(json.dumps({"nodes": [], "links": []}), encoding="utf-8")
    (root / "not_indexed.json").write_text("{}", encoding="utf-8")
    with patch.object(cfg, "TEMPLATES_DIR", str(root)):
        tpl._index_cache = None
        yield root
    tpl._index_cache = None


class TestIndex:
    def test_local_only_by_default_and_most_used_first(self, templates):
        assert [t["id"] for t in tpl.search_templates()] == ["3d_trellis", "image_klein"]

    def test_paid_templates_on_request(self, templates):
        assert tpl.search_templates(local_only=False)[0]["id"] == "api_paid"

    def test_kind_and_all_words_must_match(self, templates):
        assert [t["id"] for t in tpl.search_templates(kind="3d")] == ["3d_trellis"]
        assert [t["id"] for t in tpl.search_templates("klein text")] == ["image_klein"]
        assert tpl.search_templates("klein video") == []

    def test_summary_fields(self, templates):
        entry = tpl.search_templates("klein")[0]
        assert entry["kind"] == "image"
        assert entry["download_gb"] == 2.0
        assert entry["min_comfyui_version"] == "0.9.2"

    def test_only_indexed_names_are_loaded(self, templates):
        assert tpl.load_template("not_indexed") is None
        assert tpl.load_template("../index") is None
        assert tpl.load_template("image_klein")["nodes"]

    def test_not_installed(self, tmp_path, isolated_config):
        with patch.object(cfg, "TEMPLATES_DIR", str(tmp_path / "nope")):
            assert tpl.templates_dir() is None
            assert tpl.search_templates() == []


class TestModels:
    def test_only_the_active_part_counts(self, templates):
        models = tpl.template_models(tpl.load_template("image_klein"))
        assert [(m["directory"], m["name"]) for m in models] == [
            ("diffusion_models", "base.safetensors"),
            ("vae", "inner.safetensors"),
        ]
        assert models[1]["sha256"] == "abc"
        assert not any(m["installed"] for m in models)

    def test_installed_is_found_through_folder_aliases(self, templates, isolated_config):
        (isolated_config["models"] / "unet").mkdir()
        (isolated_config["models"] / "unet" / "base.safetensors").write_bytes(b"x")
        models = tpl.template_models(tpl.load_template("image_klein"))
        assert [m["installed"] for m in models] == [True, False]

    def test_missing_model_files_of_an_api_workflow(self, isolated_config):
        api = {
            "1": {"class_type": "L", "inputs": {"ckpt_name": "flux_test.safetensors", "other": "sub/gone.safetensors"}},
            "2": {"class_type": "S", "inputs": {"text": "a prompt", "model": ["1", 0]}},
        }
        assert tpl.missing_model_files(api) == ["sub/gone.safetensors"]


def _graph():
    return {
        "p": {"class_type": "PrimitiveStringMultiline", "inputs": {"value": "old"}},
        "w": {"class_type": "PrimitiveInt", "inputs": {"value": 512}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["c", 0]}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"text": ["p", 0], "clip": ["c", 0]}},
        "g": {"class_type": "FluxGuidance", "inputs": {"conditioning": ["pos", 0]}},
        "lat": {"class_type": "EmptyLatentImage", "inputs": {"width": ["w", 0], "height": 512}},
        "k": {
            "class_type": "KSampler",
            "inputs": {"positive": ["g", 0], "negative": ["neg", 0], "seed": 1, "latent_image": ["lat", 0]},
        },
        "img": {"class_type": "LoadImage", "inputs": {"image": "example.png"}},
    }


class TestApplyParams:
    def test_prompt_follows_the_positive_link_not_node_order(self):
        api = _graph()
        applied = tpl.apply_params(api, "a fox", "blurry", 7, "1024x768", "up.png")
        assert api["p"]["inputs"]["value"] == "a fox"
        assert api["pos"]["inputs"]["text"] == ["p", 0]
        assert api["neg"]["inputs"]["text"] == "blurry"
        assert api["k"]["inputs"]["seed"] == 7
        assert api["w"]["inputs"]["value"] == 1024
        assert api["lat"]["inputs"]["height"] == 768
        assert api["img"]["inputs"]["image"] == "up.png"
        assert all(applied.values())

    def test_negative_built_from_the_positive_is_left_alone(self):
        api = _graph()
        api["zero"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["pos", 0]}}
        api["k"]["inputs"]["negative"] = ["zero", 0]
        applied = tpl.apply_params(api, "a fox", "blurry")
        assert api["p"]["inputs"]["value"] == "a fox"
        assert applied["negative_prompt"] is False

    def test_guider_without_a_positive_input(self):
        api = {
            "t": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}},
            "g": {"class_type": "BasicGuider", "inputs": {"conditioning": ["t", 0]}},
            "n": {"class_type": "RandomNoise", "inputs": {"noise_seed": 0}},
        }
        applied = tpl.apply_params(api, "new", seed=5)
        assert api["t"]["inputs"]["text"] == "new"
        assert api["n"]["inputs"]["noise_seed"] == 5
        assert applied["size"] is False

    def test_nothing_given_changes_nothing(self):
        api = _graph()
        before = json.dumps(api)
        tpl.apply_params(api)
        assert json.dumps(api) == before


class TestResolveWorkflow:
    def test_local_depot_wins(self, templates):
        found = resolve_workflow("test-workflow")
        assert found["ok"] and found["is_template"] is False

    def test_template_with_missing_models_is_refused(self, templates):
        found = resolve_workflow("image_klein", "0.46.0")
        assert found["error_type"] == "missing_models"
        assert {m["name"] for m in found["missing_models"]} == {"base.safetensors", "inner.safetensors"}

    def test_template_needing_newer_comfyui_is_refused(self, templates):
        found = resolve_workflow("3d_trellis", "0.41.9")
        assert found["error_type"] == "comfyui_version"

    def test_ready_template(self, templates):
        found = resolve_workflow("3d_trellis", "0.46.0")
        assert found["ok"] and found["is_template"] is True

    def test_unknown(self, templates):
        assert resolve_workflow("nope")["error_type"] == "not_found"


class TestTools:
    async def test_templates_and_template_get(self, templates):
        tool = capture_tool(register_workflows, "comfy_workflows")
        listed = await tool(operation="templates", kind="image")
        assert [t["id"] for t in listed["templates"]] == ["image_klein"]
        detail = await tool(operation="template_get", workflow_id="image_klein")
        assert detail["ready"] is False
        assert len(detail["models"]) == 2
        assert (await tool(operation="template_get", workflow_id="nope"))["success"] is False

    async def test_templates_when_not_installed(self, tmp_path, isolated_config):
        tool = capture_tool(register_workflows, "comfy_workflows")
        with patch.object(cfg, "TEMPLATES_DIR", str(tmp_path / "nope")):
            result = await tool(operation="templates")
        assert result["error_type"] == "not_installed"

    async def test_depot_marks_workflows_with_missing_models(self, isolated_config):
        tool = capture_tool(register_workflows, "comfy_workflows")
        listed = await tool(operation="list")
        entry = listed["workflows"][0]
        assert entry["runnable"] is False
        assert entry["missing_models"] == ["test.safetensors"]

    async def test_register_keeps_a_canvas_export_intact(self, isolated_config):
        tool = capture_tool(register_workflows, "comfy_workflows")
        canvas = {"nodes": [{"id": 1, "type": "KSampler", "widgets_values": [1, "fixed", 20]}], "links": []}
        result = await tool(operation="register", workflow_id="mine", workflow_json=json.dumps(canvas), name="Mine")
        assert result["node_count"] == 1
        saved = json.loads((isolated_config["workflows"] / "mine.json").read_text(encoding="utf-8"))
        assert saved["nodes"][0]["widgets_values"] == [1, "fixed", 20]
        assert saved["_meta"]["name"] == "Mine"

    async def test_download_template_fetches_only_what_is_missing(self, templates, isolated_config):
        (isolated_config["models"] / "vae").mkdir()
        (isolated_config["models"] / "vae" / "inner.safetensors").write_bytes(b"x")
        tool = capture_tool(register_models, "comfy_models")
        calls = []

        async def fake_download(url, dest, sha256=None, headers=None):
            calls.append((url, dest, sha256))
            return {"ok": True, "path": str(dest), "size_mb": 1.0, "verified": bool(sha256)}

        with patch("comfyops_mcp.tools.models_tool._download_file", new=fake_download):
            result = await tool(operation="download_template", template="image_klein")
        assert result["success"] is True
        assert calls == [
            (URL + "base.safetensors", isolated_config["models"] / "diffusion_models" / "base.safetensors", None)
        ]
        assert [m["status"] for m in result["models"]] == ["downloaded", "already_installed"]

    async def test_generate_runs_a_ready_template_with_traced_params(self, templates, isolated_config):
        canvas = {
            "nodes": [
                {"id": 1, "type": "CLIPTextEncode", "mode": 0, "widgets_values": ["old"], "inputs": []},
                {
                    "id": 2,
                    "type": "BasicGuider",
                    "mode": 0,
                    "inputs": [{"name": "conditioning", "type": "CONDITIONING", "link": 5}],
                },
            ],
            "links": [[5, 1, 0, 2, 0, "CONDITIONING"]],
        }
        (templates / "3d_trellis.json").write_text(json.dumps(canvas), encoding="utf-8")
        info = {
            "CLIPTextEncode": {"input": {"required": {"text": ["STRING", {}]}}, "output": ["CONDITIONING"]},
            "BasicGuider": {"input": {"required": {"conditioning": ["CONDITIONING", {}]}}, "output": ["GUIDER"]},
        }
        queued = {}

        async def fake_queue(api_wf):
            queued["wf"] = api_wf
            return {"ok": True, "prompt_id": "p1"}

        vram = AsyncMock()
        tool = capture_tool(register_generate, "comfy_generate")
        base = "comfyops_mcp.tools.generate."
        with (
            patch(
                base + "ensure_comfyui_running", new=AsyncMock(return_value={"ok": True, "comfyui_version": "0.46.0"})
            ),
            patch(base + "check_vram", new=vram),
            patch(base + "get_object_info", new=AsyncMock(return_value={"ok": True, "object_info": info})),
            patch(base + "ensure_workflow_nodes", new=AsyncMock(return_value={"valid": True})),
            patch(base + "queue_prompt", new=fake_queue),
            patch(base + "wait_for_result", new=AsyncMock(return_value={"ok": True, "outputs": []})),
        ):
            result = await tool(operation="image", workflow_id="3d_trellis", prompt="a red chair", seed=3)
        assert result["success"] is True
        assert queued["wf"]["1"]["inputs"]["text"] == "a red chair"
        assert result["applied"]["prompt"] is True
        vram.assert_not_awaited()
