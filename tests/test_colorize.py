"""Colorizing: the photograph's lightness is kept, only colour is added, and nothing is overwritten."""

from __future__ import annotations

import base64
import io
import json
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image, ImageChops, ImageStat
from starlette.applications import Starlette
from starlette.testclient import TestClient

from comfyops_mcp import colorize as col
from comfyops_mcp import config as cfg
from comfyops_mcp import projects as prj
from comfyops_mcp.rest_colorize import ROUTES


def _grey_photo(path, size=(300, 200)):
    """A grey picture with real structure: a gradient with a bright square."""
    img = Image.linear_gradient("L").resize(size)
    img.paste(230, (40, 40, 120, 120))
    img.convert("RGB").save(path)
    return img


@pytest.fixture
def studio(isolated_config, tmp_path):
    """A ComfyUI folder, a grey scan, and ComfyUI replaced by a stand-in that 'renders' a flat orange picture."""
    comfy = tmp_path / "ComfyUI"
    (comfy / "output").mkdir(parents=True)
    scan = tmp_path / "scans" / "grandma 1952.jpg"
    scan.parent.mkdir()
    _grey_photo(scan)
    rendered = comfy / "output" / "Flux2-Klein_00001_.png"
    # The model answers at another size and with other lightness, as a real one does.
    Image.new("RGB", (512, 512), (230, 120, 20)).save(rendered)
    outputs = [{"filename": rendered.name, "type": "output", "subfolder": "", "path": str(rendered)}]
    stand_ins = {
        "ensure_comfyui_running": AsyncMock(return_value={"ok": True, "comfyui_version": "0.46.0"}),
        "get_object_info": AsyncMock(return_value={"ok": True, "object_info": {}}),
        "upload_image": AsyncMock(return_value={"ok": True, "name": "grandma.jpg"}),
        "queue_prompt": AsyncMock(return_value={"ok": True, "prompt_id": "job-1"}),
        "wait_for_result": AsyncMock(return_value={"ok": True, "outputs": outputs}),
    }
    with (
        patch.object(cfg, "COMFYUI_DIR", str(comfy)),
        patch.multiple(col, **stand_ins),
        patch("comfyops_mcp.tools.generate.resolve_workflow", return_value={"ok": True, "workflow": {}}),
        patch("comfyops_mcp.tools.generate.to_prompt", return_value=({"1": {}}, None)) as to_prompt,
    ):
        yield {"comfy": comfy, "scan": scan, "to_prompt": to_prompt, **stand_ins}


def test_merge_keeps_lightness_and_size_and_adds_colour(tmp_path):
    grey = _grey_photo(tmp_path / "scan.png")
    Image.new("RGB", (640, 640), (230, 120, 20)).save(tmp_path / "model.png")
    size = col.merge_colour(tmp_path / "scan.png", tmp_path / "model.png", tmp_path / "out" / "result.png")
    result = Image.open(tmp_path / "out" / "result.png")
    assert size == result.size == (300, 200)
    lightness = result.convert("YCbCr").split()[0]
    assert ImageStat.Stat(ImageChops.difference(lightness, grey)).mean[0] < 2.5
    r, _g, b = ImageStat.Stat(result).mean
    assert r - b > 40, "the model's orange should be in the result"


async def test_colorize_writes_three_files_and_records_them(studio):
    done = await col.colorize(str(studio["scan"]), hint="her dress was dark green", seed=7)
    assert done["ok"] and done["seed"] == 7 and done["size"] == "300x200"
    folder = studio["comfy"] / "output" / "colorized"
    assert sorted(p.name for p in folder.iterdir()) == ["grandma 1952_colorized.png", "grandma 1952_original.jpg"]
    assert done["colorized"]["subfolder"] == "colorized"
    assert studio["scan"].read_bytes() == (folder / "grandma 1952_original.jpg").read_bytes()
    prompt = studio["to_prompt"].call_args.args[3]
    assert prompt.startswith(col.BASE_PROMPT) and prompt.endswith("her dress was dark green")
    with prj._connect() as conn:
        row = dict(conn.execute("SELECT * FROM generations WHERE prompt_id = 'job-1'").fetchone())
    assert row["workflow_id"] == "colorize" and row["seed"] == 7
    assert [o["filename"] for o in json.loads(row["outputs"])] == [
        "grandma 1952_colorized.png",
        "grandma 1952_original.jpg",
        "Flux2-Klein_00001_.png",
    ]


async def test_a_second_run_overwrites_nothing(studio):
    await col.colorize(str(studio["scan"]))
    studio["queue_prompt"].return_value = {"ok": True, "prompt_id": "job-2"}
    again = await col.colorize(str(studio["scan"]))
    assert again["colorized"]["filename"] == "grandma 1952_2_colorized.png"
    assert len(list((studio["comfy"] / "output" / "colorized").iterdir())) == 4


async def test_the_original_file_is_not_changed(studio):
    before = (studio["scan"].read_bytes(), studio["scan"].stat().st_mtime_ns)
    await col.colorize(str(studio["scan"]))
    assert before == (studio["scan"].read_bytes(), studio["scan"].stat().st_mtime_ns)


async def test_bad_input_is_refused_before_comfyui_is_touched(studio, tmp_path):
    assert (await col.colorize(str(tmp_path / "nowhere.jpg")))["error_type"] == "validation"
    note = tmp_path / "note.txt"
    note.write_text("x")
    assert (await col.colorize(str(note)))["error_type"] == "validation"
    studio["ensure_comfyui_running"].assert_not_called()


async def test_a_failed_generation_writes_nothing(studio):
    studio["wait_for_result"].return_value = {"ok": False, "error": "out of memory"}
    result = await col.colorize(str(studio["scan"]))
    assert result == {"ok": False, "error": "out of memory", "error_type": "generation", "job_id": "job-1"}
    assert not (studio["comfy"] / "output" / "colorized").exists()


def test_route_takes_a_picture_from_the_browser(studio, isolated_config):
    buffer = io.BytesIO()
    Image.new("L", (64, 48), 128).save(buffer, "PNG")
    data = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    client = TestClient(Starlette(routes=ROUTES))
    done = client.post("/api/colorize", json={"name": "..\\..\\old photo.png", "data": data}).json()
    assert done["ok"] and done["size"] == "64x48"
    assert (isolated_config["data"] / "colorize_in" / "old_photo.png").is_file()
    assert client.post("/api/colorize", json={}).json()["error_type"] == "validation"
    assert client.post("/api/colorize", json={"name": "x.exe", "data": data}).json()["ok"] is False
