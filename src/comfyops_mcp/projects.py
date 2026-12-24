"""Projects: named groups of generations, kept in the library database.

A project owns no files. It points at generations, and each generation lists
the files ComfyUI wrote. Deleting a project never deletes a file.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from comfyops_mcp.tools import library


def _connect() -> sqlite3.Connection:
    library._init_db()
    conn = sqlite3.connect(str(library._db_path()))
    conn.row_factory = sqlite3.Row
    return conn


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _fail(error: str, error_type: str, **extra) -> dict:
    return {"ok": False, "error": error, "error_type": error_type, **extra}


def _find(conn: sqlite3.Connection, ref: str | int | None) -> sqlite3.Row | None:
    """A project by id (a number) or by name (case does not matter)."""
    text = str(ref if ref is not None else "").strip()
    if not text:
        return None
    if text.isdigit():
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (int(text),)).fetchone()
        if row:
            return row
    return conn.execute("SELECT * FROM projects WHERE name = ? COLLATE NOCASE", (text,)).fetchone()


def _unknown(conn: sqlite3.Connection, ref) -> dict:
    names = [r["name"] for r in conn.execute("SELECT name FROM projects ORDER BY updated_at DESC LIMIT 10")]
    return _fail(f"No project '{ref}'.", "not_found", projects=names)


def _summary(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    count, last = conn.execute(
        "SELECT COUNT(*), MAX(created_at) FROM generations WHERE project_id = ?", (row["id"],)
    ).fetchone()
    return {**dict(row), "generations": count, "last_generation_at": last}


def _generation(row: sqlite3.Row) -> dict:
    """A stored generation with its files, each marked as still on disk or not."""
    try:
        outputs = json.loads(row["outputs"] or "[]")
    except ValueError:
        outputs = []
    files = [
        {**o, "exists": Path(o["path"]).is_file()} if isinstance(o, dict) and o.get("path") else o for o in outputs
    ]
    return {
        "job_id": row["prompt_id"],
        "workflow_id": row["workflow_id"],
        "prompt": row["prompt"],
        "seed": row["seed"],
        "created_at": row["created_at"],
        "outputs": files,
    }


def resolve_id(ref: str | int) -> int | None:
    """The id of the project called `ref`, or None."""
    with _connect() as conn:
        row = _find(conn, ref)
    return row["id"] if row else None


def create(name: str, description: str = "") -> dict:
    name = (name or "").strip()
    if not name:
        return _fail("A project needs a name.", "validation")
    if name.isdigit():
        return _fail("A name made only of digits would be read as a project id.", "validation")
    with _connect() as conn:
        existing = _find(conn, name)
        if existing:
            return _fail(f"Project '{existing['name']}' already exists.", "exists", project=_summary(conn, existing))
        now = _now()
        cur = conn.execute(
            "INSERT INTO projects (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (name, description or "", now, now),
        )
        return {"ok": True, "project": _summary(conn, _find(conn, cur.lastrowid))}


def list_projects(limit: int = 50) -> dict:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        unfiled = conn.execute("SELECT COUNT(*) FROM generations WHERE project_id IS NULL").fetchone()[0]
        return {"ok": True, "projects": [_summary(conn, r) for r in rows], "unfiled_generations": unfiled}


def get(ref: str | int, limit: int = 20, oldest_first: bool = False) -> dict:
    """A project and its generations: newest first, or in the order they were made."""
    with _connect() as conn:
        row = _find(conn, ref)
        if not row:
            return _unknown(conn, ref)
        order = "ASC" if oldest_first else "DESC"
        gens = conn.execute(
            f"SELECT * FROM generations WHERE project_id = ? ORDER BY created_at {order} LIMIT ?", (row["id"], limit)
        ).fetchall()
        return {"ok": True, "project": _summary(conn, row), "items": [_generation(g) for g in gens]}


def unfiled(limit: int = 60) -> dict:
    """Generations that belong to no project, newest first."""
    with _connect() as conn:
        gens = conn.execute(
            "SELECT * FROM generations WHERE project_id IS NULL ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return {"ok": True, "items": [_generation(g) for g in gens]}


def update(ref: str | int, name: str | None = None, description: str | None = None) -> dict:
    if name is None and description is None:
        return _fail("Give a new name, a new description, or both.", "validation")
    with _connect() as conn:
        row = _find(conn, ref)
        if not row:
            return _unknown(conn, ref)
        if name is not None:
            name = name.strip()
            if not name or name.isdigit():
                return _fail("The new name must have letters in it.", "validation")
            other = _find(conn, name)
            if other and other["id"] != row["id"]:
                return _fail(f"Project '{other['name']}' already exists.", "exists")
        conn.execute(
            "UPDATE projects SET name = ?, description = ?, updated_at = ? WHERE id = ?",
            (
                name if name is not None else row["name"],
                description if description is not None else row["description"],
                _now(),
                row["id"],
            ),
        )
        return {"ok": True, "project": _summary(conn, _find(conn, row["id"]))}


def delete(ref: str | int) -> dict:
    """Remove the project. Its generations stay in the library, unfiled; no file is touched."""
    with _connect() as conn:
        row = _find(conn, ref)
        if not row:
            return _unknown(conn, ref)
        released = conn.execute("UPDATE generations SET project_id = NULL WHERE project_id = ?", (row["id"],)).rowcount
        conn.execute("DELETE FROM projects WHERE id = ?", (row["id"],))
        return {"ok": True, "deleted": row["name"], "generations_released": released}


def assign(job_id: str, ref: str | int | None) -> dict:
    """Put a recorded generation into a project, or take it out with ref=None."""
    with _connect() as conn:
        project = None
        if ref is not None:
            project = _find(conn, ref)
            if not project:
                return _unknown(conn, ref)
        gen = conn.execute("SELECT project_id FROM generations WHERE prompt_id = ?", (job_id,)).fetchone()
        if not gen:
            return _fail(
                f"No recorded generation '{job_id}'. A job is recorded once it has completed.",
                "not_found",
            )
        conn.execute(
            "UPDATE generations SET project_id = ? WHERE prompt_id = ?", (project["id"] if project else None, job_id)
        )
        for pid in {gen["project_id"], project["id"] if project else None} - {None}:
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (_now(), pid))
        return {"ok": True, "job_id": job_id, "project": project["name"] if project else None}
