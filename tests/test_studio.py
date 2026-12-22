"""GPU hand-over, the spending limit, and casting. No network, no money."""

from __future__ import annotations

import base64
import io
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from PIL import Image

from comfyops_mcp import casting, comfyui_manager, gpu
from comfyops_mcp import nanobanana as nb

QWEN = {"source": "ollama", "id": "qwen:latest", "label": "qwen:latest", "gb": 15.8, "until": None}
CARD = {"name": "RTX 4090", "total_gb": 24.0, "used_gb": 20.0, "free_gb": 4.0, "load_percent": 1}


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(out, "PNG")
    return out.getvalue()


def _answer(pictures: int = 1, usage: dict | None = None) -> httpx.Response:
    blob = {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(_png()).decode()}}
    body = {"candidates": [{"content": {"parts": [blob] * pictures}}], "usageMetadata": usage or {}}
    return httpx.Response(200, json=body)


@pytest.fixture
def paid(isolated_config, monkeypatch):
    """A key, isolated data, and Google replaced by a mock."""
    monkeypatch.setenv("COMFYOPS_GEMINI_KEY", "test-key")
    post = AsyncMock(return_value=_answer())
    with patch.object(httpx.AsyncClient, "post", post):
        yield post


# --- the card -----------------------------------------------------------


async def test_release_needs_a_named_model_and_a_yes():
    state = {"ok": True, "card": CARD, "models": [QWEN], "released": []}
    with (
        patch.object(gpu, "status", AsyncMock(return_value=state)),
        patch.object(gpu, "_unload", AsyncMock(return_value=None)) as unload,
    ):
        assert (await gpu.release([], confirm=True))["error_type"] == "nothing_named"
        asked = await gpu.release([{"source": "ollama", "id": "qwen:latest"}])
        assert asked["error_type"] == "confirm" and asked["would_unload"] == [QWEN]
        gone = await gpu.release([{"source": "ollama", "id": "other"}], confirm=True)
        assert gone["error_type"] == "not_loaded"
        unload.assert_not_awaited()


async def test_release_unloads_only_what_was_named_and_offers_it_back():
    gpu._released.clear()
    other = {**QWEN, "id": "small", "label": "small"}
    before = {"ok": True, "card": CARD, "models": [QWEN, other], "released": []}
    after = {"ok": True, "card": {**CARD, "free_gb": 19.8}, "models": [other], "released": []}
    with (
        patch.object(gpu, "status", AsyncMock(side_effect=[before, after])),
        patch.object(gpu, "_unload", AsyncMock(return_value=None)) as unload,
        patch.object(gpu.asyncio, "sleep", AsyncMock()),
    ):
        result = await gpu.release([{"source": "ollama", "id": "qwen:latest"}], confirm=True)
    unload.assert_awaited_once_with(QWEN)
    assert result["ok"] and result["free_after_gb"] == 19.8
    assert [r["id"] for r in gpu._released] == ["qwen:latest"]


def test_nothing_in_the_code_unloads_language_models_by_itself():
    """gpu.release is reachable from the button route and the confirmed tool call only."""
    from pathlib import Path

    src = Path(gpu.__file__).parent
    callers = {p.name for p in src.rglob("*.py") if "_gpu.release(" in p.read_text(encoding="utf-8")}
    assert callers == {"rest_studio.py", "studio.py"}


async def test_a_kept_model_survives_a_job_and_does_not_block_the_next():
    health = {
        "ok": True,
        "vram_free": 2 * 1024**3,
        "cuda_devices": [{"torch_vram_total": 9 * 1024**3}],
    }
    with (
        patch.object(comfyui_manager, "check_health", AsyncMock(return_value=health)),
        patch.object(comfyui_manager, "free_vram", AsyncMock()) as free,
    ):
        assert not (await comfyui_manager.check_vram(8.0))["ok"]
        comfyui_manager.keep_loaded("flux2-klein-t2i")
        try:
            assert (await comfyui_manager.check_vram(8.0))["ok"]
            await comfyui_manager.free_vram_after_job()
            free.assert_not_awaited()
        finally:
            comfyui_manager.keep_loaded(None)
        await comfyui_manager.free_vram_after_job()
        free.assert_awaited_once()


# --- money --------------------------------------------------------------


async def test_nothing_is_bought_before_a_person_sets_a_limit(paid):
    result = await nb.generate("a girl", "test")
    assert result["error_type"] == "budget"
    paid.assert_not_awaited()


async def test_the_limit_holds_and_the_real_price_is_recorded(paid):
    nb.set_limit(0.15)
    usage = {
        "promptTokenCount": 1000,
        "candidatesTokenCount": 1680,
        "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1680}],
        "thoughtsTokenCount": 200,
    }
    paid.return_value = _answer(usage=usage)
    first = await nb.generate("a girl", "test", size="2K")
    assert first["ok"] and first["usd"] == pytest.approx(0.0504 + 0.0015 + 0.0015, abs=1e-4)
    assert (await nb.generate("a girl", "test", size="2K"))["ok"]
    # 0.107 is spent and the next could cost 0.07: refused before it is sent.
    assert (await nb.generate("a girl", "test", size="2K"))["error_type"] == "budget"
    assert paid.await_count == 2


async def test_a_timeout_keeps_its_price_booked_and_is_not_retried(paid):
    nb.set_limit(1.0)
    paid.side_effect = httpx.ReadTimeout("slow")
    assert (await nb.generate("a girl", "test"))["error_type"] == "timeout"
    assert paid.await_count == 1
    assert nb.budget()["spent_usd"] == pytest.approx(nb.worst_case("2K"))


async def test_a_refused_request_costs_nothing(paid):
    nb.set_limit(1.0)
    paid.return_value = httpx.Response(403, json={"error": {"message": "billing is off"}})
    result = await nb.generate("a girl", "test")
    assert "billing is off" in result["error"]
    assert nb.budget()["spent_usd"] == 0


async def test_the_key_never_leaves_the_header(paid):
    nb.set_limit(1.0)
    await nb.generate("a girl", "test")
    assert "test-key" not in str(paid.await_args.kwargs["json"]) and "test-key" not in str(paid.await_args.args)
    assert "test-key" not in str(nb.budget())


async def test_a_key_is_kept_only_when_google_accepts_it(isolated_config, tmp_path, monkeypatch):
    monkeypatch.setattr(nb._cfg, "HOME_DIR", tmp_path)
    monkeypatch.setenv(nb._KEY_NAME, "")
    get = AsyncMock(return_value=httpx.Response(400, json={}))
    with patch.object(httpx.AsyncClient, "get", get):
        assert (await nb.save_key("bad"))["error_type"] == "bad_key"
        assert not (tmp_path / ".env").exists()
        get.return_value = httpx.Response(200, json={})
        saved = await nb.save_key(" good-key ")
    assert saved["ok"] and "good-key" not in str(saved)
    assert (tmp_path / ".env").read_text(encoding="utf-8").strip() == f"{nb._KEY_NAME}=good-key"


# --- casting ------------------------------------------------------------

VARIANTS = [{"id": "a", "look": "long hair"}, {"id": "b", "title": "Bob", "look": "short hair"}]


async def test_a_round_buys_each_picture_once_and_the_pick_becomes_the_master(paid):
    nb.set_limit(1.0)
    made = casting.save_brief("kite-girl", "Kite Girl", "A young woman.", VARIANTS)
    assert made["missing"] == 2
    result = await casting.make_candidates("kite-girl")
    assert result["ok"] and paid.await_count == 2 and result["character"]["contact"]
    assert (await casting.make_candidates("kite-girl"))["error_type"] == "nothing_to_do"
    assert paid.await_count == 2
    picked = casting.pick("kite-girl", "b")
    assert picked["picked"] == "b"
    assert casting.picture_path("kite-girl", "master.png")
    assert casting.pick("kite-girl", "z")["error_type"] == "not_found"


async def test_a_round_that_does_not_fit_the_limit_buys_nothing(paid):
    nb.set_limit(0.10)
    casting.save_brief("kite-girl", "Kite Girl", "A young woman.", VARIANTS)
    assert (await casting.make_candidates("kite-girl"))["error_type"] == "budget"
    paid.assert_not_awaited()


def test_files_outside_the_character_are_not_served(isolated_config):
    casting.save_brief("kite-girl", "Kite Girl", "", VARIANTS)
    assert casting.picture_path("kite-girl", "../../library.sqlite3") is None
    assert casting.picture_path("kite-girl", "brief.json") is None
    with pytest.raises(ValueError, match="lower-case"):
        casting.folder("../x")
