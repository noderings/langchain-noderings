"""SDK exceptions become short messages; the token never leaks."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from conftest import KEY_ID, PLAN_ID, REGION_ID, TOKEN, VM_ID, FakeAPI, vm
from noderings import APIConnectionError, NodeRings, WaitTimeoutError
from noderings import models as m

from langchain_noderings import NodeRingsToolkit
from langchain_noderings._errors import message_for

GET_VM = f"/v1/virtual-machines/{VM_ID}"


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, {"code": 16, "message": "bad token " + TOKEN}, "The NodeRings token is missing, invalid or expired"),
        (403, {"code": 7, "message": "no"}, "lacks permission for this action (PERMISSION_DENIED)"),
        (404, {"code": 5, "message": "gone"}, f"Not found: virtual machine {VM_ID}. List the resources first"),
        (
            409,
            {"code": 6, "message": "Domain already hosted."},
            "Already exists: Domain already hosted. Use the existing",
        ),
        (409, {"code": 10, "message": "aborted"}, "Another operation on this resource is still running"),
        (400, {"code": 9, "message": "operation in progress"}, "Another operation on this resource is still running"),
        (
            429,
            {
                "code": 8,
                "message": "limit",
                "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "VM_LIMIT_REACHED"}],
            },
            "A plan limit was reached (VM_LIMIT_REACHED).",
        ),
        (429, {"code": 8, "message": "slow down"}, "NodeRings is rate-limiting requests"),
        (
            400,
            {"code": 3, "message": "prepaid credit of at least 5.00 USD is required"},
            "prepaid credit of at least 5.00 USD is required",
        ),
        (500, {"code": 13, "message": "boom"}, "NodeRings is not reachable right now"),
        (503, {"code": 14, "message": "down"}, "NodeRings is not reachable right now"),
        (422, {"code": 3, "message": "unprocessable thing"}, "unprocessable thing"),
    ],
)
def test_api_errors(status: int, body: dict[str, Any], expected: str, tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("GET", GET_VM, body, status)
    tool = tools["noderings_get_virtual_machine"]
    out = tool.invoke({"vm_id": VM_ID})
    assert out.startswith("NodeRings error: ")
    assert expected in out
    assert TOKEN not in out
    assert asyncio.run(tool.ainvoke({"vm_id": VM_ID})) == out


def test_error_is_a_tool_message_with_error_status(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("GET", GET_VM, {"code": 5, "message": "gone"}, 404)
    msg = tools["noderings_get_virtual_machine"].invoke(
        {"name": "noderings_get_virtual_machine", "args": {"vm_id": VM_ID}, "id": "1", "type": "tool_call"}
    )
    assert msg.status == "error"
    assert "Not found" in msg.content


def test_connection_errors(api: FakeAPI) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    c = NodeRings(TOKEN, http_client=httpx.Client(transport=httpx.MockTransport(fail)), max_retries=0)
    tool = NodeRingsToolkit(client=c).get_tools()[0]
    assert tool.invoke({"query": "x"}) == "NodeRings error: NodeRings is not reachable right now. Try again later."


def test_wait_timeout(tools: dict[str, Any], api: FakeAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    import langchain_noderings.tools.base as base

    monkeypatch.setattr(base, "WAIT_INTERVAL", 0.0)
    monkeypatch.setattr(base, "WAIT_TIMEOUT", 0.0)
    api.on("GET", GET_VM, vm(status="OPERATION_STATUS_CREATED"))
    args = {
        "hostname": "web-2",
        "plan_id": PLAN_ID,
        "region_id": REGION_ID,
        "distro": "DISTRO_UBUNTU_24_04",
        "ssh_key_ids": [KEY_ID],
        "wait": True,
        "confirm": True,
    }
    tool = tools["noderings_create_virtual_machine"]
    out = tool.invoke(args)
    assert out == (
        f"NodeRings error: The VM was created but did not start within the wait time. Its id is {VM_ID}; "
        "check it with noderings_get_virtual_machine."
    )
    assert asyncio.run(tool.ainvoke(args)) == out


def test_message_for_other_cases() -> None:
    assert "not reachable" in message_for(APIConnectionError("x"))
    assert "Its id is abc" in message_for(WaitTimeoutError("t"), ident="abc")
    last = m.VirtualMachine(id="vm-9")
    assert "Its id is vm-9" in message_for(WaitTimeoutError("t", last))
    assert message_for(RuntimeError("x")) == "NodeRings error: Unexpected error."


def test_unexpected_exceptions_propagate(tools: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from langchain_noderings.tools.account import NodeRingsGetAccountTool

    async def boom(self: Any, api: Any, a: Any) -> str:
        raise KeyError("bug")

    monkeypatch.setattr(NodeRingsGetAccountTool, "_invoke", boom)
    with pytest.raises(KeyError):
        tools["noderings_get_account"].invoke({})
