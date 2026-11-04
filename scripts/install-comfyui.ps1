# =============================================================================
# ComfyUI - new-user installer
# =============================================================================
# Installs (or repairs) the ComfyUI that comfyops-mcp drives:
#   git clone -> private venv -> CUDA torch -> ComfyUI requirements -> verify
#
# It does NOT download models (they are multi-GB and license-dependent).
# After this script finishes, use comfy_models/download or civitai-mcp.
#
# Usage:
#   .\scripts\install-comfyui.ps1                      # D:\ComfyUI, CUDA 12.8 wheels
#   .\scripts\install-comfyui.ps1 -ComfyDir 'E:\AI\ComfyUI'
#   .\scripts\install-comfyui.ps1 -CpuOnly             # no NVIDIA GPU
#   .\scripts\install-comfyui.ps1 -InstallPrereqs      # winget git + uv first
#
# Idempotent: re-running repairs a partial install. Nothing is deleted.
# =============================================================================
[CmdletBinding()]
param(
    [string]$ComfyDir = 'D:\ComfyUI',
    [string]$Ref = 'master',
    [string]$TorchIndexUrl = 'https://download.pytorch.org/whl/cu128',
    [switch]$CpuOnly,
    [switch]$InstallPrereqs,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

function Write-Step([string]$Text) { Write-Host "`n== $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "   OK  $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "   !!  $Text" -ForegroundColor Yellow }

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Install-Prereq([string]$WingetId, [string]$CommandName) {
    if (Test-Command $CommandName) { Write-Ok "$CommandName already on PATH"; return }
    if (-not (Test-Command 'winget')) {
        throw "$CommandName is missing and winget is not available. Install $WingetId manually, then re-run."
    }
    Write-Host "   installing $WingetId via winget ..." -ForegroundColor Yellow
    & winget install --id $WingetId --accept-source-agreements --accept-package-agreements --silent
    # A fresh install does not update this process's PATH.
    $env:PATH = [System.Environment]::GetEnvironmentVariable('PATH', 'Machine') + ';' +
                [System.Environment]::GetEnvironmentVariable('PATH', 'User')
    if (-not (Test-Command $CommandName)) {
        throw "$CommandName still not on PATH after winget install. Open a new terminal and re-run."
    }
}

# --- 0. prerequisites -------------------------------------------------------
Write-Step 'Checking prerequisites'
if ($InstallPrereqs) {
    Install-Prereq 'Git.Git' 'git'
    Install-Prereq 'Astral.uv' 'uv'
}
if (-not (Test-Command 'git')) {
    throw "git is not on PATH. Install with 'winget install Git.Git', or re-run with -InstallPrereqs."
}
if (-not (Test-Command 'uv')) {
    throw "uv is not on PATH. Install with 'winget install Astral.uv', or re-run with -InstallPrereqs."
}
Write-Ok ("git {0}" -f ((& git --version) -replace 'git version ', ''))
Write-Ok ("uv {0}" -f ((& uv --version) -replace 'uv ', ''))
if (-not $CpuOnly) {
    $nvidia = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($nvidia) {
        $gpu = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>$null | Select-Object -First 1)
        Write-Ok "GPU: $gpu"
    } else {
        Write-Warn2 'nvidia-smi not found - continuing, but CUDA torch needs an NVIDIA driver. Use -CpuOnly to skip CUDA wheels.'
    }
}

# --- 1. clone ---------------------------------------------------------------
Write-Step "ComfyUI at $ComfyDir"
$mainPy = Join-Path $ComfyDir 'main.py'
if ((Test-Path $mainPy) -and (-not $Force)) {
    Write-Ok 'already installed (main.py present) - reusing'
} else {
    if ((Test-Path $ComfyDir) -and (Get-ChildItem $ComfyDir -Force | Select-Object -First 1)) {
        throw "$ComfyDir exists and is not empty but has no main.py. Move it aside, or pass -Force to clone into it."
    }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $ComfyDir) | Out-Null
    & git clone --depth 1 --branch $Ref https://github.com/comfyanonymous/ComfyUI.git $ComfyDir
    if ($LASTEXITCODE -ne 0) { throw "git clone failed (exit $LASTEXITCODE)." }
    Write-Ok 'cloned'
}

# --- 2. venv ----------------------------------------------------------------
Write-Step 'Python 3.12 virtual environment'
$venvPython = Join-Path $ComfyDir '.venv\Scripts\python.exe'
if (Test-Path $venvPython) {
    Write-Ok 'venv already present - reusing'
} else {
    & uv venv (Join-Path $ComfyDir '.venv') --python 3.12
    if ($LASTEXITCODE -ne 0) { throw "uv venv failed (exit $LASTEXITCODE)." }
    Write-Ok 'venv created'
}

# --- 3. torch ---------------------------------------------------------------
Write-Step 'PyTorch'
if ($CpuOnly) {
    & uv pip install --python $venvPython torch torchvision torchaudio
} else {
    & uv pip install --python $venvPython --index-url $TorchIndexUrl torch torchvision torchaudio
}
if ($LASTEXITCODE -ne 0) { throw "torch install failed (exit $LASTEXITCODE). Try a different -TorchIndexUrl." }
Write-Ok 'torch installed'

# --- 4. ComfyUI requirements ------------------------------------------------
Write-Step 'ComfyUI requirements'
$req = Join-Path $ComfyDir 'requirements.txt'
if (-not (Test-Path $req)) { throw "Missing $req - the clone looks incomplete." }
& uv pip install --python $venvPython -r $req
if ($LASTEXITCODE -ne 0) { throw "requirements install failed (exit $LASTEXITCODE)." }
Write-Ok 'requirements installed'

# --- 5. verify --------------------------------------------------------------
Write-Step 'Verifying the interpreter'
$verify = & $venvPython -c "import sys, torch; print(sys.version.split()[0]); print(torch.__version__); print(torch.version.cuda or 'cpu'); print(torch.cuda.is_available())"
$verify | ForEach-Object { Write-Host "   $_" }
$cudaOk = ($verify[-1] -eq 'True')
if ($CpuOnly) {
    Write-Ok 'CPU build installed (generation will be slow)'
} elseif (-not $cudaOk) {
    Write-Warn2 'torch installed but CUDA is not available. Check the NVIDIA driver, or re-run with -CpuOnly.'
} else {
    Write-Ok 'CUDA available'
}

# --- 6. point comfyops at it ------------------------------------------------
Write-Step 'comfyops-mcp configuration'
$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot '.env'
$envExample = Join-Path $repoRoot '.env.example'
if (-not (Test-Path $envFile)) {
    if (Test-Path $envExample) {
        Copy-Item $envExample $envFile
        Write-Ok '.env created from .env.example'
    } else {
        Write-Warn2 ".env.example missing - create $envFile manually"
    }
} else {
    Write-Ok '.env already exists - left untouched'
}
$modelsDir = Join-Path $ComfyDir 'models'
Write-Host "   minimum settings in ${envFile} (an existing value is never overwritten):" -ForegroundColor Gray
Write-Host "     COMFYOPS_COMFYUI_DIR=$ComfyDir" -ForegroundColor Gray
Write-Host "     COMFYOPS_MODELS_DIR=$modelsDir" -ForegroundColor Gray
if (Test-Path $envFile) {
    $body = Get-Content -Raw $envFile
    $wantDir = "COMFYOPS_COMFYUI_DIR=$ComfyDir"
    $wantModels = "COMFYOPS_MODELS_DIR=$modelsDir"
    if ($body -notmatch '(?m)^COMFYOPS_COMFYUI_DIR=') { Add-Content $envFile "`n$wantDir"; Write-Ok 'set COMFYOPS_COMFYUI_DIR' }
    if ($body -notmatch '(?m)^COMFYOPS_MODELS_DIR=') { Add-Content $envFile "`n$wantModels"; Write-Ok 'set COMFYOPS_MODELS_DIR' }
}

# --- done -------------------------------------------------------------------
Write-Step 'Done'
Write-Host @"
Next steps:
  1. Models (multi-GB, license-dependent - NOT downloaded here):
       MCP tool:  comfy_models(operation="download", ...)   or civitai-mcp (:11124/:11125)
       Manual:    put *.safetensors under $modelsDir\<type>   (checkpoints, diffusion_models, vae, text_encoders)
     Using a SECOND model tree on another drive? Copy
       $ComfyDir\extra_model_paths.yaml.example -> extra_model_paths.yaml
     and point base_path at it. ComfyUI reads both trees.
  2. Start the stack:  .\start.ps1
  3. ComfyUI itself starts on the first generation (or POST /api/comfyui/ensure) - not at launch.
  4. Verify:  http://127.0.0.1:11087/api/health   and   http://127.0.0.1:11088
"@ -ForegroundColor Gray
