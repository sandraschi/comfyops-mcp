set windows-shell := ["powershell.exe", "-NoProfile", "-Command"]

default: dev

# --- Dev ---

serve:
    uv run python -m comfyops_mcp.server

dev:
    uv run python -m comfyops_mcp.server

frontend:
    cd web_sota; npx vite --port 11088

http:
    uv run python -m comfyops_mcp.server

# --- Testing ---

test:
    uv run pytest tests/ -q

lint:
    uv run ruff check src/ tests/

fmt:
    uv run ruff format src/ tests/

clean:
    uv run ruff check src/ tests/; uv run ruff format src/ tests/

types:
    cd web_sota; npx tsc --noEmit

lint-green:
    uv run ruff check src/ tests/ --fix
    uv run ruff format src/ tests/

types-green:
    cd web_sota; npx tsc --noEmit

gates-green: lint-green types-green test

ci: lint test types

# --- Screenshots ---

screenshots:
    cd web_sota; npx playwright test --project=screenshots

# --- Sync ---

sync-deps:
    uv sync; cd web_sota; npm install

# Bootstrap: install dev deps + pre-commit hook
bootstrap:
    uv sync --group dev
    uv run pre-commit install
    Write-Host "Pre-commit hooks installed." -ForegroundColor Green
# --- Packaging (release builds; see docs/DEVELOPMENT.md) ---

# Claude Desktop bundle -> dist\comfyops-mcp-<version>.mcpb
mcpb-pack:
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/mcpb-pack.ps1

# Windows installer -> dist\comfyops-mcp-<version>-setup.exe
build-native:
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File native/build.ps1

# Install, walk and uninstall the built installer (needs an interactive desktop)
cua-nsis-test:
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/just/cua-nsis-test.ps1

# Fleet release gate against dist\ (before publishing)
release-gate:
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File ../mcp-central-docs/scripts/check-release-gate.ps1 -Repo . -Local
