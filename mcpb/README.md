# comfyops-mcp (Claude Desktop bundle)

Local image, video and 3D generation through ComfyUI, as tools in Claude Desktop.

This bundle registers the MCP server only. It does not install the dashboard
(use the Windows installer from the same release for that) and it does not
contain ComfyUI or any models. Ask Claude to run `comfy_server` with
`operation="status"`: it reports whether ComfyUI was found and what to do next,
and `operation="install"` installs it.

## Requirements

- Windows with `uv` (the release's `install.ps1` installs it if missing)
- For installing ComfyUI through the tools: `git`
- An NVIDIA GPU is strongly recommended for generation

## Settings and data

Settings are read from `%LOCALAPPDATA%\ai.fleet.comfyops-mcp\.env` (optional; the
variables are listed in `docs/CONFIGURATION.md` of the repository). The library
of generations and projects is kept in the `data` folder next to it, shared with
the desktop app.
