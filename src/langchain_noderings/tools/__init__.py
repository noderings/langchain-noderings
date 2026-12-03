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
from .domains import (
    NodeRingsCheckDomainsTool,
    NodeRingsCheckoutDomainOrderTool,
    NodeRingsCreateDomainOrderTool,
    NodeRingsGetDomainOrderTool,
    NodeRingsGetDomainTool,
    NodeRingsListDomainContactsTool,
    NodeRingsListDomainEventsTool,
    NodeRingsListDomainsTool,
    NodeRingsListTldPricesTool,
    NodeRingsRenewDomainTool,
    NodeRingsSearchDomainsTool,
    NodeRingsSetDomainAutoRenewTool,
    NodeRingsSetDomainDnssecTool,
    NodeRingsSetDomainNameserversTool,
    NodeRingsSetDomainTransferLockTool,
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
    NodeRingsSearchDomainsTool,
    NodeRingsCheckDomainsTool,
    NodeRingsListTldPricesTool,
    NodeRingsListDomainsTool,
    NodeRingsGetDomainTool,
    NodeRingsListDomainEventsTool,
    NodeRingsListDomainContactsTool,
    NodeRingsGetDomainOrderTool,
    NodeRingsGetAccountTool,
    NodeRingsCreateSSHKeyTool,
    NodeRingsCreateVirtualMachineTool,
    NodeRingsPowerVirtualMachineTool,
    NodeRingsTagVirtualMachineTool,
    NodeRingsCreateSnapshotTool,
    NodeRingsCreateDNSZoneTool,
    NodeRingsUpsertDNSRecordTool,
    NodeRingsCreateDomainOrderTool,
    NodeRingsRenewDomainTool,
    NodeRingsCheckoutDomainOrderTool,
    NodeRingsSetDomainNameserversTool,
    NodeRingsSetDomainAutoRenewTool,
    NodeRingsSetDomainTransferLockTool,
    NodeRingsSetDomainDnssecTool,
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
    "NodeRingsCheckDomainsTool",
    "NodeRingsCheckoutDomainOrderTool",
    "NodeRingsCompareProvidersTool",
    "NodeRingsCreateDNSZoneTool",
    "NodeRingsCreateDomainOrderTool",
    "NodeRingsCreateSSHKeyTool",
    "NodeRingsCreateSnapshotTool",
    "NodeRingsCreateVirtualMachineTool",
    "NodeRingsDeleteDNSRecordTool",
    "NodeRingsDeleteSSHKeyTool",
    "NodeRingsDeleteVirtualMachineTool",
    "NodeRingsGetAccountTool",
    "NodeRingsGetDomainOrderTool",
    "NodeRingsGetDomainTool",
    "NodeRingsGetPlanTool",
    "NodeRingsGetVirtualMachineTool",
    "NodeRingsListDNSRecordsTool",
    "NodeRingsListDNSZonesTool",
    "NodeRingsListDistrosTool",
    "NodeRingsListDomainContactsTool",
    "NodeRingsListDomainEventsTool",
    "NodeRingsListDomainsTool",
    "NodeRingsListLocationsTool",
    "NodeRingsListSSHKeysTool",
    "NodeRingsListSnapshotsTool",
    "NodeRingsListTldPricesTool",
    "NodeRingsListVirtualMachinesTool",
    "NodeRingsPowerVirtualMachineTool",
    "NodeRingsReinstallVirtualMachineTool",
    "NodeRingsRenewDomainTool",
    "NodeRingsSearchDomainsTool",
    "NodeRingsSearchPlansTool",
    "NodeRingsSetDomainAutoRenewTool",
    "NodeRingsSetDomainDnssecTool",
    "NodeRingsSetDomainNameserversTool",
    "NodeRingsSetDomainTransferLockTool",
    "NodeRingsTagVirtualMachineTool",
    "NodeRingsUpsertDNSRecordTool",
    "tool_name",
]
