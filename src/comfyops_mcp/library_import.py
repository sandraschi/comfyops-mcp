"""Bring files ComfyUI already wrote into the library.

The library only learns about a generation when ComfyOps runs it. Files made in
ComfyUI's own editor, or before ComfyOps was installed, sit in ComfyUI's output
folder and are unknown to it. This module finds those files and adds one library
entry per file.

ComfyUI stores the graph it ran inside every PNG it saves. Prompt, seed and model
are read from there. Other file types (video, 3D, audio, JPEG) are imported with
file name and date only, because nothing is read from them.

Nothing is copied, moved or changed on disk. An entry points at the file where it is.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from comfyops_mcp import config as _cfg
from comfyops_mcp.tools import library

IMPORT_WORKFLOW_ID = "imported"

KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif"},
    "video": {".mp4", ".webm", ".mov"},
    "model": {".glb", ".gltf"},
    "audio": {".mp3", ".wav", ".flac", ".ogg"},
}
_SUFFIXES = set().union(*KINDS.values())
_TEXT_KEYS = ("text", "prompt", "prompt_text", "text_g", "t5xxl", "string", "value")
_PASS_KEYS = ("conditioning", "positive", "conditioning_1", "conditioning_to")
_SEED_KEYS = ("seed", "noise_seed")
_MODEL_KEYS = ("ckpt_name", "unet_name", "model_name")
_MAX_SEED = 2**63 - 1


def kind_of(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return next((kind for kind, suffixes in KINDS.items() if suffix in suffixes), "file")


def output_dir() -> Path:
    return Path(_cfg.COMFYUI_DIR) / "output"


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _known_paths(conn: sqlite3.Connection) -> set[str]:
    known = set()
    for (raw,) in conn.execute("SELECT outputs FROM generations"):
        try:
            outputs = json.loads(raw or "[]")
        except ValueError:
            continue
        for out in outputs:
            if isinstance(out, dict) and out.get("path"):
                known.add(_key(out["path"]))
    return known


def _new_files(conn: sqlite3.Connection) -> list[Path]:
    """Media files in the output folder that no library entry lists, oldest first."""
    root = output_dir()
    if not root.is_dir():
        return []
    known = _known_paths(conn)
    found = []
    for path in root.rglob("*"):
        if path.suffix.lower() in _SUFFIXES and path.is_file() and path.stat().st_size > 0 and _key(path) not in known:
            found.append(path)
    return sorted(found, key=lambda p: p.stat().st_mtime)


def _is_link(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and isinstance(value[1], int)


def _text_behind(graph: dict, link: list, depth: int = 0) -> str:
    """The prompt text a conditioning link leads back to."""
    node = graph.get(str(link[0]))
    if not isinstance(node, dict) or depth > 6:
        return ""
    inputs = node.get("inputs") or {}
    for key in (*_TEXT_KEYS, *_PASS_KEYS):
        value = inputs.get(key)
        if key in _TEXT_KEYS and isinstance(value, str) and value.strip():
            return value.strip()
        if _is_link(value):
            text = _text_behind(graph, value, depth + 1)
            if text:
                return text
    return ""


def read_graph(graph: dict) -> dict:
    """Prompt, seed and model from an API-format graph. Missing parts stay empty; an unknown seed is None."""
    nodes = {k: v for k, v in graph.items() if isinstance(v, dict) and isinstance(v.get("inputs"), dict)}
    prompt = ""
    for node in nodes.values():
        link = node["inputs"].get("positive")
        if not _is_link(link) and "Guider" in str(node.get("class_type", "")):
            link = node["inputs"].get("conditioning")
        if _is_link(link):
            prompt = _text_behind(nodes, link)
            if prompt:
                break
    if not prompt:
        # Nodes that call a hosted model take the prompt directly.
        for node in nodes.values():
            for key in ("prompt", "prompt_text"):
                value = node["inputs"].get(key)
                if isinstance(value, str) and value.strip():
                    prompt = value.strip()
                    break
            if prompt:
                break

    def first(keys: tuple[str, ...], wanted: type):
        for node in nodes.values():
            for key in keys:
                value = node["inputs"].get(key)
                if isinstance(value, wanted) and not isinstance(value, bool) and value != "":
                    return value
        return None

    seed = first(_SEED_KEYS, int)
    model = first(_MODEL_KEYS, str)
    return {
        "prompt": prompt,
        "seed": seed if seed is not None and 0 <= seed <= _MAX_SEED else None,
        "model": Path(model.replace("\\", "/")).stem if model else "",
    }


def read_embedded(path: Path) -> dict | None:
    """What ComfyUI stored in a PNG, or None when the file carries no graph."""
    if path.suffix.lower() != ".png":
        return None
    try:
        from PIL import Image

        with Image.open(path) as img:
            raw = img.info.get("prompt")
        graph = json.loads(raw) if isinstance(raw, str) else None
    except (OSError, ValueError):
        return None
    return read_graph(graph) if isinstance(graph, dict) else None


def scan() -> dict:
    """Count the files in ComfyUI's output folder that the library does not know."""
    root = output_dir()
    library._init_db()
    with sqlite3.connect(str(library._db_path())) as conn:
        in_library = conn.execute("SELECT COUNT(*) FROM generations").fetchone()[0]
        files = _new_files(conn)
    by_kind: dict[str, int] = {}
    for path in files:
        by_kind[kind_of(path.name)] = by_kind.get(kind_of(path.name), 0) + 1
    return {
        "ok": True,
        "output_dir": str(root),
        "output_dir_exists": root.is_dir(),
        "new_files": len(files),
        "by_kind": by_kind,
        "in_library": in_library,
    }


def run(limit: int = 5000) -> dict:
    """Add one library entry per unknown file. Running it again adds nothing twice."""
    root = output_dir()
    if not root.is_dir():
        return {
            "ok": False,
            "error": f"ComfyUI's output folder was not found at {root}.",
            "error_type": "no_output_dir",
        }
    library._init_db()
    imported = with_prompt = 0
    with sqlite3.connect(str(library._db_path())) as conn:
        files = _new_files(conn)
        for path in files[:limit]:
            rel = path.relative_to(root)
            found = read_embedded(path)
            meta = found or {"prompt": "", "seed": None, "model": ""}
            output = {
                "filename": path.name,
                "type": "output",
                "subfolder": rel.parent.as_posix() if rel.parent != Path(".") else "",
                "path": str(path),
            }
            params = {"imported": True, "graph_in_file": found is not None}
            cur = conn.execute(
                "INSERT OR IGNORE INTO generations "
                "(prompt_id, workflow_id, prompt, seed, model, params, outputs, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "import-" + hashlib.sha1(rel.as_posix().lower().encode()).hexdigest()[:20],
                    IMPORT_WORKFLOW_ID,
                    meta["prompt"],
                    meta["seed"],
                    meta["model"],
                    json.dumps(params),
                    json.dumps([output]),
                    datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                ),
            )
            imported += cur.rowcount
            with_prompt += 1 if cur.rowcount and meta["prompt"] else 0
    left = max(0, len(files) - limit)
    return {
        "ok": True,
        "imported": imported,
        "with_prompt": with_prompt,
        "without_prompt": imported - with_prompt,
        "left": left,
        "message": (
            f"Imported {imported} file(s): {with_prompt} with the prompt read from the file, "
            f"{imported - with_prompt} with file name and date only."
            + (f" {left} more remain; run the import again." if left else "")
        ),
    }
