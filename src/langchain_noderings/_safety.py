"""The safety settings every tool checks before it changes anything."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ToolKind = Literal["read", "write", "destructive"]

_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/=+@-]{0,62}$")


class SafetyPolicy(BaseModel):
    """What the tools of one toolkit may do.

    Tool *selection* (``mode``, ``allow_destructive``, ``include``, ``exclude``)
    is applied by :class:`~langchain_noderings.NodeRingsToolkit`. The fields here
    are enforced inside each write tool on every call.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    vm_tag_scope: str | None = Field(
        default=None,
        description="Write tools only touch virtual machines that carry this tag; new ones always get it.",
    )
    dry_run: bool = Field(default=False, description="Write tools describe the call instead of making it.")
    max_list_items: int = Field(default=50, ge=1, le=1000, description="Most items a list tool returns.")

    @field_validator("vm_tag_scope")
    @classmethod
    def _check_tag(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not _TAG.match(v):
            raise ValueError("vm_tag_scope must be a single tag such as 'agent-managed'")
        return v


class RefusedError(Exception):
    """A safety check stopped the call before any write request was sent."""


def looks_like_private_key(text: str) -> bool:
    """True when ``text`` looks like a private key in any common format."""
    upper = text.upper()
    return ("-----BEGIN" in upper and "PRIVATE KEY" in upper) or "PUTTY-USER-KEY-FILE" in upper
