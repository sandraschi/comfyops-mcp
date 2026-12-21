"""PyInstaller entry point - dual transport for comfyops-mcp.

* default (no flags): HTTP - REST for the dashboard plus MCP at /mcp. This is how
  the desktop app starts it, with PORT set to the installed app's own port.
* ``--stdio`` or ``MCP_TRANSPORT=stdio``: MCP over stdio for an IDE or Claude
  Desktop registration of the installed backend. Stdout carries JSON-RPC only.
"""

import os
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

# PyInstaller lazy-import traps (fleet Tauri protocol): import these eagerly.
import _datetime  # noqa: F401
import _strptime  # noqa: F401

import mcp.types  # noqa: F401  (freeze the mcp bootstrap before fastmcp touches it)

from comfyops_mcp.server import main

# The installed app's port, claimed as comfyops-mcp-native in WEBAPP_PORTS.md.
# The dev stack keeps 11087, so both run side by side.
NATIVE_PORT = "11272"


def _stdio_requested() -> bool:
    return "--stdio" in sys.argv[1:] or os.environ.get("MCP_TRANSPORT", "").lower() == "stdio"


if __name__ == "__main__":
    if _stdio_requested():
        os.environ.pop("MCP_PORT", None)
        os.environ.pop("PORT", None)
        sys.argv = ["comfyops"]
    else:
        port = os.environ.get("MCP_PORT") or os.environ.get("PORT") or NATIVE_PORT
        sys.argv = ["comfyops", "--serve", "--port", str(port)]
    main()
