"""Virtual machine snapshots (list and create; restore and delete are not exposed in v0.1)."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from .. import _format as f
from .._safety import ToolKind
from .base import CONFIRM_DESCRIPTION, Api, NodeRingsBaseTool
from .virtual_machines import VMId, VMIdInput


class NodeRingsListSnapshotsTool(NodeRingsBaseTool):
    name: str = "noderings_list_snapshots"
    description: str = "List the snapshots of one virtual machine."
    args_schema: type[BaseModel] = VMIdInput
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: VMIdInput) -> str:
        limit = self.policy.max_list_items
        rows, total = await api.collect(lambda c: c.snapshot.list_snapshots_all(a.vm_id), limit)
        return self.out(f.capped((f.snapshot(s) for s in rows), "snapshots", limit, total))


class CreateSnapshotInput(BaseModel):
    vm_id: str = VMId
    description: str | None = Field(default=None, max_length=200, description="Optional note, e.g. 'before upgrade'.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsCreateSnapshotTool(NodeRingsBaseTool):
    name: str = "noderings_create_snapshot"
    description: str = "Create a snapshot of a virtual machine's disk. Set confirm=true only after the user agreed."
    args_schema: type[BaseModel] = CreateSnapshotInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: CreateSnapshotInput) -> str:
        self.require_confirm(a)
        await self.scoped_vm(api, a.vm_id)
        desc = a.description.strip() if a.description else None
        path = f"/v1/virtual-machines/{a.vm_id}/snapshots"
        if (d := self.dry("POST", path, {"description": desc})) is not None:
            return d
        r = await api.call(lambda c: c.snapshot.create_snapshot(a.vm_id, description=desc))
        return self.out({"snapshot": f.snapshot(r.snapshot) if r.snapshot else None})
