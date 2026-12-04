"""Compact, stable JSON summaries of SDK models for tool output.

Rules: stable keys, no ``None``/empty-string noise, enum values shortened to
lower-case words (``OPERATION_STATUS_STARTED`` -> ``started``), unknown enum
values kept as they are, and lists capped by the caller. Tokens, organization
ids sent as headers, public key bodies and console URLs are never included.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any

from noderings import models as m

_ENUM_PREFIXES = (
    "OPERATION_STATUS_",
    "BILLING_TYPE_",
    "BILLING_PERIOD_",
    "PRICING_MODEL_",
    "SNAPSHOT_OPERATION_STATUS_",
    "SNAPSHOT_STATUS_",
    "RESTORE_STATUS_",
    "REINSTALL_STATUS_",
    "DNS_ZONE_STATE_",
    "DNSSEC_MODE_",
    "ORGANIZATION_TYPE_",
    "STATUS_",
)


def enum_word(value: Any) -> str | None:
    """``OPERATION_STATUS_STARTED`` -> ``started``; ``*_UNSPECIFIED`` -> ``None``."""
    if value is None:
        return None
    raw = _raw(value)
    if not raw or raw.endswith("UNSPECIFIED"):
        return None
    if not isinstance(value, Enum) or value.name not in type(value).__members__:
        return raw  # a value this SDK version does not know: keep it as it is
    for prefix in _ENUM_PREFIXES:
        if raw.startswith(prefix):
            return raw[len(prefix) :].lower()
    return raw


def _raw(value: Any) -> str:
    if value is None:
        return ""
    return str(value.value) if isinstance(value, Enum) else str(value)


def amount(value: str | None) -> str | None:
    """``"9.000000"`` -> ``"9"``, ``"0.015000"`` -> ``"0.015"``."""
    if not value:
        return None
    try:
        d = Decimal(value)
    except InvalidOperation:
        return value
    return format(d.normalize(), "f")


def ts(value: datetime | None) -> str | None:
    if value is None or value.year <= 1:
        return None
    return value.isoformat().replace("+00:00", "Z")


def clean(value: Any) -> Any:
    """Drop ``None`` and empty strings from dicts, recursively."""
    if isinstance(value, Mapping):
        out = {}
        for k, v in value.items():
            v = clean(v)
            if v is None or v == "":
                continue
            out[k] = v
        return out
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def dumps(value: Any) -> str:
    return json.dumps(clean(value), ensure_ascii=False, separators=(",", ":"))


def capped(items: Iterable[dict[str, Any]], key: str, limit: int, total: int | None = None) -> dict[str, Any]:
    """``{key: [...], "total": N, "truncated": bool}`` with at most ``limit`` items."""
    rows = list(items)
    n = len(rows) if total is None else max(total, len(rows))
    kept = rows[:limit]
    return {key: kept, "total": n, "truncated": n > len(kept)}


# --- marketplace -----------------------------------------------------------


def price_summary(p: m.MarketplaceSearchPlanPriceSummary | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {
        "amount": amount(p.unit_amount),
        "currency": p.currency,
        "unit": p.unit_name,
    }


def plan_price(p: m.PlanPrice) -> dict[str, Any]:
    return {
        "amount": amount(p.unit_amount),
        "currency": p.currency,
        "unit": p.unit_name,
        "metric": p.metric_name,
        "pricing_model": enum_word(p.pricing_model),
        "minimum_charge": _nonzero(p.minimum_charge),
        "maximum_charge": _nonzero(p.maximum_charge),
    }


def _nonzero(v: str | None) -> str | None:
    a = amount(v)
    return None if a in (None, "0") else a


def _main_price(prices: list[m.PlanPrice]) -> dict[str, Any] | None:
    """The plan's own price: the first non-zero plan price, else the first one."""
    plan = [p for p in prices if _raw(p.product_type) != "PRODUCT_TYPE_ADDON"] or prices
    for p in plan:
        if _nonzero(p.unit_amount):
            return plan_price(p)
    return plan_price(plan[0]) if plan else None


def search_result(r: m.MarketplaceSearchResult) -> dict[str, Any]:
    return {
        "plan_id": r.plan_id,
        "region_id": r.region_id,
        "plan_code": r.plan_code,
        "provider": r.organization_name,
        "city": r.region_city,
        "country": r.region_country,
        "vcpus": r.vcpus,
        "ram_gb": r.ram_gb,
        "disk_gb": r.disk_gb,
        "billing_type": enum_word(r.billing_type),
        "price": price_summary(r.plan_price),
        "rating": r.rating or None,
        "reviews": r.total_reviews or None,
    }


def plan(p: m.GetMarketplacePlanResponse) -> dict[str, Any]:
    return {
        "plan_id": p.plan_id,
        "plan_code": p.plan_code,
        "provider": p.organization_name,
        "vcpus": p.vcpus,
        "ram_gb": p.ram_gb,
        "disk_gb": p.disk_gb,
        "billing_type": enum_word(p.billing_type),
        "price": _main_price(p.plan_prices),
        "prices": [plan_price(x) for x in p.plan_prices],
        "rating": p.rating or None,
        "reviews": p.total_reviews or None,
        "regions": [{"region_id": r.region_id, "city": r.city, "country": r.country} for r in p.plan_regions],
    }


def plan_cost(p: m.GetMarketplacePlanResponse) -> dict[str, Any]:
    """The part of a plan an agent should quote before ordering."""
    return {
        "plan_code": p.plan_code,
        "provider": p.organization_name,
        "billing_type": enum_word(p.billing_type),
        "price": _main_price(p.plan_prices),
    }


def provider(p: m.ProviderInfo) -> dict[str, Any]:
    return {
        "provider": p.organization_name,
        "plan_id": p.plan_id,
        "price": _main_price(p.plan_prices),
        "rating": p.rating or None,
        "reviews": p.total_reviews or None,
        "ipv6_available": p.ipv6_available_in_filtered_region,
        "has_capacity": p.has_capacity_in_filtered_region,
        "ddos_protection": p.ddos_provider or None,
        "regions": [{"region_id": r.region_id, "city": r.city, "country": r.country} for r in p.plan_regions],
    }


# --- catalog, keys, account -----------------------------------------------


def distro(d: m.DistroCatalogEntry) -> dict[str, Any]:
    return {
        "distro": _raw(d.distro),
        "label": d.label,
        "family": d.family,
        "version": d.version,
        "default": d.is_default or None,
    }


def ssh_key(k: m.SSHKey) -> dict[str, Any]:
    # The public key body is deliberately left out.
    return {
        "id": k.id,
        "name": k.name,
        "type": k.key_type,
        "fingerprint": k.fingerprint,
        "created": ts(k.timestamps.create_time) if k.timestamps else None,
    }


def organization(o: m.Organization) -> dict[str, Any]:
    return {"id": o.id, "name": o.name, "type": enum_word(o.type), "verified": o.is_verified}


# --- virtual machines ------------------------------------------------------


def virtual_machine(vm: m.VirtualMachine, *, detail: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": vm.id,
        "hostname": vm.hostname,
        "status": enum_word(vm.operation_status),
        "provider": vm.provider_name,
        "city": vm.region_city,
        "country": vm.region_country,
        "plan_code": vm.plan_code,
        "vcpus": vm.cpu or None,
        "memory_mb": vm.memory or None,
        "ipv4": vm.ipv4,
        "ipv6": vm.ipv6,
        "tags": list(vm.tags),
        "created": ts(vm.create_time),
    }
    if detail:
        raw_distro = _raw(vm.distro)
        out.update(
            {
                "plan_id": vm.plan_id,
                "region_id": vm.region_id,
                "storage_mb": vm.storage or None,
                "distro": None if raw_distro in ("", "DISTRO_UNSPECIFIED") else raw_distro,
                "billing_type": enum_word(vm.plan_billing_type),
                "additional_ipv4": [a.ip_address for a in vm.additional_ipv4] or None,
                "instant_app": vm.instant_app_name or None,
                "reinstall_status": enum_word(vm.reinstall_status),
                "backups_enabled": vm.has_active_backup_subscription,
                "compliance_hold": vm.compliance_held or None,
                "updated": ts(vm.update_time),
            }
        )
    return out


def snapshot(s: m.Snapshot) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "description": s.description,
        "status": enum_word(s.operation_status),
        "state": enum_word(s.snapshot_status),
        "created": ts(s.created_at) or (ts(s.timestamps.create_time) if s.timestamps else None),
    }


# --- DNS -------------------------------------------------------------------


def dns_zone(z: m.DNSZone) -> dict[str, Any]:
    return {
        "id": z.id,
        "name": z.name,
        "state": enum_word(z.state),
        "nameservers": list(z.assigned_nameservers),
        "delegation_ok": z.delegation_ok,
        "geo_enabled": z.geo_enabled or None,
    }


def dns_record(r: m.DNSRecord) -> dict[str, Any]:
    return {"name": r.name, "type": r.type, "ttl": r.ttl, "values": list(r.rdata), "system": r.system or None}


# --- domains (raw JSON from /v1/registrar/..., camelCase keys) -----------------------

PORTAL_URL = "https://noderings.com"


def word(value: Any, prefix: str) -> str | None:
    """``DOMAIN_AVAILABILITY_AVAILABLE`` with prefix ``DOMAIN_AVAILABILITY_`` -> ``available``."""
    raw = str(value or "")
    if not raw or raw.endswith("UNSPECIFIED"):
        return None
    return raw[len(prefix) :].lower() if raw.startswith(prefix) else raw


def site_url(path: str | None) -> str | None:
    """A site-relative link such as ``/legal/domain-terms`` as an absolute URL."""
    if not path:
        return None
    return PORTAL_URL + path if path.startswith("/") else path


def domain_result(r: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "name": r.get("name"),
        "availability": word(r.get("availability"), "DOMAIN_AVAILABILITY_"),
        "currency": r.get("currency"),
        "first_year_price": amount(r.get("firstYearPrice")),
        "renewal_price": amount(r.get("renewalPrice")),
        "promotion": r.get("isPromotion") or None,
        "price_gap_warning": r.get("priceGapWarning") or None,
        "eligibility_note": r.get("eligibilityNote"),
        "owned_by_caller": r.get("ownedByCaller") or None,
        "reason": r.get("reason"),
    }


def tld_price(t: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "tld": t.get("tld"),
        "currency": t.get("currency"),
        "register_price": amount(t.get("registerPrice")),
        "renew_price": amount(t.get("renewPrice")),
        "transfer_price": amount(t.get("transferPrice")),
        "restore_price": amount(t.get("restorePrice")),
        "privacy_price": amount(t.get("privacyPrice")) if t.get("privacyAllowed") else None,
        "promotion": t.get("isPromotion") or None,
        "featured": t.get("featured") or None,
        "min_years": t.get("minYears") or None,
        "max_years": t.get("maxYears") or None,
        "eligibility_note": t.get("eligibilityNote"),
        "requires_extension_data": t.get("requiresExtensionData") or None,
    }


def registered_domain(d: Mapping[str, Any]) -> dict[str, Any]:
    dnssec = d.get("dnssec") or {}
    renewal = d.get("renewal") or {}
    verification = d.get("verification") or {}
    transfer_out = d.get("transferOut") or {}
    return {
        "name": d.get("name"),
        "state": word(d.get("state"), "REGISTERED_DOMAIN_STATE_"),
        "holds": [word(h, "DOMAIN_HOLD_") for h in d.get("holds") or []] or None,
        "expires_at": d.get("expiresAt"),
        "renew_by": d.get("renewBy"),
        "auto_renew": bool(d.get("autoRenew")),
        "transfer_lock": bool(d.get("transferLock")),
        "whois_privacy": bool(d.get("whoisPrivacy")),
        "nameservers_mode": word(d.get("nsMode"), "DOMAIN_NS_MODE_"),
        "nameservers": list(d.get("nameservers") or []),
        "dns_zone_id": d.get("dnsZoneId"),
        "dnssec": clean(
            {
                "mode": word(dnssec.get("mode"), "DOMAIN_DNSSEC_MODE_"),
                "status": word(dnssec.get("status"), "DOMAIN_DNSSEC_STATUS_"),
                "ds_at_parent": dnssec.get("dsAtParent") or None,
            }
        )
        or None,
        "renewal": clean(
            {
                "currency": renewal.get("currency"),
                "renewal_price": amount(renewal.get("renewalPrice")),
                "next_attempt_at": renewal.get("nextAttemptAt"),
                "max_extend_years": renewal.get("maxExtendYears") or None,
            }
        )
        or None,
        "registrant": d.get("registrantDisplayName"),
        "registrant_contact_id": d.get("registrantContactId"),
        "verification": word(verification.get("status"), "DOMAIN_VERIFICATION_STATUS_"),
        "transfer_out": word(transfer_out.get("state"), "DOMAIN_TRANSFER_OUT_STATE_"),
        "operation_pending": d.get("operationPending") or None,
    }


def domain_event(e: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "time": e.get("createTime"),
        "kind": word(e.get("kind"), "DOMAIN_EVENT_KIND_"),
        "summary": e.get("summary"),
        "actor": e.get("actorName"),
    }


def domain_contact(c: Mapping[str, Any]) -> dict[str, Any]:
    name = " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x)
    return {
        "id": c.get("id"),
        "label": c.get("label"),
        "name": name,
        "organization": c.get("organization"),
        "country": c.get("country"),
        "email": c.get("email"),
        "is_default": bool(c.get("isDefault")),
        "email_verified": bool(c.get("emailVerified")),
    }


def domain_order(o: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": o.get("id"),
        "state": word(o.get("state"), "DOMAIN_ORDER_STATE_"),
        "currency": o.get("currency"),
        "subtotal": amount(o.get("subtotal")),
        "tax": amount(o.get("taxAmount")),
        "total": amount(o.get("total")),
        "terms_version": o.get("termsVersion"),
        "failure": o.get("failureMessage"),
        "items": [
            {
                "domain_name": i.get("domainName"),
                "kind": word(i.get("kind"), "DOMAIN_ORDER_ITEM_KIND_"),
                "years": i.get("years"),
                "price": amount(i.get("sellPrice")),
                "privacy_price": amount(i.get("privacyPrice")),
                "renewal_price": amount(i.get("renewalPrice")),
                "line_total": amount(i.get("lineTotal")),
                "auto_renew": i.get("autoRenew") or None,
                "whois_privacy": i.get("whoisPrivacy") or None,
                "state": word(i.get("state"), "DOMAIN_ORDER_ITEM_STATE_"),
                "stage": word(i.get("stage"), "DOMAIN_ORDER_ITEM_STAGE_"),
                "unavailable": i.get("unavailableReason"),
                "failure": i.get("failureMessage"),
            }
            for i in o.get("items") or []
        ],
    }


def domain_quote(q: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "currency": q.get("currency"),
        "lines": [
            {
                "domain_name": ln.get("domainName"),
                "kind": word(ln.get("kind"), "DOMAIN_ORDER_ITEM_KIND_"),
                "years": ln.get("years"),
                "description": ln.get("description"),
                "subtotal": amount(ln.get("subtotal")),
                "tax": amount(ln.get("taxAmount")),
                "total": amount(ln.get("total")),
                "renewal_price": amount(ln.get("renewalPrice")),
                "available": ln.get("available"),
                "unavailable_reason": ln.get("unavailableReason"),
                "price_changed": ln.get("priceChanged") or None,
            }
            for ln in q.get("lines") or []
        ],
        "subtotal": amount(q.get("subtotal")),
        "tax": amount(q.get("taxAmount")),
        "total": amount(q.get("total")) or "0",
        "quote_expires_at": q.get("quoteExpiresAt"),
        "terms_version": q.get("termsVersion"),
        "terms_url": site_url(q.get("termsUrl")),
        "mit_consent_required": bool(q.get("mitConsentRequired")),
        "mit_consent_text": q.get("mitConsentText"),
    }
