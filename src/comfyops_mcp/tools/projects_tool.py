"""comfy_projects portmanteau - create, list, get, update, delete, add, remove."""

from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import projects as _projects


def _reply(result: dict, message: str) -> dict:
    ok = result.pop("ok")
    if not ok:
        result.setdefault("suggestions", [])
        if result.get("error_type") == "not_found" and "projects" in result:
            result["suggestions"].append("comfy_projects(operation='list') - or create it first.")
        return {"success": False, **result}
    return {"success": True, **result, "message": message}


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": False})
    async def comfy_projects(
        operation: Annotated[
            Literal["create", "list", "get", "update", "delete", "add", "remove"],
            "create/list/get/update/delete a project; add/remove files one generation in or out of a project.",
        ],
        project: Annotated[str | None, "Project name or id. For get, update, delete, add."] = None,
        name: Annotated[str | None, "create: the name. update: the new name."] = None,
        description: Annotated[str | None, "create, update: what the project is for."] = None,
        job_id: Annotated[str | None, "add, remove: job id of a completed generation."] = None,
        limit: Annotated[int, "list: most projects. get: most generations."] = 20,
    ) -> dict:
        """Group generations into named projects and get their output files back.

        A project is a name, a description and the generations filed under it.
        File a generation as it is made with comfy_generate(project=...), or
        afterwards with add. Each generation lists its output files with full
        paths and whether each file is still on disk.

        delete removes only the project: its generations stay in the library,
        unfiled, and no file is deleted.

        ## Return Format
        {"success": bool, "message": str} plus
          create/update: "project" {id, name, description, generations, ...}
          list: "projects" [...], "unfiled_generations": int
          get: "project", "items" [{job_id, workflow_id, prompt, seed,
               created_at, outputs: [{filename, path, exists, ...}]}]
          delete: "deleted", "generations_released"

        ## Examples
            comfy_projects(operation="create", name="fox short", description="winter fox clip and model")
            comfy_generate(operation="image", prompt="a red fox in snow", project="fox short")
            comfy_projects(operation="get", project="fox short")
            comfy_projects(operation="add", project="fox short", job_id="8e8262ea-...")
        """
        if operation == "create":
            out = _projects.create(name or project or "", description or "")
            return _reply(out, f"Created project '{(out.get('project') or {}).get('name')}'.")
        if operation == "list":
            out = _projects.list_projects(limit)
            return _reply(out, f"{len(out.get('projects', []))} project(s).")
        if operation in ("add", "remove"):
            if not job_id:
                return {"success": False, "error": "job_id required.", "error_type": "validation"}
            if operation == "add" and not project:
                return {"success": False, "error": "project required.", "error_type": "validation"}
            out = _projects.assign(job_id, project if operation == "add" else None)
            return _reply(out, f"Filed under '{project}'." if operation == "add" else "Taken out of its project.")

        if not project:
            return {"success": False, "error": "project required.", "error_type": "validation"}
        if operation == "get":
            out = _projects.get(project, limit)
            return _reply(out, f"{len(out.get('items', []))} generation(s) shown.")
        if operation == "update":
            return _reply(_projects.update(project, name, description), "Project updated.")
        out = _projects.delete(project)
        return _reply(out, f"Deleted the project; {out.get('generations_released', 0)} generation(s) kept, unfiled.")
