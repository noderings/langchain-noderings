"""LangChain's standard unit tests, one class per tool."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

pytest.importorskip("langchain_tests", reason="langchain-tests needs Python 3.11+")

from conftest import TOKEN, FakeAPI
from langchain_tests.unit_tests import ToolsUnitTests
from noderings import AsyncNodeRings, NodeRings
from test_tools import CALLS

from langchain_noderings import tools as t
from langchain_noderings.tools import ALL_TOOLS, tool_name

_EXAMPLES = dict(CALLS)


def _params() -> dict[str, Any]:
    api = FakeAPI()
    return {
        "client": NodeRings(TOKEN, http_client=httpx.Client(transport=httpx.MockTransport(api)), max_retries=0),
        "async_client": AsyncNodeRings(
            TOKEN, http_client=httpx.AsyncClient(transport=httpx.MockTransport(api)), max_retries=0
        ),
    }


def _make(cls: type[t.NodeRingsBaseTool]) -> type[ToolsUnitTests]:
    name = tool_name(cls)

    class _Test(ToolsUnitTests):
        @property
        def tool_constructor(self) -> type[t.NodeRingsBaseTool]:
            return cls

        @property
        def tool_constructor_params(self) -> dict[str, Any]:
            return _params()

        @property
        def tool_invoke_params_example(self) -> dict[str, Any]:
            return dict(_EXAMPLES[name])

        @property
        def init_from_env_params(self) -> tuple[dict[str, str], dict[str, Any], dict[str, Any]]:
            return (
                {"NODERINGS_TOKEN": TOKEN},
                {"base_url": "https://api.example.test"},
                {"base_url": "https://api.example.test"},
            )

    _Test.__name__ = f"Test{cls.__name__}"
    return _Test


for _cls in ALL_TOOLS:
    _test = _make(_cls)
    globals()[_test.__name__] = _test
del _cls, _test
