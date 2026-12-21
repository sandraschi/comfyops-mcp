# Installer smoke test: install -> launch -> walk every page -> prove the backend
# saw the requests -> uninstall. Drives the real desktop, so it needs an
# interactive Windows session. Writes cua-reports\cua-result.json for the release gate.
$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $repoRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "No venv python at $python - run 'uv sync --group dev' first." }
$env:MCP_CENTRAL_DOCS = Join-Path (Split-Path -Parent $repoRoot) "mcp-central-docs"
& $python scripts/cua-smoke.py --config scripts/cua-nsis-config.json
exit $LASTEXITCODE
