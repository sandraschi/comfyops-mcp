"""comfy_jobs portmanteau - status, wait, cancel, list for jobs on ComfyUI's queue."""

from typing import Annotated, Literal

from fastmcp import FastMCP

from comfyops_mcp import jobs as _jobs


def _reply(result: dict, message: str) -> dict:
    ok = result.pop("ok")
    if not ok:
        return {"success": False, **result}
    return {"success": True, **result, "message": message}


def _describe(job: dict) -> str:
    status = job.get("status")
    if job.get("timed_out"):
        return f"Still {status} after waiting; the job keeps running."
    if status == "completed":
        return f"Completed with {len(job.get('outputs', []))} file(s)."
    if status == "failed":
        return f"Failed: {job.get('error', '')}"
    progress = job.get("progress") or {}
    if progress.get("steps"):
        return f"Running: step {progress['step']} of {progress['steps']} in node {progress['node']}."
    return {"pending": "Waiting in the queue.", "in_progress": "Running.", "cancelled": "Cancelled."}.get(
        status, str(status)
    )


def register_tools(mcp: FastMCP):
    @mcp.tool(annotations={"readonly": False})
    async def comfy_jobs(
        operation: Annotated[Literal["status", "wait", "cancel", "list"], "Operation to perform."],
        job_id: Annotated[str | None, "Job id (the prompt_id comfy_generate returned). Not for list."] = None,
        timeout: Annotated[int, "wait: seconds to wait before returning the current status."] = 120,
        status: Annotated[
            Literal["pending", "in_progress", "completed", "failed", "cancelled"] | None, "list: only this status."
        ] = None,
        limit: Annotated[int, "list: maximum jobs, newest first."] = 20,
    ) -> dict:
        """Follow, wait for, cancel and list generation jobs on ComfyUI's queue.

        Use it after comfy_generate(wait=False), or after a comfy_generate call
        that returned error_type "timeout": the job is still running.

        `status` returns at once. While a job runs it carries `progress`
        (sampler step, nodes started) when this server queued the job; when it
        has finished, `outputs` with the file path of each result.
        `wait` blocks up to `timeout` seconds and returns the same shape, with
        `timed_out: true` if the job has not ended yet.
        `cancel` stops a running job or removes a waiting one.

        ## Return Format
        {"success": bool, "job_id": str, "status": "pending" | "in_progress" |
         "completed" | "failed" | "cancelled", "progress": {...}, "outputs": [...],
         "error": str, "message": str}

        ## Examples
            comfy_jobs(operation="status", job_id="<id>")
            comfy_jobs(operation="wait", job_id="<id>", timeout=300)
            comfy_jobs(operation="cancel", job_id="<id>")
            comfy_jobs(operation="list", status="in_progress")
        """
        if operation == "list":
            result = await _jobs.list_jobs(status, limit)
            return _reply(result, f"{len(result.get('jobs', []))} of {result.get('total', 0)} job(s).")
        if not job_id:
            return {"success": False, "error": f"job_id is required for {operation}.", "error_type": "validation"}
        if operation == "cancel":
            result = await _jobs.cancel_job(job_id)
            return _reply(result, "Cancelled." if result.get("cancelled") else "Nothing to cancel: the job had ended.")
        if operation == "wait":
            await _jobs.ensure_watcher()
            result = await _jobs.wait_for_job(job_id, timeout)
        else:
            result = await _jobs.get_job(job_id)
        return _reply(result, _describe(result))
