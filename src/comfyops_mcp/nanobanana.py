"""Paid pictures from Google's Nano Banana 3, behind a spending limit.

Every call first books its worst-case price in a ledger and is refused when
that would pass the limit. The limit starts at zero: nothing is ever bought
until a person sets one. Calls are never retried on their own, because a
request that timed out may still be billed.
"""

from __future__ import annotations

import base64
import mimetypes
import os
import sqlite3
import time
from pathlib import Path

import httpx
from dotenv import set_key

from comfyops_mcp import config as _cfg

MODEL = "gemini-nano-banana-3"
_API = "https://generativelanguage.googleapis.com/v1beta/models"
URL = f"{_API}/{MODEL}:generateContent"
_KEY_NAME = "COMFYOPS_GEMINI_KEY"

# US dollars, Gemini API standard tier, read 2026-12-22.
PRICE_PER_IMAGE = {"1K": 0.0336, "2K": 0.0504, "4K": 0.113, "8K": 0.3402}
_INPUT, _TEXT_OUT, _IMAGE_OUT = 1.5e-6, 7.5e-6, 30e-6
# Room for the prompt, reference pictures and the model's own thinking.
_OVERHEAD = 0.02

MAX_REFERENCES = 14


def _db() -> sqlite3.Connection:
    Path(_cfg.DATA_DIR).mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(Path(_cfg.DATA_DIR) / "spend.sqlite3", timeout=30, isolation_level=None)
    con.execute(
        "CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, at REAL, purpose TEXT, model TEXT, size TEXT,"
        " images INTEGER, booked REAL, actual REAL, state TEXT)"
    )
    con.execute("CREATE TABLE IF NOT EXISTS spend_limit (id INTEGER PRIMARY KEY, at REAL, usd REAL, note TEXT)")
    return con


def _totals(con: sqlite3.Connection) -> tuple[float, float]:
    row = con.execute("SELECT usd FROM spend_limit ORDER BY id DESC LIMIT 1").fetchone()
    spent = con.execute("SELECT COALESCE(SUM(COALESCE(actual, booked)), 0) FROM spend").fetchone()[0]
    return (row[0] if row else 0.0), spent


def budget() -> dict:
    """The limit, what is spent (or still booked) against it, and the last calls."""
    con = _db()
    try:
        limit, spent = _totals(con)
        rows = con.execute(
            "SELECT at, purpose, size, images, COALESCE(actual, booked), state FROM spend ORDER BY id DESC LIMIT 20"
        ).fetchall()
    finally:
        con.close()
    return {
        "limit_usd": round(limit, 2),
        "spent_usd": round(spent, 4),
        "left_usd": round(max(0.0, limit - spent), 4),
        "key_present": bool(_key()),
        "model": MODEL,
        "price_per_image": PRICE_PER_IMAGE,
        "calls": [dict(zip(("at", "purpose", "size", "images", "usd", "state"), row, strict=True)) for row in rows],
    }


def set_limit(usd: float, note: str = "") -> dict:
    """Set the total that may ever be spent. Only a person's decision may call this."""
    if not 0 <= usd <= 100:
        return {"ok": False, "error": "The limit must be between 0 and 100 dollars.", "error_type": "limit"}
    con = _db()
    try:
        con.execute("INSERT INTO spend_limit (at, usd, note) VALUES (?, ?, ?)", (time.time(), usd, note))
    finally:
        con.close()
    return {"ok": True, **budget()}


def worst_case(size: str, images: int = 1) -> float:
    return PRICE_PER_IMAGE[size] * images + _OVERHEAD


def _book(purpose: str, size: str, images: int) -> int | dict:
    cost = worst_case(size, images)
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")  # two calls at once cannot both take the last cents
        limit, spent = _totals(con)
        if spent + cost > limit + 1e-9:
            con.execute("ROLLBACK")
            return {
                "ok": False,
                "error": f"This could cost up to ${cost:.2f}, and ${max(0.0, limit - spent):.2f} of the"
                f" ${limit:.2f} limit is left.",
                "error_type": "budget",
            }
        cur = con.execute(
            "INSERT INTO spend (at, purpose, model, size, images, booked, state) VALUES (?, ?, ?, ?, ?, ?, 'booked')",
            (time.time(), purpose, MODEL, size, images, cost),
        )
        con.execute("COMMIT")
        return int(cur.lastrowid or 0)
    finally:
        con.close()


def _settle(entry: int, state: str, actual: float | None) -> None:
    con = _db()
    try:
        con.execute("UPDATE spend SET state = ?, actual = ? WHERE id = ?", (state, actual, entry))
    finally:
        con.close()


def _key() -> str:
    return os.environ.get(_KEY_NAME) or os.environ.get("GEMINI_API_KEY") or ""


async def check_key(key: str | None = None) -> dict:
    """Ask Google whether a key is good. Listing models is free."""
    key = _key() if key is None else key
    if not key:
        return {"ok": False, "error": "No key is set.", "error_type": "no_key"}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"{_API}/{MODEL}", headers={"x-goog-api-key": key})
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"Google is not reachable: {type(exc).__name__}", "error_type": "connection"}
    if r.status_code == 200:
        return {"ok": True, "message": "Google accepts this key. Billing shows only with the first picture."}
    if r.status_code == 404:
        return {"ok": False, "error": f"The key works, but {MODEL} is not open to it.", "error_type": "model"}
    return {"ok": False, "error": "Google does not accept this key.", "error_type": "bad_key"}


async def save_key(key: str) -> dict:
    """Keep a key a person typed in: checked first, then written to the local .env. Never returned."""
    key = key.strip()
    checked = await check_key(key)
    if not checked["ok"]:
        return checked
    _cfg.HOME_DIR.mkdir(parents=True, exist_ok=True)
    set_key(_cfg.HOME_DIR / ".env", _KEY_NAME, key, quote_mode="never")
    os.environ[_KEY_NAME] = key
    return checked


def _cost(usage: dict, size: str, images: int) -> float:
    """What Google counts, from the token numbers in its answer."""
    details = usage.get("candidatesTokensDetails") or []
    picture = sum(d.get("tokenCount", 0) for d in details if d.get("modality") == "IMAGE")
    text = max(0, usage.get("candidatesTokenCount", 0) - picture) + usage.get("thoughtsTokenCount", 0)
    paid = picture * _IMAGE_OUT if picture else PRICE_PER_IMAGE[size] * images
    return paid + text * _TEXT_OUT + usage.get("promptTokenCount", 0) * _INPUT


def _part(path: Path) -> dict:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(path.read_bytes()).decode("ascii")}}


async def generate(
    prompt: str,
    purpose: str,
    references: list[Path] | None = None,
    size: str = "2K",
    aspect: str = "2:3",
    transparent: bool = False,
    images: int = 1,
) -> dict:
    """One paid request. `images` is how many pictures the prompt asks for (layers count as pictures)."""
    if size not in PRICE_PER_IMAGE:
        return {"ok": False, "error": f"Size must be one of {', '.join(PRICE_PER_IMAGE)}.", "error_type": "size"}
    references = references or []
    if len(references) > MAX_REFERENCES:
        return {"ok": False, "error": f"At most {MAX_REFERENCES} reference pictures.", "error_type": "references"}
    key = _key()
    if not key:
        return {"ok": False, "error": "No GEMINI_API_KEY in the environment.", "error_type": "no_key"}
    image_config: dict = {"aspectRatio": aspect, "imageSize": size}
    if transparent:
        image_config["background"] = "TRANSPARENT"
    body = {
        "contents": [{"role": "user", "parts": [*(_part(p) for p in references), {"text": prompt}]}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": image_config},
    }
    entry = _book(purpose, size, images)
    if isinstance(entry, dict):
        return entry
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            r = await client.post(URL, json=body, headers={"x-goog-api-key": key})
    except httpx.ConnectError as exc:
        _settle(entry, "not sent", 0.0)
        return {"ok": False, "error": f"Google is not reachable: {exc}", "error_type": "connection"}
    except httpx.HTTPError as exc:
        # It may have been produced and billed, so the booked price stays.
        _settle(entry, "unknown", None)
        return {"ok": False, "error": f"No answer: {type(exc).__name__}. Not retried.", "error_type": "timeout"}
    if r.status_code != 200:
        refused = 400 <= r.status_code < 500
        _settle(entry, f"HTTP {r.status_code}", 0.0 if refused else None)
        try:
            detail = r.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = r.text[:300]
        return {"ok": False, "error": f"HTTP {r.status_code}: {detail}", "error_type": "api"}
    data = r.json()
    candidate = (data.get("candidates") or [{}])[0]
    pictures = []
    for part in (candidate.get("content") or {}).get("parts") or []:
        blob = part.get("inlineData") or part.get("inline_data")
        if blob and blob.get("data") and not part.get("thought"):
            mime = blob.get("mimeType") or blob.get("mime_type") or "image/png"
            pictures.append({"mime": mime, "bytes": base64.b64decode(blob["data"])})
    usd = _cost(data.get("usageMetadata") or {}, size, len(pictures))
    _settle(entry, "done" if pictures else "empty", usd)
    if not pictures:
        reason = candidate.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason") or "no reason"
        return {"ok": False, "error": f"No picture came back ({reason}).", "error_type": "empty", "usd": usd}
    return {"ok": True, "pictures": pictures, "usd": round(usd, 4)}
