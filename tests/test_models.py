"""Tests for comfy_models portmanteau."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from comfyops_mcp.tools.models_tool import register_tools
from tests.conftest import capture_tool


@pytest.fixture
def tool():
    return capture_tool(register_tools, "comfy_models")


class TestListInstalled:
    async def test_lists_files(self, tool, isolated_config):
        result = await tool(operation="list_installed")
        assert result["success"] is True
        assert result["count"] >= 2
        assert all(m["size_mb"] > 0 for m in result["models"])
        names = {m["name"] for m in result["models"]}
        assert "flux_test" in names


class TestCheckVram:
    async def test_ok(self, tool, isolated_config, mock_comfy_client):
        result = await tool(operation="check_vram", model_vram_gb=4.0)
        assert result["success"] is True
        assert result["vram_free"] >= 4.0

    async def test_offline(self, tool, isolated_config):
        with patch(
            "comfyops_mcp.tools.models_tool.check_vram",
            new_callable=AsyncMock,
            return_value={"ok": False, "error": "down", "vram_free": 0, "required": 4.0},
        ):
            result = await tool(operation="check_vram")
        assert result["success"] is False
        assert result["error_type"] == "vram"
        assert result["vram_free"] == 0


class TestHealth:
    async def test_ok(self, tool, isolated_config, mock_comfy_client):
        result = await tool(operation="health")
        assert result["success"] is True
        assert result["comfyui_version"] == "0.3.0"
        assert result["vram_total_gb"] == 24.0

    async def test_offline(self, tool, isolated_config):
        with patch(
            "comfyops_mcp.tools.models_tool.check_health",
            new_callable=AsyncMock,
            return_value={"ok": False, "error": "unreachable"},
        ):
            result = await tool(operation="health")
        assert result["success"] is False
        assert result["error_type"] == "connection"


class TestDownload:
    async def test_requires_args(self, tool, isolated_config):
        result = await tool(operation="download")
        assert result["success"] is False
        assert "requires" in result["error"]

    async def test_rejects_non_allowlisted_subdir(self, tool, isolated_config):
        result = await tool(
            operation="download",
            hf_repo="org/model",
            filename="m.safetensors",
            target="../escape",
        )
        assert result["success"] is False
        assert result["error_type"] == "validation"

    async def test_download_success(self, tool, isolated_config):
        from unittest.mock import AsyncMock, patch

        with patch(
            "comfyops_mcp.tools.models_tool._download_file",
            new=AsyncMock(
                return_value={
                    "ok": True,
                    "path": "/tmp/m.safetensors",
                    "size_bytes": 1024,
                    "size_mb": 0.0,
                    "sha256": "abc",
                    "verified": True,
                }
            ),
        ):
            result = await tool(
                operation="download",
                hf_repo="org/model",
                filename="m.safetensors",
                target="diffusion_models",
                sha256="abc",
            )
        assert result["success"] is True
        assert result["download"]["verified"] is True

    async def test_download_hash_mismatch(self, tool, isolated_config):
        from unittest.mock import AsyncMock, patch

        with patch(
            "comfyops_mcp.tools.models_tool._download_file",
            new=AsyncMock(
                return_value={
                    "ok": False,
                    "error": "sha256 mismatch",
                    "error_type": "hash",
                }
            ),
        ):
            result = await tool(
                operation="download",
                hf_repo="org/model",
                filename="m.safetensors",
                target="vae",
                sha256="deadbeef",
            )
        assert result["success"] is False
        assert result["error_type"] == "hash"

    async def test_download_sends_hf_token(self, tool, isolated_config):
        from unittest.mock import patch

        sent = {}

        async def fake_download(url, dest, sha256=None, headers=None):
            sent["url"] = url
            sent["headers"] = headers
            return {"ok": True, "path": str(dest), "size_bytes": 1, "size_mb": 0.0, "sha256": "x", "verified": True}

        with patch("comfyops_mcp.tools.models_tool._cfg.HF_TOKEN", "hf_test_token"):
            with patch("comfyops_mcp.tools.models_tool._download_file", new=fake_download):
                result = await tool(
                    operation="download",
                    hf_repo="org/model",
                    filename="m.safetensors",
                    target="checkpoints",
                )
        assert result["success"] is True
        assert sent["headers"] == {"Authorization": "Bearer hf_test_token"}

    async def test_download_dest_name(self, tool, isolated_config):
        from unittest.mock import patch

        seen = {}

        async def fake_download(url, dest, sha256=None, headers=None):
            seen["dest"] = str(dest)
            return {"ok": True, "path": str(dest), "size_bytes": 1, "size_mb": 0.0, "sha256": "x", "verified": False}

        with patch("comfyops_mcp.tools.models_tool._download_file", new=fake_download):
            result = await tool(
                operation="download",
                hf_repo="org/model",
                filename="ae.safetensors",
                target="vae",
                dest_name="flux2_ae.safetensors",
            )
        assert result["success"] is True
        assert seen["dest"].endswith("flux2_ae.safetensors")

    async def test_download_with_two_roots_picks_the_one_with_most_free_space(self, tool, tmp_path):
        from collections import namedtuple
        from pathlib import Path
        from unittest.mock import patch

        from comfyops_mcp import config as cfg

        small, big = tmp_path / "small", tmp_path / "big"
        small.mkdir()
        big.mkdir()
        usage = namedtuple("usage", "total used free")
        seen = {}

        async def fake_download(url, dest, sha256=None, headers=None):
            seen["dest"] = Path(dest)
            return {"ok": True, "path": str(dest), "size_bytes": 1, "size_mb": 0.0, "sha256": "x", "verified": False}

        def fake_usage(path):
            return usage(100, 0, 90 if Path(path) == big else 5)

        with (
            patch.object(cfg, "MODELS_DIR", f"{small};{big};{tmp_path / 'missing'}"),
            patch("comfyops_mcp.tools.models_tool.shutil.disk_usage", new=fake_usage),
            patch("comfyops_mcp.tools.models_tool._download_file", new=fake_download),
        ):
            result = await tool(operation="download", hf_repo="org/model", filename="ae.safetensors", target="vae")
        assert result["success"] is True
        assert seen["dest"] == big / "vae" / "ae.safetensors"

    async def test_download_without_an_existing_root_fails_cleanly(self, tool, tmp_path):
        from unittest.mock import AsyncMock, patch

        from comfyops_mcp import config as cfg

        download = AsyncMock()
        with (
            patch.object(cfg, "MODELS_DIR", str(tmp_path / "nope")),
            patch("comfyops_mcp.tools.models_tool._download_file", new=download),
        ):
            result = await tool(operation="download", hf_repo="org/model", filename="ae.safetensors", target="vae")
        assert result["success"] is False
        assert result["error_type"] == "config"
        download.assert_not_awaited()
