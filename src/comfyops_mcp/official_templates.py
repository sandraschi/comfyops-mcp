"""Official ComfyUI workflow templates as the workflow depot.

ComfyUI installs the `comfyui-workflow-templates` packages into its own venv:
several hundred canvas workflows with an index (title, tags, size, minimum
ComfyUI version) and, on each loader node, the model files it needs with their
download URLs. This module reads them from disk, so listing works while
ComfyUI is stopped.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from comfyops_mcp import config as _cfg
from comfyops_mcp.ui_graph import BYPASSED, MUTED

logger = logging.getLogger(__name__)

_PACKAGE_DIR = Path("comfyui_workflow_templates_json") / "templates"
_MODEL_SUFFIXES = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".sft")
# ComfyUI reads these folders as one.
_DIR_ALIASES = {
    "diffusion_models": ("diffusion_models", "unet"),
    "unet": ("unet", "diffusion_models"),
    "text_encoders": ("text_encoders", "clip"),
    "clip": ("clip", "text_encoders"),
}
_TEXT_KEYS = ("text", "prompt", "user_prompt", "t5xxl", "clip_l", "text_g", "text_l")

_index_cache: tuple[str, float, list[dict]] | None = None


def templates_dir() -> Path | None:
    """Folder holding index.json and the template files, or None when not installed."""
    override = getattr(_cfg, "TEMPLATES_DIR", "")
    if override:
        path = Path(override)
        return path if (path / "index.json").exists() else None
    comfy = Path(_cfg.COMFYUI_DIR)
    for venv in (".venv", "venv"):
        direct = comfy / venv / "Lib" / "site-packages" / _PACKAGE_DIR
        if (direct / "index.json").exists():
            return direct
        for found in (comfy / venv).glob(f"lib/python*/site-packages/{_PACKAGE_DIR.as_posix()}"):
            if (found / "index.json").exists():
                return found
    return None


def load_index() -> list[dict]:
    """Every template entry, flattened, with its category added. Empty when not installed."""
    global _index_cache
    root = templates_dir()
    if root is None:
        return []
    index_file = root / "index.json"
    mtime = index_file.stat().st_mtime
    if _index_cache and _index_cache[0] == str(index_file) and _index_cache[1] == mtime:
        return _index_cache[2]
    entries = []
    for category in json.loads(index_file.read_text(encoding="utf-8")):
        for entry in category.get("templates") or []:
            entries.append({**entry, "category": category.get("title", ""), "kind": category.get("type", "")})
    _index_cache = (str(index_file), mtime, entries)
    return entries


def summarize(entry: dict) -> dict:
    return {
        "id": entry["name"],
        "title": entry.get("title", entry["name"]),
        "kind": entry.get("kind", ""),
        "category": entry.get("category", ""),
        "tags": entry.get("tags") or [],
        "models": entry.get("models") or [],
        "download_gb": round((entry.get("size") or 0) / 1024**3, 1),
        "min_comfyui_version": entry.get("minComfyUIVersion", ""),
        "runs_locally": bool(entry.get("openSource")),
        "description": (entry.get("description") or "")[:240],
        "tutorial_url": entry.get("tutorialUrl", ""),
    }


def search_templates(
    query: str | None = None, kind: str | None = None, local_only: bool = True, limit: int = 30
) -> list[dict]:
    """Templates matching every word of `query`, most used first.

    kind: image, video, audio, 3d or llm. local_only drops templates that call paid partner APIs.
    """
    words = (query or "").lower().split()
    hits = []
    for entry in load_index():
        if local_only and not entry.get("openSource"):
            continue
        if kind and entry.get("kind") != kind.lower():
            continue
        haystack = " ".join(
            [
                entry["name"],
                entry.get("title", ""),
                entry.get("description", ""),
                entry.get("category", ""),
                *(entry.get("tags") or []),
                *(entry.get("models") or []),
            ]
        ).lower()
        if all(word in haystack for word in words):
            hits.append(entry)
    hits.sort(key=lambda e: e.get("usage") or 0, reverse=True)
    return [summarize(e) for e in hits[: max(1, limit)]]


def get_entry(name: str) -> dict | None:
    return next((e for e in load_index() if e["name"] == name), None)


def load_template(name: str) -> dict | None:
    """The canvas workflow of one template, or None. Only names from the index are read."""
    root = templates_dir()
    if root is None or get_entry(name) is None:
        return None
    path = root / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _active_nodes(workflow: dict):
    """Nodes that take part in a run: not muted, not bypassed, subgraphs entered."""
    subgraphs = {s["id"]: s for s in (workflow.get("definitions") or {}).get("subgraphs") or [] if "id" in s}

    def walk(nodes, depth=0):
        for node in nodes or []:
            if node.get("mode") in (MUTED, BYPASSED):
                continue
            if node.get("type") in subgraphs:
                if depth < 20:
                    yield from walk(subgraphs[node["type"]].get("nodes"), depth + 1)
            else:
                yield node

    yield from walk(workflow.get("nodes"))


def model_roots() -> list[Path]:
    raw = str(getattr(_cfg, "MODELS_DIR", "") or "")
    return [p for p in (Path(part.strip()) for part in raw.split(";") if part.strip()) if p.exists()]


def find_model(directory: str, name: str) -> Path | None:
    for root in model_roots():
        for folder in _DIR_ALIASES.get(directory, (directory,)):
            path = root / folder / name
            if path.is_file():
                return path
    return None


def template_models(workflow: dict) -> list[dict]:
    """Model files the active part of a template needs, each with `installed`."""
    seen: dict[tuple[str, str], dict] = {}
    for node in _active_nodes(workflow):
        for model in (node.get("properties") or {}).get("models") or []:
            name, directory = model.get("name"), model.get("directory")
            if not name or not directory or (directory, name) in seen:
                continue
            sha256 = model.get("hash") if str(model.get("hash_type", "")).upper() == "SHA256" else None
            seen[(directory, name)] = {
                "name": name,
                "directory": directory,
                "url": model.get("url", ""),
                "sha256": sha256,
                "installed": find_model(directory, name) is not None,
            }
    return list(seen.values())


def installed_model_names() -> set[str]:
    names: set[str] = set()
    for root in model_roots():
        names.update(p.name for p in root.rglob("*") if p.suffix.lower() in _MODEL_SUFFIXES)
    return names


def missing_model_files(api_workflow: dict, installed: set[str] | None = None) -> list[str]:
    """Model filenames an API-format workflow names that are in no models folder."""
    installed = installed_model_names() if installed is None else installed
    missing = set()
    for node in api_workflow.values():
        if not isinstance(node, dict):
            continue
        for value in (node.get("inputs") or {}).values():
            if isinstance(value, str) and value.lower().endswith(_MODEL_SUFFIXES):
                if Path(value.replace("\\", "/")).name not in installed:
                    missing.add(value)
    return sorted(missing)


def _is_link(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and isinstance(value[1], int)


def _set(api: dict, node_id: str, key: str, value: Any) -> None:
    """Set an input. If a Primitive node feeds it, set that node, so every consumer follows."""
    inputs = api[node_id]["inputs"]
    current = inputs.get(key)
    if _is_link(current):
        source = api.get(current[0])
        if source and str(source.get("class_type", "")).startswith("Primitive") and "value" in source["inputs"]:
            source["inputs"]["value"] = value
            return
    inputs[key] = value


def _text_node(api: dict, link: Any) -> str | None:
    """Walk upstream along conditioning links to the node that holds the prompt text."""
    queue, seen = [link], set()
    while queue:
        current = queue.pop(0)
        if not _is_link(current) or current[0] in seen or current[0] not in api:
            continue
        seen.add(current[0])
        inputs = api[current[0]]["inputs"]
        if any(key in inputs for key in _TEXT_KEYS):
            return current[0]
        queue.extend(v for k, v in inputs.items() if "conditioning" in k or k in ("positive", "negative", "guider"))
    return None


def apply_params(
    api: dict,
    prompt: str | None = None,
    negative_prompt: str | None = None,
    seed: int | None = None,
    size: str | None = None,
    image: str | None = None,
) -> dict:
    """Write the caller's parameters into an API-format workflow, in place.

    The prompt goes to whichever text node feeds a `positive` (or guider) input,
    found by following links, never by node order. Returns what was applied.
    """
    applied = {"prompt": False, "negative_prompt": False, "seed": False, "size": False, "image": False}

    positive, negative = set(), set()
    for node in api.values():
        inputs = node["inputs"]
        if "positive" in inputs:
            positive.add(_text_node(api, inputs["positive"]))
        elif "Guider" in str(node.get("class_type", "")) and "conditioning" in inputs:
            positive.add(_text_node(api, inputs["conditioning"]))
        if "negative" in inputs:
            negative.add(_text_node(api, inputs["negative"]))
    positive.discard(None)
    negative -= positive | {None}

    for targets, text, label in ((positive, prompt, "prompt"), (negative, negative_prompt, "negative_prompt")):
        if text is None:
            continue
        for node_id in targets:
            for key in _TEXT_KEYS:
                if key in api[node_id]["inputs"]:
                    _set(api, node_id, key, text)
                    applied[label] = True

    if seed is not None:
        for node_id, node in api.items():
            for key in ("seed", "noise_seed"):
                if key in node["inputs"]:
                    _set(api, node_id, key, seed)
                    applied["seed"] = True

    if size:
        parts = size.lower().split("x")
        if len(parts) == 2 and all(p.strip().isdigit() for p in parts):
            width, height = int(parts[0]), int(parts[1])
            for node_id, node in api.items():
                inputs = node["inputs"]
                if str(node.get("class_type", "")).startswith("Empty") and "width" in inputs and "height" in inputs:
                    _set(api, node_id, "width", width)
                    _set(api, node_id, "height", height)
                    applied["size"] = True

    if image:
        loaders = sorted(k for k, n in api.items() if n.get("class_type") == "LoadImage")
        if loaders:
            api[loaders[0]]["inputs"]["image"] = image
            applied["image"] = True

    return applied


def version_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for part in str(version).split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)
