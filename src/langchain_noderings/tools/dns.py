"""Hosted DNS: zones and records."""

from __future__ import annotations

import ipaddress
import re
from typing import Any, ClassVar, Literal

from noderings import models as m
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import _format as f
from .._safety import RefusedError, ToolKind
from .base import CONFIRM_DESCRIPTION, UUID_PATTERN, Api, NodeRingsBaseTool
from .marketplace import NoInput

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
# Record names and targets may use underscores (_dmarc, selector._domainkey, _acme-challenge).
_RECORD_LABEL = re.compile(r"^(?!-)[a-z0-9_-]{1,63}(?<!-)$")
TXT_MAX_BYTES = 4000
RecordType = Literal["A", "AAAA", "CNAME", "MX", "TXT"]


def _hostname_ok(name: str, *, wildcard: bool = True) -> bool:
    name = name.strip().lower().rstrip(".")
    if name == "@":
        return True
    if not name or len(name) > 253:
        return False
    for label in name.split("."):
        if wildcard and label == "*":
            continue
        if not _RECORD_LABEL.match(label):
            return False
    return True


def canonical_zone(name: str) -> str:
    s = name.strip().lower().rstrip(".")
    try:
        s = s.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("use an apex domain such as example.com") from exc
    labels = s.split(".")
    if labels[-1].isdigit() or len(labels) < 2 or len(s) > 253 or not all(_LABEL.match(x) for x in labels):
        raise ValueError("use an apex domain such as example.com")
    return s


def check_value(rtype: str, value: str) -> str:
    v = value.strip()
    if not v:
        raise ValueError("values must not be empty")
    ok = False
    if rtype == "A":
        try:
            ok = isinstance(ipaddress.ip_address(v), ipaddress.IPv4Address)
        except ValueError:
            ok = False
    elif rtype == "AAAA":
        try:
            ok = isinstance(ipaddress.ip_address(v), ipaddress.IPv6Address)
        except ValueError:
            ok = False
    elif rtype == "CNAME":
        ok = v != "@" and _hostname_ok(v, wildcard=False)
    elif rtype == "MX":
        pri, _, host = v.partition(" ")
        ok = pri.isdigit() and int(pri) <= 65535 and v != "@" and _hostname_ok(host.strip(), wildcard=False)
    elif rtype == "TXT":
        ok = len(v.encode()) <= TXT_MAX_BYTES and all(ord(ch) >= 32 or ch == "\t" for ch in v)
    if not ok:
        raise ValueError(
            "a value does not fit the record type: use IPv4 for A, IPv6 for AAAA, a hostname for CNAME, "
            "'priority hostname' for MX, or printable text up to 4000 bytes for TXT"
        )
    return v


# --- zones -------------------------------------------------------------------


class NodeRingsListDNSZonesTool(NodeRingsBaseTool):
    name: str = "noderings_list_dns_zones"
    description: str = (
        "List the DNS zones hosted on NodeRings with their ids, assigned nameservers and whether delegation at the "
        "registrar is working."
    )
    args_schema: type[BaseModel] = NoInput

    async def _invoke(self, api: Api, a: NoInput) -> str:
        limit = self.policy.max_list_items
        rows, total = await api.collect(lambda c: c.dns_zone.list_dns_zones_all(), limit)
        return self.out(f.capped((f.dns_zone(z) for z in rows), "dns_zones", limit, total))


class CreateDNSZoneInput(BaseModel):
    name: str = Field(min_length=3, max_length=253, description="Apex domain, e.g. example.com.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return canonical_zone(v)


class NodeRingsCreateDNSZoneTool(NodeRingsBaseTool):
    name: str = "noderings_create_dns_zone"
    description: str = (
        "Create an empty DNS zone on NodeRings for an apex domain such as example.com. The user must still point "
        "the domain's nameservers at the assigned NodeRings nameservers at their registrar. Set confirm=true only "
        "after the user agreed."
    )
    args_schema: type[BaseModel] = CreateDNSZoneInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: CreateDNSZoneInput) -> str:
        self.require_confirm(a)
        if (d := self.dry("POST", "/v1/dns/zones", {"name": a.name})) is not None:
            return d
        r = await api.call(lambda c: c.dns_zone.create_dns_zone(name=a.name))
        return self.out(
            {
                "dns_zone": f.dns_zone(r.zone) if r.zone else None,
                "next": "Set these nameservers for the domain at its registrar.",
            }
        )


# --- records -------------------------------------------------------------------

ZoneId = Field(pattern=UUID_PATTERN, description="Zone id from noderings_list_dns_zones.")
RecordName = Field(
    min_length=1,
    max_length=253,
    description="Record name: '@' for the apex, a relative label such as 'www', or a hostname.",
)


def _check_name(v: str) -> str:
    v = v.strip()
    if not _hostname_ok(v):
        raise ValueError("use '@', a relative label such as 'www', or a hostname")
    return v


class ListDNSRecordsInput(BaseModel):
    zone_id: str = ZoneId
    name: str | None = Field(default=None, max_length=253, description="Only records with this name.")
    type: str | None = Field(default=None, max_length=10, description="Only records of this type, e.g. A or TXT.")


class NodeRingsListDNSRecordsTool(NodeRingsBaseTool):
    name: str = "noderings_list_dns_records"
    description: str = "List DNS records in a zone, optionally filtered by name and type."
    args_schema: type[BaseModel] = ListDNSRecordsInput
    resource: ClassVar[tuple[str, str] | None] = ("DNS zone", "zone_id")

    async def _invoke(self, api: Api, a: ListDNSRecordsInput) -> str:
        limit = self.policy.max_list_items
        name = await _relative(api, a.zone_id, a.name) if a.name else None
        rtype = a.type.strip().upper() if a.type else None
        rows, total = await api.collect(
            lambda c: c.dns_record.list_dns_records_all(a.zone_id, name=name, type=rtype), limit
        )
        return self.out(f.capped((f.dns_record(r) for r in rows), "records", limit, total))


async def _relative(api: Api, zone_id: str, name: str) -> str:
    """``name`` relative to the zone: 'www.example.com' becomes 'www' and 'example.com' becomes '@'.

    The API stores names this way, so the overwrite and delete checks must compare the same form.
    """
    n = name.strip().rstrip(".")
    if n == "@" or "." not in n:
        return n
    r = await api.call(lambda c: c.dns_zone.get_dns_zone(zone_id))
    zone = (r.zone.name if r.zone else "").lower().rstrip(".")
    if zone and n.lower() == zone:
        return "@"
    if zone and n.lower().endswith("." + zone):
        return n[: -len(zone) - 1]
    return n


async def _existing(api: Api, zone_id: str, name: str, rtype: str) -> list[m.DNSRecord]:
    """Records with this name and type (compared case-insensitively, like the hosted MCP server)."""

    def same(r: m.DNSRecord) -> bool:
        return r.name.strip().lower().rstrip(".") == name.lower().rstrip(".") and r.type.upper() == rtype

    rows, _ = await api.collect(lambda c: c.dns_record.list_dns_records_all(zone_id), 10_000, same)
    return rows


class UpsertDNSRecordInput(BaseModel):
    zone_id: str = ZoneId
    name: str = RecordName
    type: RecordType = Field(description="Record type: A, AAAA, CNAME, MX or TXT.")
    ttl: int = Field(default=300, ge=30, le=86400, description="Time to live in seconds (30-86400).")
    values: list[str] = Field(
        min_length=1,
        max_length=20,
        description="Record values, e.g. ['203.0.113.10'] for A or ['10 mail.example.com'] for MX.",
    )
    allow_overwrite: bool = Field(
        default=False, description="Replace an existing record with the same name and type. Only if the user agreed."
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _check_name(v)

    @model_validator(mode="after")
    def _values(self) -> UpsertDNSRecordInput:
        self.values = [check_value(self.type, v) for v in self.values]
        if self.type == "CNAME" and len(self.values) != 1:
            raise ValueError("a CNAME record takes exactly one value")
        return self


class NodeRingsUpsertDNSRecordTool(NodeRingsBaseTool):
    name: str = "noderings_upsert_dns_record"
    description: str = (
        "Create a DNS record (name, type, TTL, values). If a record with the same name and type exists, it is "
        "replaced only when allow_overwrite=true. Set confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = UpsertDNSRecordInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("DNS zone", "zone_id")

    async def _invoke(self, api: Api, a: UpsertDNSRecordInput) -> str:
        self.require_confirm(a)
        a.name = await _relative(api, a.zone_id, a.name)
        existing = await _existing(api, a.zone_id, a.name, a.type)
        if any(r.system for r in existing):
            raise RefusedError("this record is managed by NodeRings and cannot be changed.")
        if existing and not a.allow_overwrite:
            current = [f.dns_record(r) for r in existing]
            raise RefusedError(
                f"a {a.type} record named '{a.name}' already exists ({f.dumps(current)}). Ask the user, then call "
                "again with allow_overwrite=true to replace it."
            )
        record: dict[str, Any] = {"name": a.name, "type": a.type, "ttl": a.ttl, "rdata": a.values}
        replaces = [f.dns_record(r) for r in existing] or None
        if (d := self.dry("PUT", f"/v1/dns/zones/{a.zone_id}/records", record, replaces=replaces)) is not None:
            return d
        r = await api.call(
            lambda c: c.dns_record.upsert_dns_record(
                a.zone_id, record=m.DNSRecord(name=a.name, type=a.type, ttl=a.ttl, rdata=a.values)
            )
        )
        return self.out({"record": f.dns_record(r), "replaced": bool(existing)})


class DeleteDNSRecordInput(BaseModel):
    zone_id: str = ZoneId
    name: str = RecordName
    type: str = Field(min_length=1, max_length=10, description="Record type, e.g. A or TXT.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _check_name(v)

    @field_validator("type")
    @classmethod
    def _type(cls, v: str) -> str:
        v = v.strip().upper()
        if not v.isalnum():
            raise ValueError("type must be a DNS record type such as A or TXT")
        return v


class NodeRingsDeleteDNSRecordTool(NodeRingsBaseTool):
    name: str = "noderings_delete_dns_record"
    description: str = (
        "DESTRUCTIVE: delete all DNS records with this name and type from a zone. Set confirm=true only after the "
        "user explicitly asked."
    )
    args_schema: type[BaseModel] = DeleteDNSRecordInput
    kind: ClassVar[ToolKind] = "destructive"
    resource: ClassVar[tuple[str, str] | None] = ("DNS zone", "zone_id")

    async def _invoke(self, api: Api, a: DeleteDNSRecordInput) -> str:
        self.require_confirm(a)
        a.name = await _relative(api, a.zone_id, a.name)
        existing = await _existing(api, a.zone_id, a.name, a.type)
        if not existing:
            raise RefusedError(f"no {a.type} record named '{a.name}' exists in this zone.")
        if any(r.system for r in existing):
            raise RefusedError("this record is managed by NodeRings and cannot be deleted.")
        deleting = [f.dns_record(r) for r in existing]
        path = f"/v1/dns/zones/{a.zone_id}/records"
        if (d := self.dry("DELETE", path, {"name": a.name, "type": a.type}, deleting=deleting)) is not None:
            return d
        await api.call(lambda c: c.dns_record.delete_dns_record(a.zone_id, name=a.name, type=a.type))
        return self.out({"deleted": deleting})
