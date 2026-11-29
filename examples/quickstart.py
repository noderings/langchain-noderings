"""List the tools and call two of them directly, without an agent.

export NODERINGS_TOKEN=...   # a service-account token
python examples/quickstart.py
"""

from __future__ import annotations

import json

from langchain_noderings import NodeRingsToolkit


def main() -> None:
    toolkit = NodeRingsToolkit()  # read-only by default
    tools = {tool.name: tool for tool in toolkit.get_tools()}
    print("Tools:", ", ".join(sorted(tools)))

    account = json.loads(tools["noderings_get_account"].invoke({}))
    print("Organization:", account["organization"]["name"])

    plans = json.loads(tools["noderings_search_plans"].invoke({"query": "2 vcpu 4 GB", "limit": 3}))
    for plan in plans["plans"]:
        price = plan.get("price") or {}
        print(
            f"{plan['plan_code']:<20} {plan['provider']:<20} {plan['city']}, {plan['country']}  "
            f"{price.get('amount')} {price.get('currency')} {price.get('unit')}"
        )


if __name__ == "__main__":
    main()
