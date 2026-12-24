# Build log

Running record of installer and bundle builds: what was built, what failed, how it was fixed.
Newest entry first.

## 0.4.0 - 2026-12-24 - GPU and Cast pages

Built with `native/build.ps1` (installer, under PowerShell 7) and `scripts/mcpb-pack.ps1` (bundle).

| Artifact | Size | Notes |
|---|---|---|
| `comfyops-mcp-0.4.0-setup.exe` | 41.3 MB | Tauri 2 NSIS, current-user install |
| `comfyops-mcp-0.4.0.mcpb` | 159 KB | 14 tools, 34 workflows, 153 prompt examples |
| frozen backend inside the installer | 39 MB | PyInstaller onefile |

### Pitfalls audit, changes since 0.3.0 only

The new code is `gpu.py`, `casting.py`, `nanobanana.py`, `rest_studio.py`, `tools/studio.py` and
the GPU and Cast pages. Checked: the new pages call the backend only through `API_BASE`
(`web_sota/src/lib/studio-api.ts`), character pictures load from the address the CSP `img-src`
already allows, the new modules keep their data under `DATA_DIR` and the key in the app's own
`.env`, Pillow and python-dotenv were already dependencies, and the contact sheet uses Pillow's
built-in font, so no font file has to ship. Sections A, C, D, F to J are unchanged.

### Failures and fixes

1. **`native/build.ps1` stops at step 2 under Windows PowerShell 5.1.** With
   `$ErrorActionPreference = 'Stop'`, `taskkill ... 2>&1 | Out-Null` turns taskkill's "process not
   found" line into a terminating error when no leftover backend is running. PowerShell 7 does not.
   The 0.4.0 installer was built by running the script with `pwsh.exe`. Fixed afterwards: the
   three quiet native calls go through `Invoke-Quiet`, which relaxes the preference for that one
   call. Checked under 5.1 and 7 with the function taken from the script; a full build under 5.1
   has not been run since, so steps 2 to 4 are unproven there.
2. **The bundle's pollution check refused `.bak` files in `mcpb\`.** They were my own timestamped
   backups from the version bump. Removed after the bump was committed; the pack then passed.

### Verification

- Frozen backend smoke (inside the build): 14 tools, 34 workflows, answered on a free port.
- Bundle: launch check passed; clean unpacked copy without the repo venv answered over stdio as
  version 0.4.0 with 14 tools.
- Installer smoke test (`scripts/cua-smoke.py` v18): 12 of 12 phases passed. All 10 sidebar pages
  opened, Cast and GPU among them, each different from the last; the backend logged 45 requests
  during the walk; uninstall left no folder and no registry entry.
- Fleet release gate passed against `dist\` before publishing.
- 256 tests pass; ruff, `tsc -b` and `biome ci src/` are clean (Biome: 52 warnings, 0 errors).

### Not tested in the installed app

- No model was unloaded from the GPU page and no pictures were bought on the Cast page; the smoke
  test only opens the pages. The known limits listed under 0.3.0 still apply.

## 0.3.0 - 2026-12-21 - first Windows installer and first Claude Desktop bundle

Built with `native/build.ps1` (installer) and `scripts/mcpb-pack.ps1` (bundle).

| Artifact | Size | Notes |
|---|---|---|
| `comfyops-mcp-0.3.0-setup.exe` | 41.3 MB | Tauri 2 NSIS, current-user install to `%LOCALAPPDATA%\ComfyOps` |
| `comfyops-mcp-0.3.0.mcpb` | 142 KB | 71 files; `uv run` from the bundle, stdio |
| frozen backend inside the installer | 38.9 MB | PyInstaller 6.22.3 onefile, Python 3.13 |

### Pitfalls audit (TAURI_PRODUCTION_PITFALLS.md, Phase 1 A-M) before the build

| Section | State |
|---|---|
| A ports and naming | Installed backend on its own claimed port 11272 (`comfyops-mcp-native` row in WEBAPP_PORTS.md); dev stays on 11087. Identifier `ai.fleet.comfyops-mcp`, main binary `comfyops-mcp-native.exe`, backend only in `native/resources/`. |
| B frontend | Every request goes through `API_BASE` in `web_sota/src/lib/api.ts`; the build bakes `VITE_API_BASE=http://127.0.0.1:11272` and fails if that string is not in the bundle. CSP `connect-src` lists the same address. No relative `fetch('/api...')`. |
| C backend | CORS already listed the three `tauri.localhost` origins. Settings and data move to `%LOCALAPPDATA%\ai.fleet.comfyops-mcp` when frozen (`config.py`). |
| D run_server.py | No `chdir`; HTTP on the port from `PORT`, stdio only on `--stdio` or `MCP_TRANSPORT=stdio`. `_strptime`, `_datetime`, `mcp.types` imported eagerly. |
| E spec | `upx=False`, `pathex=["src"]`, `key_value` and `cachetools` collected, workflows and `install-comfyui.ps1` shipped as data, torch excluded. |
| F Rust spawn | `resources\` first, `\\?\` prefix stripped, `PORT` + `COMFYOPS_MCP_TAURI=1`, `CREATE_NO_WINDOW`, output piped to `backend-spawn.log` in the app log folder, a responsive backend already on the port is reused, otherwise only our own image is cleared from it. |
| G lifecycle | Backend started from `setup()`, stopped with `taskkill /F /T` on `RunEvent::Exit`. |
| H build script | dashboard -> frozen backend -> smoke run of the frozen backend -> NSIS; stray `target\release\comfyops-mcp-backend.exe` removed. No `D:\Dev\Tauri starts` shortcut refresh (not set up for this repo). |
| I NSIS hooks | `native/windows/hooks.nsh` stops both exes before install and uninstall; WebView2 install mode `skip`. |
| J stdio vs spawn | Transport is chosen by flag and environment, never by `isatty()`. |
| K bundle | Packed from `mcpb/` by the fleet script; `.mcpbignore` excludes `web_sota/`, `native` output, `.venv/`, `dist/`. |
| L release assets | setup.exe, versioned and unversioned `.mcpb`, `install.ps1`. The standalone backend exe is not shipped. |
| M release verify | Done by the smoke test below. |

### Failures and fixes

1. **PyInstaller: `collect_all("mcp")` exited the build.** `mcp.cli` imports `typer`, which is not
   a dependency, and calls `sys.exit(1)` on the import error; PyInstaller's submodule collector
   imports every submodule, so the whole build died with `SystemExit: 1`.
   Fix: collect `mcp` with `collect_submodules("mcp", filter=...)` that skips `mcp.cli`.
2. **Smoke test could not have passed against the first build.** The fleet smoke test finds pages
   through sidebar hyperlinks and needs `GET /api/v1/request-log`; the dashboard used `<button>`
   navigation and the backend had no such route. Fix: sidebar entries are `<a>` links, and
   `rest_server.py` has a request counter (pure ASGI middleware) and the route. Found by reading
   the smoke test before running it, so no failed smoke run is on record.
3. **A stray `PORT` in the environment would have turned the Claude Desktop bundle into an HTTP
   server.** `python -m comfyops_mcp` chose HTTP whenever `PORT` was set. Fix: `MCP_TRANSPORT=stdio`
   (set by the bundle manifest) and `--stdio` now win. Checked by starting the unpacked bundle
   with `PORT=9999` set: it answered over stdio.

### Verification

- Frozen backend smoke (inside the build): started from an empty temp folder on a free port,
  `/api/health` reported 0.3.0 and 12 tools, `/api/comfyui/status` and `/api/workflows` answered,
  no traceback.
- Bundle: the fleet pack script's launch check passed; the unpacked bundle was then started exactly
  as its manifest says and called over stdio: 12 tools (same names as the manifest), 33 workflows
  listed, `comfy_server status` found the local ComfyUI.
- Installer smoke test (`scripts/cua-smoke.py` v18, pywinauto): 12 of 12 phases passed on a
  development build of this version: silent install, launch, backend healthy on 11272, window found,
  dashboard showed "Connected", all 8 sidebar pages opened and each looked different from the
  last, the backend logged 16 requests during the walk, uninstall left no folder and no registry
  entry. The dev backend on 11087 kept running throughout.
- 243 tests pass; ruff, `tsc -b` and `biome ci src/` are clean (Biome reports 52 warnings, 0 errors).

### Known limits of this build

- Not code-signed: SmartScreen warns on first run.
- WebView2 is not bundled (`skip`): present on every Windows 11 and current Windows 10.
- Installing ComfyUI from the app needs `git` and `uv` on the PC; the app says so if they are missing.
- Tested on one machine (Windows 11, NVIDIA GPU, ComfyUI already present). The install path on a PC
  without ComfyUI was exercised only as far as the status report, not a full ComfyUI install.
