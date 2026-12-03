# NodeRings

[NodeRings](https://noderings.com) is a hosting marketplace: compare VPS plans from independent providers, then
order and manage servers and DNS from one API. The `langchain-noderings` package gives LangChain and LangGraph
agents tools to search plans, order a virtual machine (a Compute Instance), power it, take snapshots, and manage
hosted DNS and SSH keys.

## Overview

### Integration details

| Class | Package | Serializable | JS support | Version |
|---|---|---|---|---|
| `NodeRingsToolkit` | [`langchain-noderings`](https://pypi.org/project/langchain-noderings/) | ❌ | ❌ | ![PyPI](https://img.shields.io/pypi/v/langchain-noderings?label=%20) |

### Tool features

- Read-only by default. Tools that change something need `mode="read_write"`; delete and reinstall also need
  `allow_destructive=True`.
- Every write tool needs `confirm=true` in the call, and delete/reinstall also need the VM's current hostname.
- Optional tag scope (`vm_tag_scope`), dry run (`dry_run=True`), and tool allow/deny lists.
- Sync and native async; compact JSON output; readable error messages.
- Works with LangChain's `HumanInTheLoopMiddleware` for human approval of every change.

## Setup

```bash
pip install -U langchain-noderings
```

### Credentials

Create a service account in the NodeRings console (**Organization → Access Control → Service accounts**) with
only the permissions the agent needs, and set its token:

```python
import getpass
import os

if not os.environ.get("NODERINGS_TOKEN"):
    os.environ["NODERINGS_TOKEN"] = getpass.getpass("NodeRings service-account token: ")
```

Optional: `NODERINGS_ORGANIZATION_ID` to act in another organization the account belongs to.

## Instantiation

```python
from langchain_noderings import NodeRingsToolkit

toolkit = NodeRingsToolkit()  # read-only tools
tools = toolkit.get_tools()
[t.name for t in tools]
```

To let an agent make changes:

```python
toolkit = NodeRingsToolkit(
    mode="read_write",  # add create, power, tag, snapshot and DNS tools
    allow_destructive=False,  # True also adds delete and reinstall tools
    vm_tag_scope="agent-managed",  # only touch VMs with this tag; new VMs get it
    dry_run=False,  # True: describe write calls instead of making them
)
```

Single tools can also be built directly, for example
`NodeRingsSearchPlansTool()` or `NodeRingsGetVirtualMachineTool(token="...")`.

## Invocation

### Directly with args

```python
search = next(t for t in tools if t.name == "noderings_search_plans")
search.invoke({"query": "2 vcpu 4 GB in Amsterdam", "limit": 3})
```

```json
{"plans": [{"plan_id": "…", "region_id": "…", "plan_code": "…", "provider": "…", "city": "Amsterdam",
  "country": "Netherlands", "vcpus": 2, "ram_gb": 4, "disk_gb": 80, "billing_type": "usage",
  "price": {"amount": "0.015", "currency": "USD", "unit": "per compute-hour"}}],
 "total": 1, "truncated": false,
 "understood_as": {"min_vcpus": 2, "min_ram_gb": 4, "city": "Amsterdam", "country": "Netherlands"}}
```

### As a ToolCall

```python
model_generated_tool_call = {
    "args": {"query": "cheapest 1 vcpu in Ashburn"},
    "id": "1",
    "name": "noderings_search_plans",
    "type": "tool_call",
}
search.invoke(model_generated_tool_call)  # a ToolMessage
```

## Use within an agent

```python
from langchain.agents import create_agent

agent = create_agent(model="provider:model-name", tools=NodeRingsToolkit().get_tools())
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
```

For an agent with write tools, require a person's approval before every change:

```python
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

toolkit = NodeRingsToolkit(mode="read_write", vm_tag_scope="agent-managed")
agent = create_agent(
    model="provider:model-name",
    tools=toolkit.get_tools(),
    middleware=[
        HumanInTheLoopMiddleware(
            interrupt_on={name: {"allowed_decisions": ["approve", "reject"]} for name in toolkit.write_tool_names()}
        )
    ],
    checkpointer=InMemorySaver(),
)
config = {"configurable": {"thread_id": "1"}}
result = agent.invoke(
    {"messages": [{"role": "user", "content": "Order the cheapest 2 vCPU server in Amsterdam as web-1."}]}, config
)
# Inspect result["__interrupt__"], then approve or reject:
agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config)
```

Ordering a VM spends money. Usage-billed plans need prepaid credit; if credit is short, the error states the
minimum. Deleting a VM removes its snapshots and backups and releases its addresses; if it was the last VM on its
subscription, the subscription is cancelled and a final usage charge is recorded.

## Tools

| Tool | Kind |
|---|---|
| `noderings_search_plans`, `noderings_get_plan`, `noderings_list_locations`, `noderings_compare_providers` | read |
| `noderings_list_distros`, `noderings_list_ssh_keys`, `noderings_get_account` | read |
| `noderings_list_virtual_machines`, `noderings_get_virtual_machine`, `noderings_list_snapshots` | read |
| `noderings_list_dns_zones`, `noderings_list_dns_records` | read |
| `noderings_search_domains`, `noderings_check_domains`, `noderings_list_tld_prices`, `noderings_get_domain_order` | read |
| `noderings_list_domains`, `noderings_get_domain`, `noderings_list_domain_events`, `noderings_list_domain_contacts` | read |
| `noderings_create_ssh_key`, `noderings_create_virtual_machine`, `noderings_power_virtual_machine` | write |
| `noderings_tag_virtual_machine`, `noderings_create_snapshot`, `noderings_create_dns_zone`, `noderings_upsert_dns_record` | write |
| `noderings_create_domain_order`, `noderings_renew_domain`, `noderings_checkout_domain_order` (spends money) | write |
| `noderings_set_domain_nameservers`, `noderings_set_domain_auto_renew`, `noderings_set_domain_transfer_lock`, `noderings_set_domain_dnssec` | write |
| `noderings_reinstall_virtual_machine`, `noderings_delete_virtual_machine`, `noderings_delete_dns_record`, `noderings_delete_ssh_key` | destructive |

Not supported by the API: block volumes, load balancers, resizing a running VM, custom image upload, and webhooks.

## API reference

- Package README: <https://github.com/noderings/langchain-noderings#readme>
- NodeRings docs: <https://docs.noderings.com>
- Python SDK: <https://github.com/noderings/noderings-python>
- API description: <https://api.noderings.com/v1/openapi.json>
