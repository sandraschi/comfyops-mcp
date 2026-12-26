import os
import string
import sys
from pathlib import Path

from dotenv import load_dotenv

# Installed = the desktop app's frozen backend, or the Claude Desktop bundle
# (its manifest sets COMFYOPS_INSTALLED=1). Otherwise this is a repo checkout.
FROZEN = bool(getattr(sys, "frozen", False))
INSTALLED = FROZEN or os.environ.get("COMFYOPS_INSTALLED") == "1"

# Files shipped with the code (workflows/, scripts/): PyInstaller's unpack
# folder when frozen, else two levels above this package (repo root or bundle root).
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])


def _home_dir() -> Path:
    """Where settings and data live. A checkout keeps them in the repo; an install must not."""
    if not INSTALLED:
        return BUNDLE_DIR
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "ai.fleet.comfyops-mcp" if local else Path.home() / ".comfyops-mcp"


def _installed_comfyui_dir() -> str:
    """An existing ComfyUI in the usual places, else where the install button will put one."""
    places = [Path.home() / "ComfyUI", Path.home() / "Documents" / "ComfyUI"]
    if os.name == "nt":
        places += [Path(f"{letter}:\\ComfyUI") for letter in string.ascii_uppercase[2:]]
    for place in places:
        try:
            if (place / "main.py").exists():
                return str(place)
        except OSError:
            continue
    return str(places[0])


HOME_DIR = _home_dir()

# One source of truth per mode: the repo-root .env in a checkout, the settings
# folder's .env when installed (never a fallback chain).
load_dotenv(HOME_DIR / ".env")

COMFYUI_HOST = os.environ.get("COMFYOPS_COMFYUI_HOST", "127.0.0.1")
COMFYUI_PORT = int(os.environ.get("COMFYOPS_COMFYUI_PORT", "11086"))
COMFYUI_DIR = os.environ.get("COMFYOPS_COMFYUI_DIR") or (_installed_comfyui_dir() if INSTALLED else "D:\\ComfyUI")
COMFYUI_URL = f"http://{COMFYUI_HOST}:{COMFYUI_PORT}"
COMFYUI_API_URL = f"{COMFYUI_URL}/internal"  # ComfyUI API v1 prefix

MODELS_DIR = os.environ.get("COMFYOPS_MODELS_DIR") or (
    os.path.join(COMFYUI_DIR, "models") if INSTALLED else "D:\\ComfyUI\\models"
)
BACKEND_PORT = int(os.environ.get("PORT", "11087"))
DATA_DIR = os.environ.get("COMFYOPS_DATA_DIR") or (
    str(HOME_DIR / "data") if INSTALLED else os.path.join(os.path.dirname(__file__), "..", "..", "data")
)
WORKFLOWS_DIR = os.environ.get("COMFYOPS_WORKFLOWS_DIR") or (
    str(BUNDLE_DIR / "workflows") if INSTALLED else os.path.join(os.path.dirname(__file__), "..", "..", "workflows")
)
if INSTALLED:
    os.makedirs(DATA_DIR, exist_ok=True)

# Official workflow templates. Empty = find them in ComfyUI's own venv.
TEMPLATES_DIR = os.environ.get("COMFYOPS_TEMPLATES_DIR", "")

MAX_QUEUE_SIZE = int(os.environ.get("COMFYOPS_MAX_QUEUE", "5"))
GENERATION_TIMEOUT = int(os.environ.get("COMFYOPS_TIMEOUT", "300"))
COMFYUI_PYTHON = os.environ.get("COMFYOPS_COMFYUI_PYTHON", "")
HF_TOKEN = os.environ.get("COMFYOPS_HF_TOKEN", os.environ.get("HF_TOKEN", ""))
AUTO_INSTALL_NODES = os.environ.get("COMFYOPS_AUTO_INSTALL_NODES", "1") not in ("0", "false", "False", "no")
MANAGER_BOOTSTRAP = os.environ.get("COMFYOPS_MANAGER_BOOTSTRAP", "1") not in ("0", "false", "False", "no")
MANAGER_INSTALL_TIMEOUT = int(os.environ.get("COMFYOPS_MANAGER_INSTALL_TIMEOUT", "600"))

# Prompt refinement LLM (Ollama)
OLLAMA_URL = os.environ.get("COMFYOPS_OLLAMA_URL", "http://127.0.0.1:11434")
LMSTUDIO_URL = os.environ.get("COMFYOPS_LMSTUDIO_URL", "http://127.0.0.1:1234")
# The web backend of immich-mcp; ComfyOps reaches Immich through it and holds no Immich key.
IMMICH_MCP_URL = os.environ.get("COMFYOPS_IMMICH_MCP_URL", "http://127.0.0.1:10839").rstrip("/")
LLM_MODEL = os.environ.get("COMFYOPS_LLM_MODEL", "pdurugyan/qwen3.5-9b-deepseek-v4-flash-Q4_K_M-v_2:latest")
