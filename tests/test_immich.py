"""Immich through immich-mcp: what is asked of it, what is refused, and that nothing leaves unasked."""

from __future__ import annotations

import io
from unittest.mock import patch

import httpx
import pytest
from PIL import Image
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from comfyops_mcp import colorize as col
from comfyops_mcp import config as cfg
from comfyops_mcp import immich
from comfyops_mcp.rest_immich import ROUTES

ASSET = "8faa5f24-e11c-4033-8ca3-541dc7c3ada3"
TAGGED = "b455434d-16b5-401b-8e4e-cc174bea361a"


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("L", (40, 30), 120).save(buffer, "JPEG")
    return buffer.getvalue()


@pytest.fixture
def fake_immich(isolated_config):
    """A stand-in for immich-mcp's web backend. `state` records uploads and can switch behaviour."""
    state = {"configured": True, "uploads": [], "upload_reply": None}

    async def health(_request):
        return JSONResponse({"status": "ok", "providers": {"immich_configured": state["configured"]}})

    async def search(request):
        state["query"] = dict(request.query_params)
        return JSONResponse(
            [
                {"id": ASSET, "original_filename": "Car in Wachau 1.tif", "type": "IMAGE", "local_date_time": "1950"},
                {"id": "v1", "original_filename": "clip.mp4", "type": "VIDEO"},
                {"id": "t1", "original_filename": "gone.jpg", "type": "IMAGE", "is_trashed": True},
            ]
        )

    async def info(request):
        if request.path_params["asset_id"] == TAGGED:
            return JSONResponse({"detail": "1 validation error for PhotoInfo"}, status_code=500)
        return JSONResponse({"id": ASSET, "original_filename": "Car in Wachau 1.tif"})

    async def original(_request):
        return Response(_jpeg(), media_type="image/jpeg")

    async def upload(request):
        state["uploads"].append({"album": request.query_params.get("album_name"), "paths": await request.json()})
        return JSONResponse(
            state["upload_reply"]
            or {"uploaded_count": 1, "duplicate_count": 0, "error_count": 0, "uploaded_assets": ["new-1"], "errors": []}
        )

    app = Starlette(
        routes=[
            Route("/api/v1/health", health),
            Route("/api/v1/photos/search", search),
            Route("/api/v1/photos/upload", upload, methods=["POST"]),
            Route("/api/v1/photos/{asset_id}/thumbnail", original),
            Route("/api/v1/photos/{asset_id}/file", original),
            Route("/api/v1/photos/{asset_id}", info),
        ]
    )
    real = httpx.AsyncClient

    def client(**kwargs):
        return real(transport=httpx.ASGITransport(app=app), **kwargs)

    with patch.object(immich.httpx, "AsyncClient", client):
        yield state


async def test_status_says_when_immich_mcp_is_missing_or_has_no_key(fake_immich):
    assert (await immich.status())["ok"] is True
    fake_immich["configured"] = False
    assert (await immich.status())["error_type"] == "immich_not_configured"


async def test_unreachable_is_reported_with_what_to_do(isolated_config):
    with patch.object(cfg, "IMMICH_MCP_URL", "http://127.0.0.1:9"):
        result = await immich.status()
    assert result["error_type"] == "immich_unreachable" and "start.ps1" in result["error"]


async def test_search_keeps_only_pictures_that_are_not_in_the_trash(fake_immich):
    found = await immich.search("  old black and white  ")
    assert [p["id"] for p in found["photos"]] == [ASSET]
    assert fake_immich["query"]["query"] == "old black and white"
    assert (await immich.search(" "))["error_type"] == "validation"


async def test_original_is_saved_under_its_own_name(fake_immich, isolated_config):
    got = await immich.fetch_original(ASSET)
    assert got["filename"] == "Car in Wachau 1.tif"
    assert got["path"] == str(isolated_config["data"] / "colorize_in" / "Car_in_Wachau_1.tif")
    assert (await immich.fetch_original("../../etc"))["error_type"] == "validation"


async def test_original_is_still_fetched_when_the_name_cannot_be_asked(fake_immich):
    # immich-mcp's photo-info route fails for photographs with tagged people.
    assert (await immich.fetch_original(TAGGED))["filename"] == f"{TAGGED}.jpg"
    assert (await immich.fetch_original(TAGGED, "Pilot.jpg"))["filename"] == "Pilot.jpg"


async def test_upload_reports_new_duplicate_and_failed(fake_immich, tmp_path):
    done = await immich.upload(tmp_path / "x_colorized.png")
    assert done["ok"] and done["asset_ids"] == ["new-1"] and done["album"] == "Colorized"
    assert fake_immich["uploads"][0] == {"album": "Colorized", "paths": [str(tmp_path / "x_colorized.png")]}
    fake_immich["upload_reply"] = {"uploaded_count": 0, "duplicate_count": 1, "error_count": 0}
    assert (await immich.upload(tmp_path / "x_colorized.png"))["duplicate"] is True
    fake_immich["upload_reply"] = {"uploaded_count": 0, "error_count": 1, "errors": ["File not found"]}
    assert (await immich.upload(tmp_path / "x_colorized.png"))["error"] == "File not found"


def test_only_a_colorized_result_can_be_sent_to_immich(fake_immich, tmp_path):
    comfy = tmp_path / "ComfyUI"
    (comfy / "output" / "colorized").mkdir(parents=True)
    (comfy / "output" / "colorized" / "a_colorized.png").write_bytes(b"1")
    (comfy / "output" / "private.png").write_bytes(b"1")
    with patch.object(cfg, "COMFYUI_DIR", str(comfy)):
        client = TestClient(Starlette(routes=ROUTES))
        for rel in ("private.png", "colorized/../private.png", "colorized/missing.png", ""):
            assert client.post("/api/immich/upload", json={"rel": rel}).json()["error_type"] == "validation"
        assert fake_immich["uploads"] == []
        assert client.post("/api/immich/upload", json={"rel": "colorized/a_colorized.png"}).json()["ok"] is True
    assert len(fake_immich["uploads"]) == 1


def test_routes_search_and_thumbnail(fake_immich):
    client = TestClient(Starlette(routes=ROUTES))
    assert client.get("/api/immich/status").json()["ok"] is True
    assert len(client.get("/api/immich/search", params={"q": "old"}).json()["photos"]) == 1
    thumb = client.get(f"/api/immich/thumbnail/{ASSET}")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert client.get("/api/immich/thumbnail/not an id").status_code == 404


def test_a_16_bit_tiff_scan_becomes_an_8_bit_png_of_the_same_size(isolated_config, tmp_path):
    scan = tmp_path / "scan.tif"
    Image.new("I;16", (60, 40), 40000).save(scan)
    work = col._working_copy(scan)
    assert work == isolated_config["data"] / "colorize_in" / "scan.png"
    with Image.open(work) as img:
        assert img.size == (60, 40) and img.mode == "L" and img.getpixel((5, 5)) == 40000 // 256
    jpg = tmp_path / "photo.jpg"
    Image.new("L", (8, 8)).save(jpg)
    assert col._working_copy(jpg) == jpg
