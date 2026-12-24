# AGENTS.md — comfyops-mcp

## Identity
- **Name**: comfyops-mcp
- **Purpose**: Local generative AI engine — wraps ComfyUI for image/video/upscale/inpaint
- **Stack**: FastMCP 3.4+, httpx, SQLite3, comfyui_manager
- **Ports**: 11086 (ComfyUI), 11087 (backend), 11088 (frontend)
- **Transports**: stdio and streamable HTTP
- **Onboarding**: `docs/ONBOARDING.md` — ComfyUI + models; catalog via civitai-mcp
- **Fleet start**: `mcp-central-docs/starts/comfyops-mcp-start.bat`

## Key Files

| File | Purpose |
|------|---------|
| `src/comfyops_mcp/server.py` | FastMCP app + tool registration |
| `src/comfyops_mcp/comfyui_manager.py` | ComfyUI sidecar lifecycle + API client |
| `src/comfyops_mcp/config.py` | Env var config |
| `src/comfyops_mcp/tools/generate.py` | comfy_generate portmanteau |
| `src/comfyops_mcp/tools/workflows.py` | comfy_workflows portmanteau |
| `src/comfyops_mcp/tools/models_tool.py` | comfy_models portmanteau |
| `src/comfyops_mcp/tools/library.py` | comfy_library portmanteau |
| `src/comfyops_mcp/tools/agentic.py` | comfy_agentic_assist |
| `src/comfyops_mcp/tools/studio.py` | comfy_gpu, comfy_cast |
| `src/comfyops_mcp/gpu.py` | What is on the card; unload and reload, only on request |
| `src/comfyops_mcp/nanobanana.py` | Nano Banana 3 and the spending ledger (`data/spend.sqlite3`) |
| `src/comfyops_mcp/casting.py` | Character briefs, candidates and picks (`data/cast/`) |
| `src/comfyops_mcp/tools/prefab/cards.py` | Prefab UI cards |
| `workflows/` | Curated ComfyUI workflow JSONs |
| `web_sota/` | Vite + React dashboard |

## Tools

| Tool | Ops | Notes |
|------|-----|-------|
| comfy_generate | image, video, model_3d, upscale, inpaint, edit, colorize | Submits workflow JSON, polls result |
| comfy_workflows | list, get, validate, register | Curated workflow depot |
| comfy_models | list_installed, download, check_vram, health | download = HF streaming, sha256 verify, Bearer auth (COMFYOPS_HF_TOKEN) |
| comfy_library | recent, search, record, scan_outputs, import_outputs | SQLite generation history |
| comfy_gpu | status, release, restore | release needs the exact id and confirm=true |
| comfy_cast | list, get, brief, candidates, pick, budget | Nano Banana 3, inside the spending limit |
| comfy_agentic_assist | — | SEP-1577 sampling for multi-step gen |

## Quick Ref
```
uv run python -m comfyops_mcp.server           # stdio
.\start.ps1                                      # full stack
```

## Danger Zones
- Never unload another program's model without the person's yes: other agents use the same card
- comfy_cast candidates cost real money; the limit is set by a person in the dashboard only
- comfy_generate can saturate the GPU for 30-300s — vram_guard prevents OOM
- Workflows execute arbitrary ComfyUI node graphs — trust curated workflows only
- ComfyUI must be installed at COMFYOPS_COMFYUI_DIR (or connected remotely)


## Fleet rules: line endings and branches

- Line endings are LF only (UTF-8, no BOM); only `.bat` and `.cmd` keep CRLF. The repo's
  `.gitattributes` (`* text=auto eol=lf`) and `.editorconfig` enforce this; do not remove or
  loosen them. If a tool wrote CRLF, convert your own files back to LF before committing, and
  never commit a whole-file line-ending diff.
- One trunk: work on the default branch. Do not leave `agent/*`, feature or WIP branches behind.
  If a risky change needs isolation, use a short-lived branch or worktree, rebase it onto the
  trunk, merge it and delete it before you finish.
- Before pushing, `git fetch` and rebase onto the remote trunk. Never force-push the trunk.
- Full rules: `mcp-central-docs/templates/agent_kit/AGENTS.md` and
  `mcp-central-docs/standards/GIT_AND_GITHUB.md`.
