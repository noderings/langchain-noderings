"""Every NodeRings tool, in the order the toolkit returns them."""

from __future__ import annotations

from .account import NodeRingsGetAccountTool
from .base import NodeRingsBaseTool
from .catalog import NodeRingsListDistrosTool
from .dns import (
    NodeRingsCreateDNSZoneTool,
    NodeRingsDeleteDNSRecordTool,
    NodeRingsListDNSRecordsTool,
    NodeRingsListDNSZonesTool,
    NodeRingsUpsertDNSRecordTool,
)
from .marketplace import (
    NodeRingsCompareProvidersTool,
    NodeRingsGetPlanTool,
    NodeRingsListLocationsTool,
    NodeRingsSearchPlansTool,
)
from .snapshots import NodeRingsCreateSnapshotTool, NodeRingsListSnapshotsTool
from .ssh_keys import NodeRingsCreateSSHKeyTool, NodeRingsDeleteSSHKeyTool, NodeRingsListSSHKeysTool
from .virtual_machines import (
    NodeRingsCreateVirtualMachineTool,
    NodeRingsDeleteVirtualMachineTool,
    NodeRingsGetVirtualMachineTool,
    NodeRingsListVirtualMachinesTool,
    NodeRingsPowerVirtualMachineTool,
    NodeRingsReinstallVirtualMachineTool,
    NodeRingsTagVirtualMachineTool,
)

ALL_TOOLS: tuple[type[NodeRingsBaseTool], ...] = (
    NodeRingsSearchPlansTool,
    NodeRingsGetPlanTool,
    NodeRingsListLocationsTool,
    NodeRingsCompareProvidersTool,
    NodeRingsListDistrosTool,
    NodeRingsListSSHKeysTool,
    NodeRingsListVirtualMachinesTool,
    NodeRingsGetVirtualMachineTool,
    NodeRingsListSnapshotsTool,
    NodeRingsListDNSZonesTool,
    NodeRingsListDNSRecordsTool,
    NodeRingsGetAccountTool,
    NodeRingsCreateSSHKeyTool,
    NodeRingsCreateVirtualMachineTool,
    NodeRingsPowerVirtualMachineTool,
    NodeRingsTagVirtualMachineTool,
    NodeRingsCreateSnapshotTool,
    NodeRingsCreateDNSZoneTool,
    NodeRingsUpsertDNSRecordTool,
    NodeRingsReinstallVirtualMachineTool,
    NodeRingsDeleteVirtualMachineTool,
    NodeRingsDeleteDNSRecordTool,
    NodeRingsDeleteSSHKeyTool,
)


def tool_name(cls: type[NodeRingsBaseTool]) -> str:
    return str(cls.model_fields["name"].default)


__all__ = [
    "ALL_TOOLS",
    "NodeRingsBaseTool",
    "NodeRingsCompareProvidersTool",
    "NodeRingsCreateDNSZoneTool",
    "NodeRingsCreateSSHKeyTool",
    "NodeRingsCreateSnapshotTool",
    "NodeRingsCreateVirtualMachineTool",
    "NodeRingsDeleteDNSRecordTool",
    "NodeRingsDeleteSSHKeyTool",
    "NodeRingsDeleteVirtualMachineTool",
    "NodeRingsGetAccountTool",
    "NodeRingsGetPlanTool",
    "NodeRingsGetVirtualMachineTool",
    "NodeRingsListDNSRecordsTool",
    "NodeRingsListDNSZonesTool",
    "NodeRingsListDistrosTool",
    "NodeRingsListLocationsTool",
    "NodeRingsListSSHKeysTool",
    "NodeRingsListSnapshotsTool",
    "NodeRingsListVirtualMachinesTool",
    "NodeRingsPowerVirtualMachineTool",
    "NodeRingsReinstallVirtualMachineTool",
    "NodeRingsSearchPlansTool",
    "NodeRingsTagVirtualMachineTool",
    "NodeRingsUpsertDNSRecordTool",
    "tool_name",
]
