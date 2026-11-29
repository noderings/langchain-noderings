"""Live tests run against the real NodeRings API and only when NODERINGS_TOKEN is set."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

HERE = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if os.environ.get("NODERINGS_TOKEN"):
        return
    skip = pytest.mark.skip(reason="NODERINGS_TOKEN is not set")
    for item in items:
        if HERE in item.path.parents:
            item.add_marker(skip)
