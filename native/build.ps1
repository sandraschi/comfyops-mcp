#Requires -Version 5.1
<#
.SYNOPSIS
Build the ComfyOps Windows installer: dashboard -> frozen backend -> Tauri NSIS.

Output: dist\comfyops-mcp-<version>-setup.exe (version from native\tauri.conf.json).
Every step is gated; a step that produced nothing fails the build.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$RepoName = 'comfyops-mcp'
$BackendExeName = "$RepoName-backend.exe"
$ResourceDir = Join-Path $PSScriptRoot 'resources'
$DistDir = Join-Path $Root 'dist'
$WebDir = Join-Path $Root 'web_sota'
New-Item -ItemType Directory -Force -Path $ResourceDir, $DistDir | Out-Null

$conf = Get-Content (Join-Path $PSScriptRoot 'tauri.conf.json') -Raw | ConvertFrom-Json
$Version = $conf.version
# The installed app's port: one place in Rust, read from there so nothing drifts.
$rustText = Get-Content (Join-Path $PSScriptRoot 'src\backend.rs') -Raw
$portMatch = [regex]::Match($rustText, 'const BACKEND_PORT: u16 = (\d+);')
if (-not $portMatch.Success) { throw 'BACKEND_PORT not found in native\src\backend.rs' }
$NativePort = $portMatch.Groups[1].Value
$ApiBase = "http://127.0.0.1:$NativePort"
if ($conf.app.security.csp -notmatch [regex]::Escape($ApiBase)) { throw "tauri.conf.json CSP does not allow $ApiBase" }

Write-Host "=== $RepoName $Version installer build (backend port $NativePort) ===" -ForegroundColor Cyan

function Invoke-Quiet {
    # Run a native command and discard its output. Windows PowerShell 5.1 turns a redirected
    # stderr line into a terminating error under 'Stop' (taskkill's "process not found" ended
    # the 0.4.0 build), so the preference is relaxed for this one call. $LASTEXITCODE is kept.
    param([Parameter(Mandatory)][scriptblock]$Command)
    $ErrorActionPreference = 'Continue'
    & $Command 2>&1 | Out-Null
}

function Stop-BackendLeftovers {
    # Only our own image name, never a blind kill by port.
    Invoke-Quiet { & taskkill.exe /F /T /IM $BackendExeName }
}

# --- 1. Dashboard, with the installed app's backend address baked in -------------------
Write-Host '-> [1/4] Dashboard build' -ForegroundColor Yellow
Push-Location $WebDir
try {
    if (-not (Test-Path 'node_modules')) {
        & npm ci
        if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
    }
    $env:VITE_API_BASE = $ApiBase
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Dashboard build failed (tsc or vite)' }
} finally {
    Remove-Item Env:\VITE_API_BASE -ErrorAction SilentlyContinue
    Pop-Location
}
$indexHtml = Join-Path $WebDir 'dist\index.html'
if (-not (Test-Path $indexHtml)) { throw 'web_sota\dist\index.html missing after the build' }
$jsFiles = @(Get-ChildItem (Join-Path $WebDir 'dist\assets') -Filter '*.js')
if ($jsFiles.Count -lt 2) { throw 'Dashboard bundle is not code-split (the WebView needs chunks)' }
$baked = @($jsFiles | Where-Object { (Get-Content $_.FullName -Raw).Contains($ApiBase) })
if ($baked.Count -eq 0) { throw "Dashboard bundle does not contain $ApiBase - it would call the wrong backend" }
Write-Host "   OK  $($jsFiles.Count) chunks, API base $ApiBase" -ForegroundColor Green

# --- 2. Frozen backend (PyInstaller from the project venv, never `uv run pyinstaller`) -
Write-Host '-> [2/4] Frozen backend' -ForegroundColor Yellow
Push-Location $Root
try {
    $pyiExe = Join-Path $Root '.venv\Scripts\pyinstaller.exe'
    if (-not (Test-Path $pyiExe)) {
        & uv sync --group dev --group build
        if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }
    }
    if (-not (Test-Path $pyiExe)) { throw "pyinstaller is not in the project venv ($pyiExe)" }
    Stop-BackendLeftovers
    Remove-Item (Join-Path $DistDir $BackendExeName) -Force -ErrorAction SilentlyContinue
    & $pyiExe (Join-Path $Root "$RepoName-backend.spec") --clean --noconfirm
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
$backendExe = Join-Path $DistDir $BackendExeName
if (-not (Test-Path $backendExe)) { throw "PyInstaller produced no $backendExe" }
$backendMb = [math]::Round((Get-Item $backendExe).Length / 1MB, 1)
if ($backendMb -lt 5) { throw "Backend exe is $backendMb MB - a runt, PyInstaller missed the dependencies" }

# Smoke: the frozen exe must answer its real routes on a free port, from a
# folder that is not the repo, with data kept out of the user's real folder.
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 0)
$listener.Start(); $smokePort = $listener.LocalEndpoint.Port; $listener.Stop()
$smokeDir = Join-Path ([System.IO.Path]::GetTempPath()) ("comfyops-smoke-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force -Path $smokeDir | Out-Null
$smokeErr = Join-Path $smokeDir 'backend.err.log'
$smokeOut = Join-Path $smokeDir 'backend.out.log'
$savedEnv = @{ PORT = $env:PORT; MCP_PORT = $env:MCP_PORT; COMFYOPS_DATA_DIR = $env:COMFYOPS_DATA_DIR }
$smokeProc = $null
try {
    $env:PORT = "$smokePort"; $env:MCP_PORT = $null; $env:COMFYOPS_DATA_DIR = (Join-Path $smokeDir 'data')
    $smokeProc = Start-Process -FilePath $backendExe -WorkingDirectory $smokeDir -PassThru -WindowStyle Hidden `
        -RedirectStandardError $smokeErr -RedirectStandardOutput $smokeOut
    $health = $null
    $deadline = (Get-Date).AddSeconds(120)
    while ((Get-Date) -lt $deadline -and -not $smokeProc.HasExited -and -not $health) {
        try { $health = Invoke-RestMethod "http://127.0.0.1:$smokePort/api/health" -TimeoutSec 5 } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $health) { throw "Frozen backend did not answer /api/health on $smokePort.`n$(Get-Content $smokeErr -Raw -ErrorAction SilentlyContinue)" }
    if ($health.version -ne $Version) { throw "Frozen backend reports version $($health.version), expected $Version" }
    if ($health.tool_count -lt 10) { throw "Frozen backend registered only $($health.tool_count) tools" }
    $status = Invoke-RestMethod "http://127.0.0.1:$smokePort/api/comfyui/status" -TimeoutSec 30
    if (-not $status.ok) { throw "Frozen backend /api/comfyui/status failed: $($status | ConvertTo-Json -Compress)" }
    $flows = Invoke-RestMethod "http://127.0.0.1:$smokePort/api/workflows" -TimeoutSec 30
    if (@($flows.workflows).Count -lt 1) { throw 'Frozen backend lists no curated workflows - workflows\ was not bundled' }
    $errText = Get-Content $smokeErr -Raw -ErrorAction SilentlyContinue
    if ($errText -match 'Traceback \(most recent call last\)') { throw "Frozen backend logged a traceback:`n$errText" }
    Write-Host "   OK  $backendMb MB, $($health.tool_count) tools, $(@($flows.workflows).Count) workflows, answered on $smokePort" -ForegroundColor Green
} finally {
    # /T: a onefile exe is a bootloader plus the real server as its child.
    if ($smokeProc -and -not $smokeProc.HasExited) { Invoke-Quiet { & taskkill.exe /F /T /PID $smokeProc.Id } }
    foreach ($key in $savedEnv.Keys) {
        if ($null -eq $savedEnv[$key]) { Remove-Item "Env:\$key" -ErrorAction SilentlyContinue } else { Set-Item "Env:\$key" $savedEnv[$key] }
    }
    Start-Sleep -Seconds 1
    Remove-Item -Recurse -Force $smokeDir -ErrorAction SilentlyContinue
}

# --- 3. Embed the backend. .env.example only: a real .env carries secrets. --------------
Write-Host '-> [3/4] Embedding backend' -ForegroundColor Yellow
Copy-Item $backendExe (Join-Path $ResourceDir $BackendExeName) -Force
$envExample = Join-Path $Root '.env.example'
if (-not (Test-Path $envExample)) { throw '.env.example missing - it is the only env file an installer may carry' }
Copy-Item $envExample (Join-Path $ResourceDir '.env.example') -Force
if (Test-Path (Join-Path $ResourceDir '.env')) { throw 'native\resources\.env exists - remove it, never ship a real .env' }

# --- 4. Tauri NSIS bundle ---------------------------------------------------------------
Write-Host '-> [4/4] Tauri NSIS bundle' -ForegroundColor Yellow
$env:Path = "$env:USERPROFILE\.cargo\bin;$env:Path"
$nsisDir = Join-Path $PSScriptRoot 'target\release\bundle\nsis'
Remove-Item (Join-Path $nsisDir '*-setup.exe') -Force -ErrorAction SilentlyContinue
Push-Location $PSScriptRoot
try {
    Invoke-Quiet { & cargo tauri --version }
    if ($LASTEXITCODE -eq 0) { & cargo tauri build --bundles nsis } else { & npx --yes '@tauri-apps/cli@^2' build --bundles nsis }
    if ($LASTEXITCODE -ne 0) { throw "Tauri build failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
# A flat copy next to the release exe would shadow resources\ in a debug run.
Remove-Item (Join-Path $PSScriptRoot "target\release\$BackendExeName") -Force -ErrorAction SilentlyContinue

$built = @(Get-ChildItem $nsisDir -Filter '*-setup.exe' -ErrorAction SilentlyContinue)
if ($built.Count -ne 1) { throw "Expected one installer in $nsisDir, found $($built.Count)" }
$installerMb = [math]::Round($built[0].Length / 1MB, 1)
if ($installerMb -lt 5) { throw "Installer is $installerMb MB - the backend is not inside it" }
$shipName = "$RepoName-$Version-setup.exe"
Copy-Item $built[0].FullName (Join-Path $DistDir $shipName) -Force

Write-Host "=== Build complete: dist\$shipName ($installerMb MB) ===" -ForegroundColor Green
