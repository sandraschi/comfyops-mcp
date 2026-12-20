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


def _titled(api: dict, *words: str) -> list[str]:
    """Primitive nodes whose canvas title contains one of `words`."""
    found = []
    for node_id, node in api.items():
        title = str((node.get("_meta") or {}).get("title", "")).lower()
        if str(node.get("class_type", "")).startswith("Primitive") and "value" in node["inputs"]:
            if any(word in title for word in words):
                found.append(node_id)
    return found


def _set_seconds(api: dict, seconds: float) -> bool:
    """Set a video's length. Templates expose it as a "duration" knob in seconds, or as a frame count."""
    durations = _titled(api, "duration", "seconds")
    for node_id in durations:
        whole = api[node_id]["class_type"] == "PrimitiveInt"
        api[node_id]["inputs"]["value"] = max(1, round(seconds)) if whole else float(seconds)
    if durations:
        return True

    rates = [api[n]["inputs"]["value"] for n in _titled(api, "fps", "frame rate")]
    rates += [n["inputs"]["fps"] for n in api.values() if n.get("class_type") == "CreateVideo" and "fps" in n["inputs"]]
    fps = next((r for r in rates if isinstance(r, int | float) and not isinstance(r, bool) and r > 0), None)
    if fps is None:
        return False
    # Video models take 4n+1 frames.
    frames = max(1, round(seconds * fps) // 4 * 4 + 1)
    done = False
    for node_id in _titled(api, "length", "frames"):
        api[node_id]["inputs"]["value"] = frames
        done = True
    for node in api.values():
        if isinstance(node["inputs"].get("length"), int) and not isinstance(node["inputs"]["length"], bool):
            node["inputs"]["length"] = frames
            done = True
    return done


_FILE_LOADERS = ("LoadImage", "LoadVideo", "LoadAudio", "Load3D", "LoadImageMask")

# operation -> (kind, tag when no image is given, tag when one is)
_TASKS = {
    "image": ("image", "Text to Image", "Image Edit"),
    "edit": ("image", "Image Edit", "Image Edit"),
    "inpaint": ("image", "Inpainting", "Inpainting"),
    "upscale": ("image", "Image Upscale", "Image Upscale"),
    "video": ("video", "Text to Video", "Image to Video"),
    "model_3d": ("3d", "Image to 3D", "Image to 3D"),
}

# Templates run end to end through comfy_generate on a real GPU, with the output looked at.
VERIFIED = {
    "image_flux2_klein_image_edit_4b_distilled",
    "image_minimax_h3_t2i",
    "video_minimax_h3_i2v",
    "3d_pixal3d_trellis2_image_to_model",
}


def reachable(api: dict, object_info: dict) -> set[str]:
    """Nodes an output node depends on. ComfyUI runs only these."""
    queue = [k for k, n in api.items() if (object_info.get(n.get("class_type")) or {}).get("output_node")]
    seen: set[str] = set()
    while queue:
        node_id = queue.pop()
        if node_id in seen or node_id not in api:
            continue
        seen.add(node_id)
        queue.extend(v[0] for v in api[node_id]["inputs"].values() if _is_link(v))
    return seen


def input_loaders(workflow: dict, object_info: dict | None) -> list[str]:
    """Types of the file-loading nodes a run really uses, sorted.

    The template index also lists loaders that are wired to switched-off
    branches, so with the node list the converted graph is walked from its
    outputs. Without it the count is of every active loader.
    """
    if not object_info:
        return sorted(n.get("type") for n in _active_nodes(workflow) if n.get("type") in _FILE_LOADERS)
    from comfyops_mcp.ui_graph import canvas_to_api

    api = canvas_to_api(workflow, object_info)
    live = reachable(api, object_info)
    return sorted(api[k]["class_type"] for k in live if api[k]["class_type"] in _FILE_LOADERS)


def pick(
    operation: str,
    has_image: bool,
    comfyui_version: str | None = None,
    object_info: dict | None = None,
    limit: int = 3,
) -> dict:
    """Choose a template for a task: one whose models are all installed, verified ones first.

    Only templates whose inputs the caller can fill are considered: no input
    file without an image, exactly one image with one. `candidates` lists the
    closest templates that still need downloads.
    """
    kind, without, with_image = _TASKS[operation]
    tag = with_image if has_image else without
    ready, short = [], []
    for entry in load_index():
        if not entry.get("openSource") or entry.get("kind") != kind or tag not in (entry.get("tags") or []):
            continue
        needed = entry.get("minComfyUIVersion", "")
        if needed and comfyui_version and version_tuple(comfyui_version) < version_tuple(needed):
            continue
        workflow = load_template(entry["name"])
        if workflow is None:
            continue
        if input_loaders(workflow, object_info) != (["LoadImage"] if has_image else []):
            continue
        missing = [m for m in template_models(workflow) if not m["installed"]]
        (short if missing else ready).append((entry, len(missing)))
    ready.sort(key=lambda item: (item[0]["name"] in VERIFIED, item[0].get("usage") or 0), reverse=True)
    short.sort(key=lambda item: (item[1], -(item[0].get("usage") or 0)))
    return {
        "task": tag,
        "template": ready[0][0]["name"] if ready else None,
        "verified": bool(ready) and ready[0][0]["name"] in VERIFIED,
        "ready": [entry["name"] for entry, _ in ready],
        "candidates": [
            {
                "id": entry["name"],
                "title": entry.get("title", ""),
                "missing_files": count,
                "total_gb": round((entry.get("size") or 0) / 1024**3, 1),
            }
            for entry, count in short[:limit]
        ],
    }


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
    seconds: float | None = None,
    object_info: dict | None = None,
) -> dict:
    """Write the caller's parameters into an API-format workflow, in place.

    The prompt goes to whichever text node feeds a `positive` (or guider) input,
    found by following links, never by node order. Returns what was applied.
    """
    applied = {"prompt": False, "negative_prompt": False, "seed": False, "size": False, "image": False}
    if seconds:
        applied["seconds"] = _set_seconds(api, seconds)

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
        live = reachable(api, object_info) if object_info else set(api)
        loaders = sorted(k for k, n in api.items() if n.get("class_type") == "LoadImage" and k in live)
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
