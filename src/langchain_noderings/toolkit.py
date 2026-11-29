"""NodeRingsToolkit: picks the tools an agent gets and the safety rules they follow."""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.tools import BaseTool, BaseToolkit
from noderings import AsyncNodeRings, NodeRings
from pydantic import ConfigDict, Field, PrivateAttr, SecretStr, model_validator

from ._client import ClientProvider
from ._safety import SafetyPolicy
from .tools import ALL_TOOLS, NodeRingsBaseTool, tool_name

TOOL_NAMES: tuple[str, ...] = tuple(tool_name(t) for t in ALL_TOOLS)


class NodeRingsToolkit(BaseToolkit):
    """LangChain tools for NodeRings.

    Read-only by default. Write tools need ``mode="read_write"``; destructive
    tools (delete, reinstall) also need ``allow_destructive=True``. Every write
    tool needs ``confirm=true`` in the call itself, and delete/reinstall also
    need the VM's hostname.

    Example::

        toolkit = NodeRingsToolkit()  # reads NODERINGS_TOKEN when a tool first runs
        tools = toolkit.get_tools()
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    token: SecretStr | None = Field(default=None, repr=False, exclude=True, description="Defaults to NODERINGS_TOKEN.")
    organization_id: str | None = Field(default=None, description="Defaults to NODERINGS_ORGANIZATION_ID.")
    base_url: str | None = Field(
        default=None, description="Defaults to NODERINGS_BASE_URL or https://api.noderings.com."
    )
    mode: Literal["read_only", "read_write"] = "read_only"
    include: list[str] | None = Field(default=None, description="Only these tool names.")
    exclude: list[str] | None = Field(default=None, description="Never these tool names.")
    allow_destructive: bool = Field(
        default=False, description="Also return delete and reinstall tools (needs read_write)."
    )
    vm_tag_scope: str | None = Field(default=None, description="Write tools only touch VMs with this tag.")
    dry_run: bool = Field(default=False, description="Write tools describe the call instead of making it.")
    max_list_items: int = Field(default=50, ge=1, le=1000)
    client: NodeRings | None = Field(default=None, repr=False, exclude=True)
    async_client: AsyncNodeRings | None = Field(default=None, repr=False, exclude=True)

    _policy: SafetyPolicy = PrivateAttr()
    _provider: ClientProvider = PrivateAttr()

    @model_validator(mode="after")
    def _check(self) -> NodeRingsToolkit:
        for label, names in (("include", self.include), ("exclude", self.exclude)):
            unknown = sorted(set(names or ()) - set(TOOL_NAMES))
            if unknown:
                raise ValueError(f"{label}: unknown tool name(s) {', '.join(unknown)}")
        self._policy = SafetyPolicy(
            vm_tag_scope=self.vm_tag_scope, dry_run=self.dry_run, max_list_items=self.max_list_items
        )
        if self.include:
            hidden = sorted(set(self.include) - {tool_name(t) for t in self._allowed_classes(filter_names=False)})
            if hidden:
                raise ValueError(
                    f"include names tool(s) this mode does not allow: {', '.join(hidden)} "
                    "(write tools need mode='read_write'; delete/reinstall also need allow_destructive=True)"
                )
        self._provider = ClientProvider(
            token=self.token.get_secret_value() if self.token else None,
            organization_id=self.organization_id,
            base_url=self.base_url,
            client=self.client,
            async_client=self.async_client,
        )
        return self

    @property
    def policy(self) -> SafetyPolicy:
        return self._policy

    def _allowed_classes(self, *, filter_names: bool = True) -> list[type[NodeRingsBaseTool]]:
        out = []
        for cls in ALL_TOOLS:
            if cls.kind != "read" and self.mode != "read_write":
                continue
            if cls.kind == "destructive" and not self.allow_destructive:
                continue
            name = tool_name(cls)
            if filter_names and self.include is not None and name not in self.include:
                continue
            if filter_names and self.exclude is not None and name in self.exclude:
                continue
            out.append(cls)
        return out

    def get_tools(self) -> list[BaseTool]:
        """The tools allowed by ``mode``, ``allow_destructive``, ``include`` and ``exclude``."""
        kw: dict[str, Any] = {"policy": self._policy, "provider": self._provider}
        return [cls(**kw) for cls in self._allowed_classes()]

    def write_tool_names(self) -> set[str]:
        """Names of the returned tools that change something (write and destructive).

        Use them for ``HumanInTheLoopMiddleware(interrupt_on=...)``.
        """
        return {tool_name(c) for c in self._allowed_classes() if c.kind != "read"}

    def destructive_tool_names(self) -> set[str]:
        """Names of the returned tools that delete or erase something."""
        return {tool_name(c) for c in self._allowed_classes() if c.kind == "destructive"}
