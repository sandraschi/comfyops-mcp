"""REST routes behind the dashboard's ComfyUI install, start and restart buttons."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from comfyops_mcp import rest_server as rest

SRV = "comfyops_mcp.rest_server._srv."


def _client() -> TestClient:
    return TestClient(
        Starlette(
            routes=[
                Route("/api/comfyui/status", endpoint=rest.api_comfyui_status),
                Route("/api/comfyui/start", endpoint=rest.api_comfyui_start, methods=["POST"]),
                Route("/api/comfyui/stop", endpoint=rest.api_comfyui_stop, methods=["POST"]),
                Route("/api/comfyui/restart", endpoint=rest.api_comfyui_restart, methods=["POST"]),
                Route("/api/comfyui/install", endpoint=rest.api_comfyui_install, methods=["POST"]),
            ]
        )
    )


def test_status_passes_the_state_through():
    state = {"install": {"dir": "D:/ComfyUI", "installed": False}, "running": False, "url": "http://x"}
    with patch(SRV + "status", new=AsyncMock(return_value=state)) as status:
        body = _client().get("/api/comfyui/status").json()
        status.assert_awaited_once_with(False)
        _client().get("/api/comfyui/status?check_update=1")
        status.assert_awaited_with(True)
    assert body == {"ok": True, **state}


def test_start_reports_failure_in_the_body_not_the_status_code():
    failed = {"ok": False, "error": "no python", "error_type": "start", "log_tail": ["boom"]}
    with patch(SRV + "start", new=AsyncMock(return_value=failed)):
        response = _client().post("/api/comfyui/start")
    assert response.status_code == 200 and response.json() == failed


def test_restart_stops_then_starts():
    with (
        patch(SRV + "stop", new=AsyncMock(return_value={"ok": True, "stopped": True})) as stop,
        patch(SRV + "start", new=AsyncMock(return_value={"ok": True, "started": True, "pid": 5})) as start,
    ):
        body = _client().post("/api/comfyui/restart", json={}).json()
        stop.assert_awaited_once_with(False)
        start.assert_awaited_once()
    assert body["started"] is True


def test_restart_with_jobs_queued_is_refused_until_forced():
    busy = {"ok": False, "error": "2 job(s) are running or waiting.", "error_type": "busy"}
    with (
        patch(SRV + "stop", new=AsyncMock(return_value=busy)) as stop,
        patch(SRV + "start", new=AsyncMock()) as start,
    ):
        body = _client().post("/api/comfyui/restart").json()
        start.assert_not_awaited()
        assert body["error_type"] == "busy"
        stop.return_value = {"ok": True, "stopped": True}
        start.return_value = {"ok": True, "started": True}
        forced = _client().post("/api/comfyui/restart", json={"force": True}).json()
        stop.assert_awaited_with(True)
    assert forced["ok"] is True


def test_install_starts_the_background_task():
    launched = {"ok": True, "operation": "install", "state": "running"}
    with patch(SRV + "install", new=MagicMock(return_value=launched)) as install:
        body = _client().post("/api/comfyui/install").json()
        install.assert_called_once_with(False)
        _client().post("/api/comfyui/install", json={"cpu_only": True})
        install.assert_called_with(True)
    assert body == launched


def test_a_body_that_is_not_an_object_is_ignored():
    with patch(SRV + "stop", new=AsyncMock(return_value={"ok": True, "stopped": False})) as stop:
        _client().post("/api/comfyui/stop", content="[1]", headers={"content-type": "application/json"})
        _client().post("/api/comfyui/stop", content="{broken", headers={"content-type": "application/json"})
        assert stop.await_args_list == [((False,),), ((False,),)]


def test_request_log_counts_api_calls_but_not_itself():
    from starlette.middleware import Middleware

    async def ping(request):
        return rest.JSONResponse({"ok": True})

    client = TestClient(
        Starlette(
            routes=[
                Route("/api/ping", endpoint=ping),
                Route("/health", endpoint=ping),
                Route("/api/v1/request-log", endpoint=rest.api_request_log),
            ],
            middleware=[Middleware(rest.RequestLogMiddleware)],
        )
    )
    before = client.get("/api/v1/request-log").json()["count"]
    client.get("/api/ping")
    client.get("/api/ping")
    client.get("/health")
    after = client.get("/api/v1/request-log").json()
    assert after["count"] == before + 2
    assert after["requests"][-1]["path"] == "/api/ping"
