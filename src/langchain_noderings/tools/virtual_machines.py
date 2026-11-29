"""Virtual machine (Compute Instance) tools."""

from __future__ import annotations

import re
from typing import Any, ClassVar, Literal

from langchain_core.tools import ToolException
from noderings import NotFoundError, WaitTimeoutError
from noderings import models as m
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import _format as f
from .._errors import PREFIX
from .._safety import RefusedError, ToolKind
from .base import CONFIRM_DESCRIPTION, UUID_PATTERN, Api, NodeRingsBaseTool, check_tags

HOSTNAME_PATTERN = r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
DISTRO_PATTERN = r"^DISTRO_[A-Z0-9_]+$"

_STATUS = {
    "started": "OPERATION_STATUS_STARTED",
    "stopped": "OPERATION_STATUS_STOPPED",
    "created": "OPERATION_STATUS_CREATED",
    "reinstalling": "OPERATION_STATUS_REINSTALLING",
}

VMId = Field(pattern=UUID_PATTERN, description="Virtual machine id from noderings_list_virtual_machines.")
SSHKeyIds = Field(min_length=1, max_length=20, description="One or more SSH key ids from noderings_list_ssh_keys.")


def _check_key_ids(v: list[str]) -> list[str]:
    out = []
    for k in v:
        k = k.strip()
        if not re.match(UUID_PATTERN, k):
            raise ValueError("each ssh_key_ids entry must be an id from noderings_list_ssh_keys")
        if k not in out:
            out.append(k)
    return out


# --- read -------------------------------------------------------------------


class ListVirtualMachinesInput(BaseModel):
    status: Literal["started", "stopped", "created", "reinstalling"] | None = Field(
        default=None, description="Only VMs in this state."
    )
    tag: str | None = Field(default=None, max_length=63, description="Only VMs that carry this tag.")
    limit: int = Field(default=50, ge=1, le=1000, description="Most VMs to return.")


class NodeRingsListVirtualMachinesTool(NodeRingsBaseTool):
    name: str = "noderings_list_virtual_machines"
    description: str = (
        "List the organization's virtual machines with id, hostname, status, provider, city, plan, IPv4, IPv6 and "
        "tags. Optionally filter by status or by a tag."
    )
    args_schema: type[BaseModel] = ListVirtualMachinesInput

    async def _invoke(self, api: Api, a: ListVirtualMachinesInput) -> str:
        limit = min(a.limit, self.policy.max_list_items)
        status = _STATUS[a.status] if a.status else None
        tag = a.tag.strip() if a.tag else None

        def keep(vm: m.VirtualMachine) -> bool:
            return tag is None or tag in vm.tags

        rows, total = await api.collect(
            lambda c: c.virtual_machine.list_virtual_machines_all(filter_operation_status=status), limit, keep
        )
        return self.out(f.capped((f.virtual_machine(vm) for vm in rows), "virtual_machines", limit, total))


class VMIdInput(BaseModel):
    vm_id: str = VMId


class NodeRingsGetVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_get_virtual_machine"
    description: str = (
        "Get one virtual machine by id, including status, IPv4 and IPv6 when allocated, specs, tags and backup "
        "status. A VM that is still provisioning can have empty addresses; call again later."
    )
    args_schema: type[BaseModel] = VMIdInput
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: VMIdInput) -> str:
        vm = await api.call(lambda c: c.virtual_machine.get_virtual_machine(a.vm_id))
        return self.out({"virtual_machine": f.virtual_machine(vm, detail=True)})


# --- create -------------------------------------------------------------------


class CreateVirtualMachineInput(BaseModel):
    hostname: str = Field(
        min_length=1,
        max_length=63,
        pattern=HOSTNAME_PATTERN,
        description="Hostname: letters, digits and hyphens, e.g. 'web-1'.",
    )
    plan_id: str = Field(pattern=UUID_PATTERN, description="plan_id from noderings_search_plans.")
    region_id: str = Field(pattern=UUID_PATTERN, description="region_id from the same noderings_search_plans result.")
    distro: str = Field(
        pattern=DISTRO_PATTERN, description="'distro' value from noderings_list_distros, e.g. DISTRO_UBUNTU_24_04."
    )
    ssh_key_ids: list[str] = SSHKeyIds
    tags: list[str] = Field(default_factory=list, max_length=20, description="Optional labels for the VM.")
    cloud_init_user_data_id: str | None = Field(
        default=None, pattern=UUID_PATTERN, description="Optional id of a cloud-init profile saved in the organization."
    )
    wait: bool = Field(
        default=False, description="Wait up to 15 minutes for the VM to start and return its IP addresses."
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION + " This order costs money.")

    @field_validator("ssh_key_ids")
    @classmethod
    def _keys(cls, v: list[str]) -> list[str]:
        return _check_key_ids(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return check_tags(v)

    @field_validator("hostname")
    @classmethod
    def _host(cls, v: str) -> str:
        return v.lower()


class NodeRingsCreateVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_create_virtual_machine"
    description: str = (
        "Order a new virtual machine on NodeRings. THIS SPENDS MONEY: tell the user the plan, provider, location "
        "and price from noderings_search_plans first and set confirm=true only after they agree. Needs hostname, "
        "plan_id, region_id, distro (from noderings_list_distros) and at least one ssh_key_ids entry; passwords "
        "are not supported. Usage-billed plans need prepaid credit; if credit is short the error states the "
        "minimum. With wait=true, waits up to 15 minutes for the VM to start and returns its IP addresses. Users "
        "connect with their own private key, usually as root@<ipv4> on standard images."
    )
    args_schema: type[BaseModel] = CreateVirtualMachineInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("plan", "plan_id")

    async def _invoke(self, api: Api, a: CreateVirtualMachineInput) -> str:
        self.require_confirm(a)
        plan = await api.call(lambda c: c.marketplace.get_marketplace_plan(a.plan_id))
        regions = {r.region_id for r in plan.plan_regions} | ({plan.region_id} if plan.region_id else set())
        if regions and a.region_id not in regions:
            raise RefusedError(
                "region_id is not a region of this plan. Use a region_id from noderings_get_plan or the same "
                "noderings_search_plans result."
            )
        tags = list(a.tags)
        if self.policy.vm_tag_scope and self.policy.vm_tag_scope not in tags:
            tags.append(self.policy.vm_tag_scope)
        body: dict[str, Any] = {
            "hostname": a.hostname,
            "plan_id": a.plan_id,
            "region_id": a.region_id,
            "distro": a.distro,
            "ssh_key_ids": a.ssh_key_ids,
            "tags": tags,
            "cloud_init_user_data_id": a.cloud_init_user_data_id,
        }
        cost = f.plan_cost(plan)
        if (d := self.dry("POST", "/v1/virtual-machines", body, cost=cost)) is not None:
            return d
        try:
            r = await api.call(lambda c: c.virtual_machine.create_virtual_machine(**body))
        except NotFoundError:
            # The plan was just read, so the missing id is another one in the body.
            raise ToolException(
                f"{PREFIX}Not found: one of the SSH keys, the region or the cloud-init id. List them with "
                "noderings_list_ssh_keys or noderings_get_plan; do not guess ids. No VM was ordered."
            ) from None
        vm = r.virtual_machine
        if vm is None:  # pragma: no cover - the API always returns the machine
            return self.out({"created": True, "cost": cost})
        if a.wait and vm.id:
            try:
                vm = await api.wait_started(vm.id)
            except WaitTimeoutError as exc:
                exc.last = exc.last or vm
                raise
        return self.out(
            {
                "virtual_machine": f.virtual_machine(vm, detail=True),
                "cost": cost,
                "next": "Connect with the user's own private key, usually ssh root@<ipv4>. If ipv4 is empty, "
                "check again with noderings_get_virtual_machine.",
            }
        )


# --- change -------------------------------------------------------------------


class PowerInput(BaseModel):
    vm_id: str = VMId
    action: Literal["start", "stop", "restart"] = Field(description="start, stop or restart.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsPowerVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_power_virtual_machine"
    description: str = (
        "Start, stop or restart a virtual machine. Stopping interrupts whatever runs on it. Set confirm=true only "
        "after the user agreed."
    )
    args_schema: type[BaseModel] = PowerInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: PowerInput) -> str:
        self.require_confirm(a)
        await self.scoped_vm(api, a.vm_id)
        if (d := self.dry("POST", f"/v1/virtual-machines/{a.vm_id}:{a.action}")) is not None:
            return d
        if a.action == "start":
            vm = await api.call(lambda c: c.virtual_machine.start_virtual_machine(a.vm_id))
        elif a.action == "stop":
            vm = await api.call(lambda c: c.virtual_machine.stop_virtual_machine(a.vm_id))
        else:
            vm = await api.call(lambda c: c.virtual_machine.restart_virtual_machine(a.vm_id))
        return self.out({"action": a.action, "virtual_machine": f.virtual_machine(vm)})


class TagInput(BaseModel):
    vm_id: str = VMId
    add: list[str] = Field(default_factory=list, max_length=20, description="Tags to add.")
    remove: list[str] = Field(default_factory=list, max_length=20, description="Tags to remove.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("add", "remove")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return check_tags(v)

    @model_validator(mode="after")
    def _some(self) -> TagInput:
        if not self.add and not self.remove:
            raise ValueError("give at least one tag in add or remove")
        return self


class NodeRingsTagVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_tag_virtual_machine"
    description: str = (
        "Add or remove tags on a virtual machine. Tags are labels only and do not change the server. Set "
        "confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = TagInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: TagInput) -> str:
        self.require_confirm(a)
        scope = self.policy.vm_tag_scope
        if scope is not None and scope in a.remove:
            raise RefusedError(f"the tag '{scope}' marks VMs this toolkit may manage and cannot be removed here.")
        await self.scoped_vm(api, a.vm_id)
        body = {"add_tags": a.add, "remove_tags": a.remove}
        if (d := self.dry("PATCH", f"/v1/virtual-machines/{a.vm_id}", body)) is not None:
            return d
        vm = await api.call(
            lambda c: c.virtual_machine.update_virtual_machine(
                a.vm_id, add_tags=a.add or None, remove_tags=a.remove or None
            )
        )
        return self.out({"virtual_machine": f.virtual_machine(vm)})


class ReinstallInput(BaseModel):
    vm_id: str = VMId
    distro: str = Field(pattern=DISTRO_PATTERN, description="'distro' value from noderings_list_distros.")
    ssh_key_ids: list[str] = SSHKeyIds
    confirm: bool = Field(description=CONFIRM_DESCRIPTION + " Every file on the disk is erased.")
    confirm_hostname: str = Field(
        min_length=1, max_length=253, description="The VM's current hostname, as confirmed by the user."
    )

    @field_validator("ssh_key_ids")
    @classmethod
    def _keys(cls, v: list[str]) -> list[str]:
        return _check_key_ids(v)


class NodeRingsReinstallVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_reinstall_virtual_machine"
    description: str = (
        "DESTRUCTIVE: reinstall a virtual machine with a new operating system. Every file on its disk is erased. "
        "Requires confirm=true and confirm_hostname equal to the VM's current hostname, both only after the user "
        "explicitly asked for this."
    )
    args_schema: type[BaseModel] = ReinstallInput
    kind: ClassVar[ToolKind] = "destructive"
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: ReinstallInput) -> str:
        self.require_confirm(a)
        vm = await self.scoped_vm(api, a.vm_id, always_read=True)
        assert vm is not None
        self.check_hostname(vm, a.confirm_hostname)
        body = {"distro": a.distro, "ssh_key_ids": a.ssh_key_ids}
        if (d := self.dry("POST", f"/v1/virtual-machines/{a.vm_id}:reinstall", body)) is not None:
            return d
        vm = await api.call(
            lambda c: c.virtual_machine.reinstall_virtual_machine(a.vm_id, distro=a.distro, ssh_key_ids=a.ssh_key_ids)
        )
        return self.out({"reinstalling": True, "virtual_machine": f.virtual_machine(vm)})


class DeleteVMInput(BaseModel):
    vm_id: str = VMId
    confirm: bool = Field(description=CONFIRM_DESCRIPTION + " This is permanent.")
    confirm_hostname: str = Field(
        min_length=1, max_length=253, description="The VM's current hostname, as confirmed by the user."
    )


class NodeRingsDeleteVirtualMachineTool(NodeRingsBaseTool):
    name: str = "noderings_delete_virtual_machine"
    description: str = (
        "DESTRUCTIVE AND PERMANENT: delete a virtual machine with its snapshots and backups and release its IP "
        "addresses. If it is the last VM on its subscription, the subscription is cancelled and a final usage "
        "charge is recorded. Requires confirm=true and confirm_hostname equal to the VM's hostname, both only "
        "after the user explicitly asked to delete this VM."
    )
    args_schema: type[BaseModel] = DeleteVMInput
    kind: ClassVar[ToolKind] = "destructive"
    resource: ClassVar[tuple[str, str] | None] = ("virtual machine", "vm_id")

    async def _invoke(self, api: Api, a: DeleteVMInput) -> str:
        self.require_confirm(a)
        vm = await self.scoped_vm(api, a.vm_id, always_read=True)
        assert vm is not None
        self.check_hostname(vm, a.confirm_hostname)
        if (d := self.dry("DELETE", f"/v1/virtual-machines/{a.vm_id}", hostname=vm.hostname)) is not None:
            return d
        await api.call(lambda c: c.virtual_machine.delete_virtual_machine(a.vm_id))
        return self.out({"deleted": True, "vm_id": a.vm_id, "hostname": vm.hostname})
