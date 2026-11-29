"""An agent that may order and change servers, but only after a person approves each change.

HumanInTheLoopMiddleware pauses the agent before every write tool call; the
checkpointer keeps the paused run so it can be resumed with the decision.

    pip install langchain-noderings langchain langgraph langchain-anthropic   # or another provider
    export NODERINGS_TOKEN=...
    export MODEL=anthropic:claude-sonnet-5-5                                 # any tool-calling chat model
    python examples/agent_hitl.py
"""

from __future__ import annotations

import json
import os
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from langchain_noderings import NodeRingsToolkit


def build_agent(model: Any, toolkit: NodeRingsToolkit) -> Any:
    # Pause before every tool that changes something; the person may approve or reject it.
    interrupt_on: dict[str, Any] = {
        name: {"allowed_decisions": ["approve", "reject"]} for name in toolkit.write_tool_names()
    }
    return create_agent(
        model=model,
        tools=toolkit.get_tools(),
        system_prompt=(
            "You manage NodeRings servers. Quote prices only from noderings_search_plans. "
            "Ask before any action that costs money or changes resources."
        ),
        middleware=[HumanInTheLoopMiddleware(interrupt_on=interrupt_on)],
        checkpointer=InMemorySaver(),
    )


def main() -> None:
    toolkit = NodeRingsToolkit(mode="read_write", vm_tag_scope="agent-managed")
    agent = build_agent(os.environ["MODEL"], toolkit)
    config: RunnableConfig = {"configurable": {"thread_id": "demo-1"}}

    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Find the cheapest 2 vCPU server in Amsterdam and order it as web-1 with my "
                    "'laptop' SSH key. Yes, I agree to the price you find.",
                }
            ]
        },
        config,
    )
    # Every pending write call stops here until a person decides.
    while result.get("__interrupt__"):
        decisions = []
        for interrupt in result["__interrupt__"]:
            for request in interrupt.value["action_requests"]:
                print(f"\nThe agent wants to call {request['name']} with:")
                print(json.dumps(request["args"], indent=2))
                answer = input("Approve? [y/N] ").strip().lower()
                decisions.append({"type": "approve"} if answer == "y" else {"type": "reject"})
        result = agent.invoke(Command(resume={"decisions": decisions}), config)

    print(result["messages"][-1].content)


if __name__ == "__main__":
    main()
