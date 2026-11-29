"""LangChain's standard integration tests for the read-only tools."""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.live

pytest.importorskip("langchain_tests", reason="langchain-tests needs Python 3.11+")

from langchain_tests.integration_tests import ToolsIntegrationTests  # noqa: E402

from langchain_noderings import (  # noqa: E402
    NodeRingsGetAccountTool,
    NodeRingsListDistrosTool,
    NodeRingsListDNSZonesTool,
    NodeRingsListLocationsTool,
    NodeRingsListSSHKeysTool,
    NodeRingsListVirtualMachinesTool,
    NodeRingsSearchPlansTool,
)
from langchain_noderings.tools import NodeRingsBaseTool  # noqa: E402

READ_TOOLS: list[tuple[type[NodeRingsBaseTool], dict[str, Any]]] = [
    (NodeRingsSearchPlansTool, {"query": "2 vcpu", "limit": 3}),
    (NodeRingsListLocationsTool, {}),
    (NodeRingsListDistrosTool, {}),
    (NodeRingsListSSHKeysTool, {}),
    (NodeRingsListVirtualMachinesTool, {"limit": 5}),
    (NodeRingsListDNSZonesTool, {}),
    (NodeRingsGetAccountTool, {}),
]


def _make(cls: type[NodeRingsBaseTool], example: dict[str, Any]) -> type[ToolsIntegrationTests]:
    class _Test(ToolsIntegrationTests):
        @property
        def tool_constructor(self) -> type[NodeRingsBaseTool]:
            return cls

        @property
        def tool_invoke_params_example(self) -> dict[str, Any]:
            return dict(example)

    _Test.__name__ = f"TestLive{cls.__name__}"
    return _Test


for _cls, _example in READ_TOOLS:
    _t = _make(_cls, _example)
    globals()[_t.__name__] = _t
del _cls, _example, _t
