"""examples/agent_hitl.py really pauses before a write and runs it only after approval."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("langchain", reason="the agent examples need langchain 1.5+ (Python 3.11+)")

from conftest import KEY_ID, PLAN_ID, REGION_ID, FakeAPI
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.types import Command

from langchain_noderings import NodeRingsToolkit

EXAMPLE = Path(__file__).parents[2] / "examples" / "agent_hitl.py"


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedModel:
        return self


def load_example() -> Any:
    spec = importlib.util.spec_from_file_location("agent_hitl", EXAMPLE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agent_hitl"] = mod
    spec.loader.exec_module(mod)
    return mod


def script() -> ScriptedModel:
    call = {
        "name": "noderings_create_virtual_machine",
        "id": "call-1",
        "args": {
            "hostname": "web-1",
            "plan_id": PLAN_ID,
            "region_id": REGION_ID,
            "distro": "DISTRO_UBUNTU_24_04",
            "ssh_key_ids": [KEY_ID],
            "confirm": True,
        },
    }
    return ScriptedModel(messages=iter([AIMessage(content="", tool_calls=[call]), AIMessage(content="Done.")]))


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_hitl_example(decision: str, make_toolkit: Any, api: FakeAPI) -> None:
    toolkit: NodeRingsToolkit = make_toolkit(allow_destructive=False, vm_tag_scope="agent-managed")
    agent = load_example().build_agent(script(), toolkit)
    config = {"configurable": {"thread_id": "t1"}}

    result = agent.invoke({"messages": [{"role": "user", "content": "order web-1"}]}, config)
    (interrupt,) = result["__interrupt__"]
    (request,) = interrupt.value["action_requests"]
    assert request["name"] == "noderings_create_virtual_machine"
    assert api.find("POST", "/v1/virtual-machines") == []  # nothing ordered yet

    result = agent.invoke(Command(resume={"decisions": [{"type": decision}]}), config)
    created = api.find("POST", "/v1/virtual-machines")
    if decision == "approve":
        (r,) = created
        assert r.body["tags"] == ["agent-managed"]
        tool_msg = next(m for m in result["messages"] if m.type == "tool")
        assert json.loads(tool_msg.content)["cost"]["price"]["amount"] == "0.015"
    else:
        assert created == []
    assert result["messages"][-1].content == "Done."
