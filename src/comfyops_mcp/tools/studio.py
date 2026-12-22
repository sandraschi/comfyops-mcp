"""comfy_gpu and comfy_cast: the graphics card hand-over and characters for animation."""

from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import casting as _cast
from comfyops_mcp import gpu as _gpu
from comfyops_mcp import nanobanana as _nb


def _reply(result: dict) -> dict:
    result = dict(result)
    return {"success": result.pop("ok"), **result}


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": False})
    async def comfy_gpu(
        operation: Annotated[Literal["status", "release", "restore"], "Operation to perform."],
        source: Annotated[
            Literal["ollama", "lmstudio", "comfyui"] | None, "release/restore: who holds the model."
        ] = None,
        model_id: Annotated[str | None, "release/restore: the model's id from status."] = None,
        confirm: Annotated[bool, "release: true only after the person said yes to unloading this model."] = False,
        programs: Annotated[bool, "status: also list every program using the card (slower)."] = False,
    ) -> dict:
        """See what is on the graphics card, and unload a language model when the person asks for it.

        Never call release on your own initiative: another agent or app may be
        using that model right now. Ask first, name the model, then pass
        confirm=True. The dashboard's GPU page does the same with buttons.

        ## Return Format
        {"success": bool, "card": {"total_gb", "used_gb", "free_gb"},
         "models": [{"source", "id", "gb", "until"}], "released": [...], "error": str}

        ## Examples
            comfy_gpu(operation="status")
            comfy_gpu(operation="release", source="ollama", model_id="qwen3:latest", confirm=True)
            comfy_gpu(operation="restore", source="ollama", model_id="qwen3:latest")
        """
        if operation == "status":
            return _reply(await _gpu.status(programs))
        if not source or not model_id:
            return {"success": False, "error": "source and model_id are required.", "error_type": "nothing_named"}
        if operation == "release":
            return _reply(await _gpu.release([{"source": source, "id": model_id}], confirm))
        return _reply(await _gpu.restore(source, model_id))

    @mcp.tool(annotations={"readonly": False})
    async def comfy_cast(
        operation: Annotated[Literal["list", "get", "brief", "candidates", "pick", "budget"], "Operation to perform."],
        slug: Annotated[str | None, "The character's id, e.g. 'kite-girl'."] = None,
        name: Annotated[str | None, "brief: display name."] = None,
        about: Annotated[str | None, "brief: who the character is, true for every variant."] = None,
        variants: Annotated[list[dict] | None, "brief: [{'id': 'a', 'title': '...', 'look': '...'}]."] = None,
        size: Annotated[Literal["1K", "2K", "4K"], "brief: picture size."] = "2K",
        only: Annotated[list[str] | None, "candidates: just these variant ids."] = None,
        pick: Annotated[str | None, "pick: the variant the person chose."] = None,
    ) -> dict:
        """Design a character for animation: write a brief, buy one picture per variant, record the pick.

        `candidates` costs money (Nano Banana 3, about 5 cents per 2K picture).
        It refuses to pass the spending limit, which only a person sets, on the
        dashboard's Cast page. `budget` shows it. Look at contact.jpg in the
        character's folder first: it holds the whole round on one small sheet.

        ## Return Format
        {"success": bool, "variants": [{"id", "title", "look", "picture"}], "folder": str,
         "contact": str, "budget": {"limit_usd", "spent_usd", "left_usd"}, "error": str}

        ## Examples
            comfy_cast(operation="budget")
            comfy_cast(operation="candidates", slug="kite-girl")
            comfy_cast(operation="pick", slug="kite-girl", pick="c")
        """
        if operation == "budget":
            return {"success": True, "budget": _nb.budget()}
        if operation == "list":
            return {"success": True, "cast": _cast.list_cast()}
        if not slug:
            return {"success": False, "error": "slug is required.", "error_type": "slug"}
        try:
            if operation == "get":
                return _reply(_cast.get(slug))
            if operation == "brief":
                return _reply(_cast.save_brief(slug, name or slug, about or "", variants or [], size))
            if operation == "pick":
                return _reply(_cast.pick(slug, pick or ""))
            return _reply(await _cast.make_candidates(slug, only))
        except ValueError as exc:
            return {"success": False, "error": str(exc), "error_type": "slug"}
