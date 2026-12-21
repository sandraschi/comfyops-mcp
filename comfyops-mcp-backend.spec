# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the desktop app's backend (onefile). Built by native/build.ps1.
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

datas = [
    ("workflows", "workflows"),
    ("scripts/install-comfyui.ps1", "scripts"),
]
binaries = []
hiddenimports = [
    "_datetime",
    "_strptime",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "h11",
    "sqlite3",
    # FastMCP 3.4+ auth JWT (joserfc) and its cachetools dependency chain
    "joserfc",
    "joserfc.jwk",
    "joserfc.jwt",
    "cachetools",
]
hiddenimports += collect_submodules("comfyops_mcp")
hiddenimports += collect_submodules("key_value")
hiddenimports += collect_submodules("websockets")

# Packages that read their own metadata or data files at import time.
# mcp.cli needs typer, which is not a dependency: importing it exits the collector.
hiddenimports += collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli"))
for pkg in ("fastmcp", "prefab_ui", "cachetools"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden
for pkg in ("fastmcp", "mcp", "uvicorn", "pydantic", "starlette", "prefab-ui", "httpx", "opentelemetry-api"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

a = Analysis(
    ["run_server.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "numpy.tests", "pytest", "ruff"],
    noarchive=True,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="comfyops-mcp-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
)
