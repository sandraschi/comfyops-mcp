#Requires -Version 5.1
# Shim: the canonical pack pipeline lives in mcp-central-docs (never vendored, so fixes apply fleet-wide).
$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$central = Join-Path (Split-Path -Parent $RepoRoot) 'mcp-central-docs\scripts\fleet-mcpb-pack.ps1'
if (-not (Test-Path $central)) { throw "Canonical pack script missing: $central (clone mcp-central-docs next to this repo)" }

# The server reads two things from beside src\: the curated workflows and the
# ComfyUI installer. Stage only tracked files, fresh each run (both folders are
# build artifacts under mcpb\, gitignored like mcpb\src).
$stageFlows = Join-Path $RepoRoot 'mcpb\workflows'
$stageScripts = Join-Path $RepoRoot 'mcpb\scripts'
foreach ($dir in @($stageFlows, $stageScripts)) {
    if (Test-Path $dir) { Remove-Item -Recurse -Force $dir }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}
$tracked = @(& git -C $RepoRoot ls-files -- 'workflows/*.json')
if ($tracked.Count -eq 0) { throw 'No tracked workflows\*.json to stage' }
foreach ($rel in $tracked) { Copy-Item (Join-Path $RepoRoot $rel) $stageFlows -Force }
Copy-Item (Join-Path $RepoRoot 'scripts\install-comfyui.ps1') $stageScripts -Force
Write-Host "staged $($tracked.Count) workflows + install-comfyui.ps1 into mcpb\"

& $central -RepoRoot $RepoRoot
$code = $LASTEXITCODE
Remove-Item -Recurse -Force $stageFlows, $stageScripts -ErrorAction SilentlyContinue
if ($code -ne 0) { exit $code }

# Release contract name ({repo}-{version}.mcpb); the pack script writes <name>-v<ver>.mcpb.
$manifest = Get-Content (Join-Path $RepoRoot 'mcpb\manifest.json') -Raw | ConvertFrom-Json
$dist = Join-Path $RepoRoot 'dist'
Copy-Item (Join-Path $dist "$($manifest.name)-v$($manifest.version).mcpb") (Join-Path $dist "$($manifest.name)-$($manifest.version).mcpb") -Force
Write-Host "release asset: dist\$($manifest.name)-$($manifest.version).mcpb"
exit 0
