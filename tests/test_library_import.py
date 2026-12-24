"""Importing ComfyUI's existing output files: what is found, what is read, what is left alone."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from starlette.applications import Starlette
from starlette.testclient import TestClient

from comfyops_mcp import config as cfg
from comfyops_mcp import library_import as li
from comfyops_mcp import projects as prj
from comfyops_mcp.rest_import import ROUTES
from comfyops_mcp.tools import library

GRAPH = {
    "3": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sub\\sd_v1-5.safetensors"}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"text": "a red fox in snow", "clip": ["3", 1]}},
    "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry", "clip": ["3", 1]}},
    "7": {
        "class_type": "KSampler",
        "inputs": {"model": ["3", 0], "seed": 42, "positive": ["4", 0], "negative": ["5", 0]},
    },
}


def _png(path, graph=None):
    info = PngInfo()
    if graph is not None:
        info.add_text("prompt", json.dumps(graph))
    Image.new("RGB", (4, 4), "red").save(path, pnginfo=info)


@pytest.fixture
def comfy(isolated_config, tmp_path):
    """A ComfyUI folder with a PNG that carries a graph, one that does not, a video and a temp file."""
    root = tmp_path / "ComfyUI"
    (root / "output" / "video").mkdir(parents=True)
    (root / "temp").mkdir()
    _png(root / "output" / "fox.png", GRAPH)
    _png(root / "output" / "plain.png")
    (root / "output" / "video" / "clip.mp4").write_bytes(b"12345")
    (root / "output" / "notes.txt").write_text("not media")
    (root / "output" / "empty.png").write_bytes(b"")
    _png(root / "temp" / "work.png", GRAPH)
    with patch.object(cfg, "COMFYUI_DIR", str(root)):
        yield root


def _rows():
    with prj._connect() as conn:
        return {r["prompt"] or r["outputs"]: dict(r) for r in conn.execute("SELECT * FROM generations")}


def test_scan_counts_only_unknown_media_in_the_output_folder(comfy):
    found = li.scan()
    assert found["new_files"] == 3
    assert found["by_kind"] == {"image": 2, "video": 1}
    assert found["in_library"] == 0


def test_prompt_seed_and_model_come_from_the_png(comfy):
    result = li.run()
    assert result["ok"] and result["imported"] == 3
    assert (result["with_prompt"], result["without_prompt"]) == (1, 2)
    fox = _rows()["a red fox in snow"]
    assert fox["seed"] == 42 and fox["model"] == "sd_v1-5"
    assert fox["workflow_id"] == li.IMPORT_WORKFLOW_ID
    assert json.loads(fox["params"]) == {"imported": True, "graph_in_file": True}
    assert json.loads(fox["outputs"])[0]["path"] == str(comfy / "output" / "fox.png")


def test_files_without_a_graph_keep_name_and_date_only(comfy):
    li.run()
    with prj._connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM generations WHERE prompt = ''")]
    assert sorted(json.loads(r["outputs"])[0]["filename"] for r in rows) == ["clip.mp4", "plain.png"]
    clip = next(r for r in rows if "clip.mp4" in r["outputs"])
    assert json.loads(clip["outputs"])[0]["subfolder"] == "video"
    assert json.loads(clip["params"])["graph_in_file"] is False
    assert clip["seed"] is None and clip["model"] == ""


def test_a_second_import_adds_nothing(comfy):
    li.run()
    assert li.run()["imported"] == 0
    assert li.scan()["new_files"] == 0


def test_files_the_library_already_lists_are_skipped(comfy):
    fox = comfy / "output" / "fox.png"
    library.record_generation(
        prompt_id="made-here",
        workflow_id="sd15-t2i",
        prompt_text="x",
        seed=1,
        outputs=[{"filename": fox.name, "type": "output", "subfolder": "", "path": str(fox)}],
    )
    assert li.scan()["new_files"] == 2
    assert li.run()["imported"] == 2


def test_import_changes_no_file(comfy):
    before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in comfy.rglob("*") if p.is_file()}
    li.run()
    assert before == {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in comfy.rglob("*") if p.is_file()}


def test_missing_output_folder_is_reported(isolated_config, tmp_path):
    with patch.object(cfg, "COMFYUI_DIR", str(tmp_path / "nowhere")):
        assert li.scan()["output_dir_exists"] is False
        result = li.run()
    assert result["ok"] is False and result["error_type"] == "no_output_dir"


def test_prompt_behind_a_guider_and_a_seed_too_big_to_store():
    graph = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "flux.safetensors"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "a lighthouse"}},
        "3": {"class_type": "FluxGuidance", "inputs": {"conditioning": ["2", 0], "guidance": 3.5}},
        "4": {"class_type": "BasicGuider", "inputs": {"conditioning": ["3", 0]}},
        "5": {"class_type": "RandomNoise", "inputs": {"noise_seed": 2**64 - 1}},
    }
    assert li.read_graph(graph) == {"prompt": "a lighthouse", "seed": None, "model": "flux"}


def test_routes_scan_then_import(comfy):
    client = TestClient(Starlette(routes=ROUTES))
    assert client.get("/api/library/import").json()["new_files"] == 3
    done = client.post("/api/library/import").json()
    assert done["ok"] and done["imported"] == 3
    assert client.get("/api/library/import").json()["in_library"] == 3
