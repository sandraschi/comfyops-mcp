# Development

## Setup

```powershell
uv sync
uv run pre-commit install
```

## Commands

```powershell
just dev       # Run the MCP server (stdio)
just test      # Run pytest
just lint      # Ruff check
just fmt       # Ruff format
```

## Project Structure

```
comfyops-mcp/
├── src/comfyops_mcp/
│   ├── server.py              # FastMCP app + tool registrations
│   ├── config.py              # Env var config
│   ├── comfyui_manager.py     # ComfyUI API client + sidecar lifecycle
│   └── tools/
│       ├── generate.py        # comfy_generate portmanteau
│       ├── workflows.py       # comfy_workflows portmanteau
│       ├── models_tool.py     # comfy_models portmanteau
│       ├── library.py         # comfy_library portmanteau
│       ├── agentic.py         # comfy_agentic_assist
│       └── prefab/cards.py    # Prefab UI cards
├── workflows/                 # Curated ComfyUI workflow JSONs
├── web_sota/                  # Vite + React dashboard
└── tests/                     # pytest suite
```

## Adding a Workflow

1. Export your workflow JSON from ComfyUI (Save As → workflow.json)
2. Add `_meta` block with name, description, model_type, and params
3. Place in `workflows/{your-id}.json`
4. Add a `workflows/{your-id}.md` sidecar with human-readable docs
5. Add VRAM estimate to `_MODEL_VRAM_MAP` in `tools/generate.py`
6. Add a test in `tests/test_tools.py`

## Adding a Tool

A new tool module in `tools/` needs:
1. A `register_tools(mcp: FastMCP)` function with `@mcp.tool()` decorators
2. Import in `server.py` `register_tools()`
3. Tests in `tests/`
4. Entry in `docs/TOOLS.md`

## Running from source

The clone, `uv sync`, `scripts\install-comfyui.ps1` and `start.ps1` steps are in
[INSTALL.md](../INSTALL.md). `start.ps1` runs the backend on 11087 and the Vite
dashboard on 11088.

## Packaging a release

Two artifacts, both written to `dist\`:

| Recipe | Output | What it does |
|---|---|---|
| `just build-native` | `comfyops-mcp-<version>-setup.exe` | dashboard build, PyInstaller backend, a smoke run of the frozen backend, Tauri NSIS installer (`native/build.ps1`) |
| `just mcpb-pack` | `comfyops-mcp-<version>.mcpb` | Claude Desktop bundle from `mcpb/` through the fleet pack script |
| `just cua-nsis-test` | `cua-reports\cua-result.json` | installs the setup.exe, opens the app, walks every page, checks the backend saw the requests, uninstalls |
| `just release-gate` | pass or fail | the fleet release gate against `dist\` |

Notes:

- The installed app's backend listens on **11272** (dev uses 11087), so both can run at once.
  The dashboard build for the installer has that address baked in.
- Installed copies (the app and the `.mcpb` bundle) keep settings and the library in
  `%LOCALAPPDATA%\ai.fleet.comfyops-mcp`; a source checkout keeps them in the repo.
- `just cua-nsis-test` drives the real desktop for a few minutes. It needs Tesseract
  (`C:\Program Files\Tesseract-OCR`) and an interactive session, and it uninstalls the app at the end.
- Tag the commit the artifacts were built from, with a clean tree. The smoke test result
  records the installer's sha256, and the gate compares it with the file being shipped.
- Build history, with every failure and its fix, is in [BUILD_LOG.md](../BUILD_LOG.md).
