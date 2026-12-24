"""comfy_library portmanteau - recent, search, record."""

import json
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import config as _cfg

logger = logging.getLogger(__name__)


def _db_path() -> Path:
    return Path(_cfg.DATA_DIR) / "library.sqlite3"


def _init_db():
    dbp = _db_path()
    dbp.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(dbp)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS generations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prompt_id TEXT UNIQUE, workflow_id TEXT, prompt TEXT,
                seed INTEGER, model TEXT, params TEXT, outputs TEXT,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE, description TEXT,
                created_at TEXT, updated_at TEXT
            )
        """)
        # Databases made before projects existed lack the column.
        if "project_id" not in {row[1] for row in conn.execute("PRAGMA table_info(generations)")}:
            conn.execute("ALTER TABLE generations ADD COLUMN project_id INTEGER")


def record_generation(
    *,
    prompt_id: str,
    workflow_id: str,
    prompt_text: str,
    seed: int,
    model: str = "",
    outputs: list | None = None,
    project_id: int | None = None,
) -> None:
    """Persist a completed generation to the library (shared by MCP tool and REST)."""
    _init_db()
    now = datetime.now(UTC).isoformat()
    with sqlite3.connect(str(_db_path())) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO generations "
            "(prompt_id, workflow_id, prompt, seed, model, params, outputs, created_at, project_id) "
            "VALUES (?, ?, ?, ?, ?, '{}', ?, ?, ?)",
            (prompt_id, workflow_id, prompt_text, seed, model, json.dumps(outputs or []), now, project_id),
        )
        if project_id is not None:
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": True})
    async def comfy_library(
        operation: Annotated[
            Literal["recent", "search", "record", "scan_outputs", "import_outputs"], "Operation to perform."
        ],
        limit: Annotated[int | None, "Max results."] = 20,
        query: Annotated[str | None, "Search text."] = None,
        prompt_id: Annotated[str | None, "Prompt ID for record."] = None,
        workflow_id: Annotated[str | None, "Workflow ID for record."] = None,
        prompt_text: Annotated[str | None, "Prompt for record."] = None,
        seed_val: Annotated[int | None, "Seed for record."] = None,
        model: Annotated[str | None, "Model for record."] = None,
        outputs: Annotated[str | None, "JSON outputs for record."] = None,
    ) -> dict:
        """Browse past generations, record new ones, and import files ComfyUI made on its own.

        scan_outputs counts the files in ComfyUI's output folder that the library does not
        know. import_outputs adds one entry per such file: prompt, seed and model are read
        from PNG files; other file types come in with file name and date only. No file is
        moved or changed, and a second import adds nothing twice.

        ## Return Format
        {"success": bool, "generations": [...], "message": str}
        scan_outputs: {"success": bool, "new_files": int, "by_kind": {...}, "in_library": int}
        import_outputs: {"success": bool, "imported": int, "with_prompt": int, "without_prompt": int}

        ## Examples
            comfy_library(operation="recent", limit=10)
            comfy_library(operation="search", query="cat surfing")
            comfy_library(operation="scan_outputs")
            comfy_library(operation="import_outputs")
        """
        _init_db()

        if operation in ("scan_outputs", "import_outputs"):
            import asyncio

            from comfyops_mcp import library_import

            job = library_import.scan if operation == "scan_outputs" else library_import.run
            result = await asyncio.to_thread(job)
            return {"success": result.pop("ok"), **result}

        if operation == "recent":
            with sqlite3.connect(str(_db_path())) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT * FROM generations ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            return {
                "success": True,
                "generations": [dict(r) for r in rows],
                "message": f"{len(rows)} recent generations.",
            }

        if operation == "search":
            if not query:
                return {"success": False, "error": "query required."}
            with sqlite3.connect(str(_db_path())) as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT * FROM generations WHERE prompt LIKE ? ORDER BY created_at DESC LIMIT ?",
                    (f"%{query}%", limit),
                ).fetchall()
            return {"success": True, "generations": [dict(r) for r in rows], "message": f"Found {len(rows)} matches."}

        if operation == "record":
            if not prompt_id:
                return {"success": False, "error": "prompt_id required."}
            record_generation(
                prompt_id=prompt_id,
                workflow_id=workflow_id or "",
                prompt_text=prompt_text or "",
                seed=seed_val or 0,
                model=model or "",
                outputs=json.loads(outputs) if outputs else None,
            )
            return {"success": True, "message": "Generation recorded."}

        return {"success": False, "error": f"Unknown operation: {operation}"}
