"""An agent with read-only NodeRings tools: it can look things up but change nothing.

pip install langchain-noderings langchain langchain-anthropic   # or another model provider
export NODERINGS_TOKEN=...
export MODEL=anthropic:claude-sonnet-5-5                       # any tool-calling chat model
python examples/agent_readonly.py
"""

from __future__ import annotations

import os

from langchain.agents import create_agent

from langchain_noderings import NodeRingsToolkit


def main() -> None:
    toolkit = NodeRingsToolkit(mode="read_only")
    agent = create_agent(
        model=os.environ["MODEL"],
        tools=toolkit.get_tools(),
        system_prompt="You help with NodeRings servers. Quote prices only from noderings_search_plans.",
    )
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Which of my servers are stopped, and what would a 4 GB plan in Amsterdam cost?",
                }
            ]
        }
    )
    print(result["messages"][-1].content)


if __name__ == "__main__":
    main()
