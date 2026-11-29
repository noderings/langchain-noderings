"""Operating system catalog."""

from __future__ import annotations

from pydantic import BaseModel

from .. import _format as f
from .base import Api, NodeRingsBaseTool
from .marketplace import NoInput


class NodeRingsListDistrosTool(NodeRingsBaseTool):
    name: str = "noderings_list_distros"
    description: str = (
        "List the operating systems a new virtual machine can run. Use the 'distro' value (for example "
        "DISTRO_UBUNTU_24_04) in noderings_create_virtual_machine."
    )
    args_schema: type[BaseModel] = NoInput

    async def _invoke(self, api: Api, a: NoInput) -> str:
        r = await api.call(lambda c: c.metadata.list_distros())
        rows = [f.distro(d) for d in r.distros if f.enum_word(d.distro) is not None]
        return self.out(f.capped(rows, "distros", self.policy.max_list_items))
