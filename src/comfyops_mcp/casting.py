"""Characters for animation: a brief, a round of candidates, and the one a person picks.

A character is a folder under data/cast/<slug>: brief.json, candidates/<id>.png,
master.png (the pick) and contact.jpg (all candidates on one small sheet, so
judging a round does not mean opening every full-size picture).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from comfyops_mcp import config as _cfg
from comfyops_mcp import nanobanana as _nb

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_AT_ONCE = 3

_running: dict[str, dict] = {}
_tasks: set[asyncio.Task] = set()

FRAME = (
    "Character design sheet for a hand-drawn 2D animated film, one single character shown twice on one sheet. "
    "LEFT HALF: the full figure from head to shoes, straight front view, standing relaxed, arms slightly away from "
    "the body, both hands and both feet fully visible. RIGHT HALF: a large head-and-shoulders portrait of the same "
    "character, straight front view, looking at the viewer. Same face, hair, colours and clothes in both. "
    "Clean confident ink lines with varying weight, flat cel colours with one crisp shadow tone and small "
    "highlights, large expressive eyes with layered irises and two catchlights, small nose, soft mouth, "
    "carefully drawn hair with clear strands, correct anatomy, five fingers on each hand. "
    "Plain very light grey background, no text, no labels, no logo, no signature, no extra figures. "
    "An original character: not a copy of any existing character, and not in the style of any named artist or studio."
)


def _root() -> Path:
    return Path(_cfg.DATA_DIR) / "cast"


def folder(slug: str) -> Path:
    if not _SLUG.fullmatch(slug):
        raise ValueError("A character id is lower-case letters, digits and hyphens.")
    return _root() / slug


def list_cast() -> list[dict]:
    if not _root().exists():
        return []
    return [get(p.name) for p in sorted(_root().iterdir()) if (p / "brief.json").exists()]


def _brief(slug: str) -> dict | None:
    path = folder(slug) / "brief.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _write_brief(slug: str, brief: dict) -> None:
    path = folder(slug) / "brief.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def get(slug: str) -> dict:
    brief = _brief(slug)
    if brief is None:
        return {"ok": False, "error": f"No character '{slug}'.", "error_type": "not_found"}
    here = folder(slug)
    variants = []
    for v in brief["variants"]:
        picture = here / "candidates" / f"{v['id']}.png"
        variants.append({**v, "picture": f"candidates/{v['id']}.png" if picture.exists() else None})
    missing = sum(1 for v in variants if not v["picture"])
    return {
        "ok": True,
        "slug": slug,
        **{k: brief.get(k) for k in ("name", "about", "size", "aspect", "picked")},
        "variants": variants,
        "missing": missing,
        "cost_of_missing_usd": round(missing * _nb.worst_case(brief["size"]), 2),
        "contact": "contact.jpg" if (here / "contact.jpg").exists() else None,
        "folder": str(here.resolve()),
        "round": _running.get(slug),
    }


def save_brief(slug: str, name: str, about: str, variants: list[dict], size: str = "2K", aspect: str = "3:2") -> dict:
    """Create or change a character. Pictures already made for a variant whose look changed are kept on disk."""
    if size not in _nb.PRICE_PER_IMAGE:
        return {"ok": False, "error": f"Size must be one of {', '.join(_nb.PRICE_PER_IMAGE)}.", "error_type": "size"}
    ids = [str(v.get("id", "")) for v in variants]
    if not variants or len(set(ids)) != len(ids) or not all(_ID.fullmatch(i) for i in ids):
        return {"ok": False, "error": "Each variant needs its own id (a-z, 0-9, hyphen).", "error_type": "variants"}
    if not all(str(v.get("look", "")).strip() for v in variants):
        return {"ok": False, "error": "Each variant needs a look.", "error_type": "variants"}
    old = _brief(slug) or {}
    _write_brief(
        slug,
        {
            "name": name,
            "about": about,
            "size": size,
            "aspect": aspect,
            "picked": old.get("picked") if old.get("picked") in ids else None,
            "variants": [{"id": v["id"], "title": v.get("title") or v["id"], "look": v["look"]} for v in variants],
        },
    )
    return get(slug)


def prompt_for(brief: dict, variant: dict) -> str:
    return f"{FRAME}\n\nThe character: {brief['about']}\n\nThis version: {variant['look']}"


def contact_sheet(slug: str) -> Path | None:
    """All candidates on one sheet, about 1600 px wide, with their ids."""
    here = folder(slug)
    brief = _brief(slug) or {"variants": []}
    made = [v for v in brief["variants"] if (here / "candidates" / f"{v['id']}.png").exists()]
    if not made:
        return None
    columns = 2 if len(made) > 1 else 1
    cell_w, label_h = 800, 34
    pictures = []
    for v in made:
        with Image.open(here / "candidates" / f"{v['id']}.png") as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((cell_w - 12, 10_000), Image.Resampling.LANCZOS)
            pictures.append((v, rgb.copy()))
    cell_h = max(p.height for _, p in pictures) + label_h + 8
    rows = -(-len(pictures) // columns)
    sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(22)
    for i, (v, picture) in enumerate(pictures):
        x, y = (i % columns) * cell_w + 6, (i // columns) * cell_h
        draw.text((x + 4, y + 5), f"{v['id'].upper()}  {v['title']}", fill="black", font=font)
        sheet.paste(picture, (x, y + label_h))
    path = here / "contact.jpg"
    sheet.save(path, quality=88)
    return path


async def _make(slug: str, brief: dict, variant: dict, gate: asyncio.Semaphore) -> dict:
    async with gate:
        got = await _nb.generate(
            prompt_for(brief, variant), f"{slug} candidate {variant['id']}", size=brief["size"], aspect=brief["aspect"]
        )
    if not got["ok"]:
        return {"id": variant["id"], "ok": False, "error": got["error"], "error_type": got["error_type"]}
    path = folder(slug) / "candidates" / f"{variant['id']}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = path.with_suffix(".part")
    raw.write_bytes(got["pictures"][0]["bytes"])
    with Image.open(raw) as im:
        im.save(path, "PNG")
        size = im.size
    raw.unlink()
    return {"id": variant["id"], "ok": True, "usd": got["usd"], "width": size[0], "height": size[1]}


async def make_candidates(slug: str, only: list[str] | None = None) -> dict:
    """Buy the pictures that do not exist yet (or just `only`). An existing picture is never bought twice."""
    brief = _brief(slug)
    if brief is None:
        return {"ok": False, "error": f"No character '{slug}'.", "error_type": "not_found"}
    if (_running.get(slug) or {}).get("state") == "running":
        return {"ok": False, "error": "A round is already running.", "error_type": "busy"}
    here = folder(slug)
    todo = [
        v
        for v in brief["variants"]
        if (not only or v["id"] in only) and not (here / "candidates" / f"{v['id']}.png").exists()
    ]
    if not todo:
        return {"ok": False, "error": "Every picture exists already.", "error_type": "nothing_to_do"}
    need, left = len(todo) * _nb.worst_case(brief["size"]), _nb.budget()["left_usd"]
    if need > left:
        return {
            "ok": False,
            "error": f"{len(todo)} pictures can cost up to ${need:.2f}; ${left:.2f} is left of the limit.",
            "error_type": "budget",
        }
    state = {"state": "running", "started": time.time(), "total": len(todo), "results": []}
    _running[slug] = state
    gate = asyncio.Semaphore(_AT_ONCE)
    try:
        for done in asyncio.as_completed([_make(slug, brief, v, gate) for v in todo]):
            state["results"].append(await done)
        await asyncio.to_thread(contact_sheet, slug)
    except Exception as exc:
        state["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        state["state"] = "done"
    failed = [r for r in state["results"] if not r["ok"]]
    return {"ok": len(failed) < len(todo), "results": state["results"], "character": get(slug), "budget": _nb.budget()}


def start_candidates(slug: str, only: list[str] | None = None) -> asyncio.Task:
    """make_candidates in the background, for the dashboard."""
    task = asyncio.create_task(make_candidates(slug, only))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return task


def pick(slug: str, variant_id: str) -> dict:
    """The person's choice becomes master.png, the reference for every later picture."""
    brief = _brief(slug)
    if brief is None:
        return {"ok": False, "error": f"No character '{slug}'.", "error_type": "not_found"}
    source = folder(slug) / "candidates" / f"{variant_id}.png"
    if variant_id not in [v["id"] for v in brief["variants"]] or not source.exists():
        return {"ok": False, "error": f"There is no picture '{variant_id}'.", "error_type": "not_found"}
    shutil.copyfile(source, folder(slug) / "master.png")
    brief["picked"] = variant_id
    _write_brief(slug, brief)
    return get(slug)


def picture_path(slug: str, name: str) -> Path | None:
    """A file inside the character's folder, or None."""
    here = folder(slug).resolve()
    path = (here / name).resolve()
    inside = path.is_relative_to(here) and path.suffix.lower() in {".png", ".jpg"}
    return path if inside and path.is_file() else None
