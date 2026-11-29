"""SSH public keys saved in the organization."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field, field_validator

from .. import _format as f
from .._safety import ToolKind, looks_like_private_key
from .base import CONFIRM_DESCRIPTION, UUID_PATTERN, Api, NodeRingsBaseTool
from .marketplace import NoInput

PUBLIC_KEY_PREFIXES = ("ssh-ed25519 ", "ssh-rsa ", "ecdsa-sha2-")


class NodeRingsListSSHKeysTool(NodeRingsBaseTool):
    name: str = "noderings_list_ssh_keys"
    description: str = (
        "List the SSH public keys saved in the NodeRings organization (id, name, type, fingerprint). Use the ids "
        "as ssh_key_ids when creating a virtual machine. The public key body is not returned."
    )
    args_schema: type[BaseModel] = NoInput

    async def _invoke(self, api: Api, a: NoInput) -> str:
        limit = self.policy.max_list_items
        rows, total = await api.collect(lambda c: c.ssh_key.list_ssh_keys_all(), limit)
        return self.out(f.capped((f.ssh_key(k) for k in rows), "ssh_keys", limit, total))


class CreateSSHKeyInput(BaseModel):
    name: str = Field(min_length=1, max_length=64, description="A name for the key, e.g. 'laptop'.")
    public_key: str = Field(
        min_length=20,
        max_length=16384,
        description="One line of an SSH PUBLIC key (the .pub file), starting with ssh-ed25519, ssh-rsa or ecdsa-sha2-.",
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("public_key")
    @classmethod
    def _public_only(cls, v: str) -> str:
        if looks_like_private_key(v):
            raise ValueError(
                "this is a PRIVATE key. Never send private keys; use the one-line public key from the .pub file"
            )
        v = v.strip()
        if "\n" in v or "\r" in v:
            raise ValueError("the public key must be a single line")
        if not v.startswith(PUBLIC_KEY_PREFIXES):
            raise ValueError("the public key must start with ssh-ed25519, ssh-rsa or ecdsa-sha2-")
        return v

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class NodeRingsCreateSSHKeyTool(NodeRingsBaseTool):
    name: str = "noderings_create_ssh_key"
    description: str = (
        "Save an SSH PUBLIC key (one line starting with ssh-ed25519, ssh-rsa or ecdsa-sha2-) to the organization "
        "so new virtual machines can use it. Never pass a private key. Set confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = CreateSSHKeyInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: CreateSSHKeyInput) -> str:
        self.require_confirm(a)
        if (d := self.dry("POST", "/v1/ssh-keys", {"name": a.name, "public_key": "<public key>"})) is not None:
            return d
        r = await api.call(lambda c: c.ssh_key.create_ssh_key(name=a.name, public_key=a.public_key))
        return self.out({"ssh_key": f.ssh_key(r.ssh_key) if r.ssh_key else None})


class DeleteSSHKeyInput(BaseModel):
    ssh_key_id: str = Field(pattern=UUID_PATTERN, description="id from noderings_list_ssh_keys.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsDeleteSSHKeyTool(NodeRingsBaseTool):
    name: str = "noderings_delete_ssh_key"
    description: str = (
        "DESTRUCTIVE: remove a saved SSH public key from the organization. Existing VMs keep working; new VMs can "
        "no longer use it. Set confirm=true only after the user explicitly asked."
    )
    args_schema: type[BaseModel] = DeleteSSHKeyInput
    kind: ClassVar[ToolKind] = "destructive"
    resource: ClassVar[tuple[str, str] | None] = ("SSH key", "ssh_key_id")

    async def _invoke(self, api: Api, a: DeleteSSHKeyInput) -> str:
        self.require_confirm(a)
        if (d := self.dry("DELETE", f"/v1/ssh-keys/{a.ssh_key_id}")) is not None:
            return d
        await api.call(lambda c: c.ssh_key.delete_ssh_key(a.ssh_key_id))
        return self.out({"deleted": True, "ssh_key_id": a.ssh_key_id})
