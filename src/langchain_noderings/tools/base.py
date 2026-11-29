"""The base class of every NodeRings tool: client plumbing, errors and safety helpers.

Each tool implements its logic once, as ``async def _invoke(api, args)``. The
async path runs it against :class:`AsyncNodeRings`. The sync path runs the same
coroutine against :class:`NodeRings` through an adapter whose methods never
suspend, so it completes in a single step without an event loop or a thread.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Coroutine
from typing import Any, ClassVar, cast

from langchain_core.callbacks import AsyncCallbackManagerForToolRun, CallbackManagerForToolRun
from langchain_core.tools import BaseTool, ToolException
from noderings import AsyncNodeRings, NodeRings, NodeRingsError, WaitTimeoutError
from noderings import models as m
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator

from .._client import ClientProvider
from .._errors import PREFIX, to_tool_exception, validation_message
from .._format import dumps
from .._safety import RefusedError, SafetyPolicy, ToolKind

UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
TAG_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:/=+@-]{0,62}$"
_TAG_RE = re.compile(TAG_PATTERN)

WAIT_INTERVAL = 10.0
WAIT_TIMEOUT = 900.0

CONFIRM_DESCRIPTION = "Must be true. Set it only after the user explicitly agreed to this exact action."


def check_tags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        t = t.strip()
        if not _TAG_RE.match(t):
            raise ValueError("each tag must be 1-63 characters: letters, digits and _.:/=+@- (no spaces)")
        if t not in out:
            out.append(t)
    return out


class SyncApi:
    """Runs SDK calls on the sync client. Every method returns without suspending."""

    def __init__(self, client: NodeRings) -> None:
        self.client = client

    async def call(self, fn: Callable[[Any], Any]) -> Any:
        return fn(self.client)

    async def collect(
        self, fn: Callable[[Any], Any], limit: int, keep: Callable[[Any], bool] | None = None
    ) -> tuple[list[Any], int]:
        rows: list[Any] = []
        total = 0
        for item in fn(self.client):
            if keep is not None and not keep(item):
                continue
            total += 1
            if len(rows) < limit:
                rows.append(item)
        return rows, total

    async def wait_started(self, vm_id: str) -> m.VirtualMachine:
        return self.client.wait_for_virtual_machine_status(
            vm_id, m.OperationStatus.STARTED, interval=WAIT_INTERVAL, timeout=WAIT_TIMEOUT
        )


class AsyncApi:
    """Runs SDK calls on the asyncio client."""

    def __init__(self, client: AsyncNodeRings) -> None:
        self.client = client

    async def call(self, fn: Callable[[Any], Any]) -> Any:
        return await fn(self.client)

    async def collect(
        self, fn: Callable[[Any], Any], limit: int, keep: Callable[[Any], bool] | None = None
    ) -> tuple[list[Any], int]:
        rows: list[Any] = []
        total = 0
        async for item in fn(self.client):
            if keep is not None and not keep(item):
                continue
            total += 1
            if len(rows) < limit:
                rows.append(item)
        return rows, total

    async def wait_started(self, vm_id: str) -> m.VirtualMachine:
        return await self.client.wait_for_virtual_machine_status(
            vm_id, m.OperationStatus.STARTED, interval=WAIT_INTERVAL, timeout=WAIT_TIMEOUT
        )


Api = SyncApi | AsyncApi


def run_sync(coro: Coroutine[Any, Any, str]) -> str:
    """Drive a coroutine that never suspends (see :class:`SyncApi`) to completion."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return cast(str, stop.value)
    coro.close()
    raise RuntimeError("a sync tool call tried to suspend")  # pragma: no cover


def _validation_handler(exc: Any) -> str:
    if isinstance(exc, ValidationError):
        return validation_message(exc)
    return PREFIX + "invalid arguments."  # pragma: no cover - pydantic v1 errors


class NodeRingsBaseTool(BaseTool):
    """Shared plumbing. Use :class:`~langchain_noderings.NodeRingsToolkit` to build tools,
    or construct one directly with ``client=``/``async_client=`` or ``token=``."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    kind: ClassVar[ToolKind] = "read"
    #: (label, argument name) used in "Not found" messages.
    resource: ClassVar[tuple[str, str] | None] = None

    handle_tool_error: bool | str | Callable[[ToolException], str] | None = True
    handle_validation_error: bool | str | Callable[[Any], str] | None = _validation_handler

    token: SecretStr | None = Field(default=None, exclude=True, repr=False, description="Defaults to NODERINGS_TOKEN.")
    organization_id: str | None = Field(default=None, description="Defaults to NODERINGS_ORGANIZATION_ID.")
    base_url: str | None = Field(
        default=None, description="Defaults to NODERINGS_BASE_URL or https://api.noderings.com."
    )
    client: NodeRings | None = Field(default=None, exclude=True, repr=False)
    async_client: AsyncNodeRings | None = Field(default=None, exclude=True, repr=False)
    policy: SafetyPolicy = Field(default_factory=SafetyPolicy)
    provider: ClientProvider | None = Field(default=None, exclude=True, repr=False)

    @model_validator(mode="after")
    def _build_provider(self) -> NodeRingsBaseTool:
        if self.provider is None:
            self.provider = ClientProvider(
                token=self.token.get_secret_value() if self.token else None,
                organization_id=self.organization_id,
                base_url=self.base_url,
                client=self.client,
                async_client=self.async_client,
            )
        return self

    # --- running -----------------------------------------------------------

    def _parse_args(self, kwargs: dict[str, Any]) -> Any:
        schema = cast(type[BaseModel], self.args_schema)
        return schema.model_validate(kwargs)

    def _run(self, *args: Any, run_manager: CallbackManagerForToolRun | None = None, **kwargs: Any) -> str:
        a = self._parse_args(kwargs)
        try:
            assert self.provider is not None
            return run_sync(self._invoke(SyncApi(self.provider.sync), a))
        except Exception as exc:
            raise self._wrap(exc, a) from None

    async def _arun(self, *args: Any, run_manager: AsyncCallbackManagerForToolRun | None = None, **kwargs: Any) -> str:
        a = self._parse_args(kwargs)
        try:
            assert self.provider is not None
            return await self._invoke(AsyncApi(self.provider.async_), a)
        except Exception as exc:
            raise self._wrap(exc, a) from None

    async def _invoke(self, api: Api, a: Any) -> str:
        raise NotImplementedError

    def _wrap(self, exc: Exception, a: Any) -> Exception:
        if isinstance(exc, ToolException):
            return exc
        if isinstance(exc, RefusedError):
            return ToolException(f"Refused, nothing was changed: {exc}")
        what, ident = "resource", ""
        if self.resource is not None:
            what = self.resource[0]
            ident = str(getattr(a, self.resource[1], "") or "")
        if isinstance(exc, (NodeRingsError, WaitTimeoutError)) or (
            isinstance(exc, ValueError) and "token is required" in str(exc)
        ):
            return to_tool_exception(exc, what=what, ident=ident)
        return exc

    # --- helpers for write tools ------------------------------------------------

    @staticmethod
    def out(value: Any) -> str:
        return dumps(value)

    def require_confirm(self, a: Any) -> None:
        if getattr(a, "confirm", False) is not True:
            raise RefusedError(
                "confirm is not true. Describe the action to the user, ask them, and call again with "
                "confirm=true only if they agree."
            )

    async def scoped_vm(self, api: Api, vm_id: str, *, always_read: bool = False) -> m.VirtualMachine | None:
        """Read the VM when a tag scope is set (or ``always_read``) and enforce the scope."""
        scope = self.policy.vm_tag_scope
        if scope is None and not always_read:
            return None
        vm: m.VirtualMachine = await api.call(lambda c: c.virtual_machine.get_virtual_machine(vm_id))
        if scope is not None and scope not in vm.tags:
            raise RefusedError(
                f"this toolkit may only change virtual machines tagged '{scope}', and {vm_id} is not tagged."
            )
        return vm

    @staticmethod
    def check_hostname(vm: m.VirtualMachine, confirm_hostname: str) -> None:
        if confirm_hostname.strip().lower() != (vm.hostname or "").strip().lower() or not vm.hostname:
            raise RefusedError(
                "confirm_hostname does not match the virtual machine's current hostname. "
                "Get the VM with noderings_get_virtual_machine and ask the user to confirm that hostname."
            )

    def dry(self, method: str, path: str, body: dict[str, Any] | None = None, **extra: Any) -> str | None:
        """The dry-run answer, or ``None`` when the call should really be made."""
        if not self.policy.dry_run:
            return None
        out: dict[str, Any] = {"dry_run": True, "would_call": f"{method} {path}", "body": body or {}}
        out.update(extra)
        return dumps(out)
