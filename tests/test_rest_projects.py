"""The Projects page's routes: storyboard order, which files are shown, filing and unfiling."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from comfyops_mcp import config as cfg
from comfyops_mcp import projects as prj
from comfyops_mcp.rest_projects import ROUTES
from comfyops_mcp.tools import library


@pytest.fixture
def site(isolated_config, tmp_path):
    """A ComfyUI folder with real files in output and temp, and a client on the routes."""
    comfy = tmp_path / "ComfyUI"
    (comfy / "output" / "3d").mkdir(parents=True)
    (comfy / "temp").mkdir()
    files = {
        "fox": comfy / "output" / "fox.png",
        "clip": comfy / "output" / "clip.mp4",
        "mesh": comfy / "output" / "3d" / "fox.glb",
        "work": comfy / "temp" / "mask.png",
    }
    for path in files.values():
        path.write_bytes(b"12345")
    with patch.object(cfg, "COMFYUI_DIR", str(comfy)):
        yield TestClient(Starlette(routes=ROUTES)), files


def _record(job_id, paths, project_id=None, when=None):
    outputs = [{"filename": p.name, "type": "output", "subfolder": "", "path": str(p)} for p in paths]
    library.record_generation(
        prompt_id=job_id,
        workflow_id="wf",
        prompt_text=f"prompt {job_id}",
        seed=7,
        outputs=outputs,
        project_id=project_id,
    )
    if when:
        with prj._connect() as conn:
            conn.execute("UPDATE generations SET created_at = ? WHERE prompt_id = ?", (when, job_id))


def test_storyboard_is_in_the_order_things_were_made(site):
    client, files = site
    pid = prj.create("Fox short")["project"]["id"]
    _record("later", [files["clip"]], pid, "2026-12-23T02:00:00+00:00")
    _record("first", [files["fox"]], pid, "2026-12-23T01:00:00+00:00")
    board = client.get("/api/projects/Fox short").json()
    assert board["ok"] and board["project"]["generations"] == 2
    assert [f["job_id"] for f in board["frames"]] == ["first", "later"]
    assert [f["files"][0]["kind"] for f in board["frames"]] == ["image", "video"]


def test_only_output_files_still_on_disk_are_shown(site):
    client, files = site
    pid = prj.create("Fox short")["project"]["id"]
    gone = files["fox"].parent / "deleted.png"
    _record("j1", [files["mesh"], files["work"], gone], pid)
    frame = client.get(f"/api/projects/{pid}").json()["frames"][0]
    assert frame["files"] == [{"filename": "fox.glb", "rel": "3d/fox.glb", "kind": "model", "bytes": 5}]
    assert frame["files_missing"] == 1


def test_list_carries_the_first_picture_as_cover(site):
    client, files = site
    pid = prj.create("Fox short")["project"]["id"]
    prj.create("Empty")
    _record("clip", [files["clip"]], pid, "2026-12-23T01:00:00+00:00")
    _record("fox", [files["fox"]], pid, "2026-12-23T02:00:00+00:00")
    listed = {p["name"]: p["cover"] for p in client.get("/api/projects").json()["projects"]}
    assert listed["Fox short"]["rel"] == "fox.png"
    assert listed["Empty"] is None


def test_create_update_delete(site):
    client, _ = site
    made = client.post("/api/projects", json={"name": "Fox short", "description": "winter"}).json()
    assert made["ok"] and made["project"]["description"] == "winter"
    assert client.post("/api/projects", json={"name": "fox SHORT"}).json()["error_type"] == "exists"
    assert client.post("/api/projects", json={}).json()["error_type"] == "validation"
    renamed = client.post("/api/projects/Fox short/update", json={"name": "Fox film"}).json()
    assert renamed["project"]["name"] == "Fox film" and renamed["project"]["description"] == "winter"
    assert client.post("/api/projects/Fox film/delete").json() == {
        "ok": True,
        "deleted": "Fox film",
        "generations_released": 0,
    }
    assert client.get("/api/projects/Fox film").json()["error_type"] == "not_found"


def test_filing_and_unfiling_a_generation_keeps_its_files(site):
    client, files = site
    pid = prj.create("Fox short")["project"]["id"]
    _record("loose", [files["fox"]])
    assert [f["job_id"] for f in client.get("/api/projects/unfiled").json()["frames"]] == ["loose"]
    assert client.post(f"/api/projects/{pid}/add", json={"job_id": "loose"}).json()["project"] == "Fox short"
    assert client.get("/api/projects/unfiled").json()["frames"] == []
    assert client.post(f"/api/projects/{pid}/add", json={"job_id": "nope"}).json()["error_type"] == "not_found"
    assert client.post(f"/api/projects/{pid}/remove", json={"job_id": "loose"}).json()["project"] is None
    assert client.get(f"/api/projects/{pid}").json()["frames"] == []
    assert files["fox"].is_file()
