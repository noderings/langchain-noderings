"""Which organization the token acts for."""

from __future__ import annotations

from pydantic import BaseModel

from .. import _format as f
from .base import Api, NodeRingsBaseTool
from .marketplace import NoInput


class NodeRingsGetAccountTool(NodeRingsBaseTool):
    name: str = "noderings_get_account"
    description: str = (
        "Show which NodeRings organization this token acts for (name and id). Use it to confirm the account "
        "before making changes."
    )
    args_schema: type[BaseModel] = NoInput

    async def _invoke(self, api: Api, a: NoInput) -> str:
        r = await api.call(lambda c: c.organization.get_organization())
        return self.out({"organization": f.organization(r.organization) if r.organization else None})
