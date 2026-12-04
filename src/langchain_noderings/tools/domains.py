"""Domain registration: search, prices, orders paid by card, and registered domains.

The published ``noderings`` SDK (0.1.x) has no registrar methods yet, so these
tools call the ``/v1/registrar/...`` routes through the SDK's ``request``
escape hatch, with the same authentication, retries and errors. Payment
methods are read with the SDK's own method.

Auth codes are never handled here: they are shown only in the NodeRings portal.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar, Literal

from noderings import APIError
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import _format as f
from .._safety import RefusedError, ToolKind
from .base import CONFIRM_DESCRIPTION, UUID_PATTERN, Api, NodeRingsBaseTool
from .dns import _hostname_ok, canonical_zone

_TLD = re.compile(r"^[a-z0-9-]{2,63}$")

CONFIRM_PAID_DESCRIPTION = (
    "Must be true. THIS CHARGES THE CARD. Set it only after the user explicitly agreed to pay this exact total."
)


def portal_domain_url(name: str) -> str:
    return f"{f.PORTAL_URL}/organization/domains/{name}"


def portal_checkout_url(order_id: str) -> str:
    return f"{f.PORTAL_URL}/domains/checkout/{order_id}"


def _names(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values:
        n = canonical_zone(v)
        if n not in out:
            out.append(n)
    return out


def _nameservers(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    out: list[str] = []
    for v in values:
        n = v.strip().lower().rstrip(".")
        if not n or n == "@" or "." not in n or not _hostname_ok(n, wildcard=False):
            raise ValueError("each nameserver must be a hostname such as ns1.example.net")
        if n not in out:
            out.append(n)
    if not 2 <= len(out) <= 13:
        raise ValueError("give 2 to 13 different nameservers")
    return out


def _post(path: str, body: dict[str, Any]) -> Callable[[Any], Any]:
    return lambda c: c.request("POST", path, body=body)


def _check_tlds(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out: list[str] = []
    for t in v:
        t = t.strip().lower().lstrip(".")
        if not _TLD.match(t):
            raise ValueError("each TLD must be an extension without the dot, e.g. com")
        if t not in out:
            out.append(t)
    return out


def _decimal(v: str) -> Decimal:
    try:
        d = Decimal(v.strip())
    except InvalidOperation as exc:
        raise ValueError("expected_total must be an amount such as 12.99") from exc
    if not d.is_finite() or d < 0:
        raise ValueError("expected_total must be an amount such as 12.99")
    return d


DomainName = Field(min_length=3, max_length=253, description="The registered domain, e.g. example.com.")


class _DomainNameInput(BaseModel):
    name: str = DomainName

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return canonical_zone(v)


class _DomainTool(NodeRingsBaseTool):
    resource: ClassVar[tuple[str, str] | None] = ("domain", "name")


async def _quote(api: Api, order_id: str) -> dict[str, Any]:
    q: dict[str, Any] = await api.call(lambda c: c.request("POST", f"/v1/registrar/orders/{order_id}/price", body={}))
    return q or {}


def _quote_next(order_id: str, quote: dict[str, Any]) -> str:
    if quote.get("taxRequiresAddress") or quote.get("billingCountryConfirmationRequired"):
        return (
            "Nothing is charged yet. Tax needs a billing address or a confirmed billing country, which only the "
            f"portal can collect: ask the user to finish the purchase at {portal_checkout_url(order_id)}."
        )
    return (
        "Nothing is charged yet. Show the user each line, the total with tax and the terms (terms_url)"
        + (
            ", and the mit_consent_text (consent to automatic renewal charges)"
            if quote.get("mitConsentRequired")
            else ""
        )
        + ". Only if they agree, call noderings_checkout_domain_order with this order_id, accept_terms_version, "
        "mit_consent and expected_total."
    )


async def _order_with_quote(api: Api, order: dict[str, Any]) -> dict[str, Any]:
    order_id = str(order.get("id") or "")
    quote = await _quote(api, order_id)
    return {
        "order_id": order_id,
        "order": f.domain_order(order),
        "quote": f.domain_quote(quote),
        "next": _quote_next(order_id, quote),
    }


# --- search and prices ------------------------------------------------------------------


class SearchDomainsInput(BaseModel):
    keywords: list[str] = Field(
        min_length=1,
        max_length=5,
        description=(
            "What to search, 1-5 entries. Each is a full name (evergreencoffee.com), a label (evergreencoffee) or "
            "short keywords you extracted from the user's sentence (evergreen coffee)."
        ),
    )
    tlds: list[str] | None = Field(
        default=None, max_length=20, description="Only these extensions, without the dot, e.g. ['com', 'io']."
    )
    include_suggestions: bool = Field(default=False, description="Also return registrar name suggestions.")

    @field_validator("keywords")
    @classmethod
    def _keywords(cls, v: list[str]) -> list[str]:
        out = []
        for k in v:
            k = k.strip()
            if not 1 <= len(k) <= 253:
                raise ValueError("each keyword must be 1-253 characters")
            if k not in out:
                out.append(k)
        return out

    @field_validator("tlds")
    @classmethod
    def _tlds(cls, v: list[str] | None) -> list[str] | None:
        return _check_tlds(v)


class NodeRingsSearchDomainsTool(NodeRingsBaseTool):
    name: str = "noderings_search_domains"
    description: str = (
        "Search domain names to register on NodeRings: availability, first-year price and renewal price. Pass the "
        "names or keywords the user wants (extract short keywords from their sentence). Renewals usually cost the "
        "renewal_price, which can be higher than the first year; mention price_gap_warning rows."
    )
    args_schema: type[BaseModel] = SearchDomainsInput

    async def _invoke(self, api: Api, a: SearchDomainsInput) -> str:
        rows: dict[str, dict[str, Any]] = {}
        for kw in a.keywords:
            body: dict[str, Any] = {"query": kw, "includeSuggestions": a.include_suggestions}
            if a.tlds:
                body["tlds"] = a.tlds
            r = await api.call(_post("/v1/registrar/search", body))
            for row in (r or {}).get("results") or []:
                name = str(row.get("name") or "")
                if name and name not in rows:
                    rows[name] = f.domain_result(row)
        limit = self.policy.max_list_items
        return self.out(f.capped(rows.values(), "domains", limit))


class CheckDomainsInput(BaseModel):
    names: list[str] = Field(min_length=1, max_length=25, description="Full domain names, e.g. ['example.com'].")

    @field_validator("names")
    @classmethod
    def _n(cls, v: list[str]) -> list[str]:
        return _names(v)


class NodeRingsCheckDomainsTool(NodeRingsBaseTool):
    name: str = "noderings_check_domains"
    description: str = (
        "Check live, exact availability and prices of up to 25 full domain names (no suggestions). Use it right "
        "before ordering."
    )
    args_schema: type[BaseModel] = CheckDomainsInput

    async def _invoke(self, api: Api, a: CheckDomainsInput) -> str:
        r = await api.call(lambda c: c.request("POST", "/v1/registrar/check", body={"names": a.names}))
        rows = [f.domain_result(x) for x in (r or {}).get("results") or []]
        return self.out({"domains": rows})


class ListTldPricesInput(BaseModel):
    featured_only: bool = Field(default=False, description="Only the featured extensions.")
    tlds: list[str] | None = Field(default=None, max_length=50, description="Only these extensions, without the dot.")

    @field_validator("tlds")
    @classmethod
    def _tlds(cls, v: list[str] | None) -> list[str] | None:
        return _check_tlds(v)


class NodeRingsListTldPricesTool(NodeRingsBaseTool):
    name: str = "noderings_list_tld_prices"
    description: str = (
        "Prices per domain extension (TLD): registration, renewal, transfer, restore and WHOIS privacy per year."
    )
    args_schema: type[BaseModel] = ListTldPricesInput

    async def _invoke(self, api: Api, a: ListTldPricesInput) -> str:
        query: dict[str, Any] = {"page": 0, "pageSize": 1000}
        if a.featured_only:
            query["featuredOnly"] = True
        r = await api.call(lambda c: c.request("GET", "/v1/registrar/tlds", query=query))
        rows = [t for t in (r or {}).get("tlds") or [] if not a.tlds or str(t.get("tld")) in a.tlds]
        return self.out(f.capped((f.tld_price(t) for t in rows), "tlds", self.policy.max_list_items))


# --- registered domains ---------------------------------------------------------------------


class ListDomainsInput(BaseModel):
    search: str | None = Field(default=None, max_length=253, description="Only names containing this text.")
    expiring_soon: bool = Field(default=False, description="Only domains to renew within 30 days.")
    needs_attention: bool = Field(
        default=False, description="Only domains with a hold, pending verification, failed renewal or transfer out."
    )


class NodeRingsListDomainsTool(NodeRingsBaseTool):
    name: str = "noderings_list_domains"
    description: str = (
        "List the domains registered through NodeRings with state, expiry, auto-renew, lock and nameservers."
    )
    args_schema: type[BaseModel] = ListDomainsInput

    async def _invoke(self, api: Api, a: ListDomainsInput) -> str:
        limit = self.policy.max_list_items
        query: dict[str, Any] = {"page": 0, "pageSize": min(limit, 100)}
        if a.search:
            query["search"] = a.search.strip()
        if a.expiring_soon:
            query["expiringSoon"] = True
        if a.needs_attention:
            query["needsAttention"] = True
        r = await api.call(lambda c: c.request("GET", "/v1/registrar/domains", query=query)) or {}
        rows = r.get("domains") or []
        return self.out(
            f.capped((f.registered_domain(d) for d in rows), "domains", limit, int(r.get("totalCount") or 0))
        )


class NodeRingsGetDomainTool(_DomainTool):
    name: str = "noderings_get_domain"
    description: str = (
        "One registered domain in detail: state, holds, expiry, renewal price, auto-renew, transfer lock, "
        "nameservers, DNSSEC and registrant."
    )
    args_schema: type[BaseModel] = _DomainNameInput

    async def _invoke(self, api: Api, a: _DomainNameInput) -> str:
        d = await api.call(lambda c: c.request("GET", f"/v1/registrar/domains/{a.name}"))
        return self.out({"domain": f.registered_domain(d or {})})


class NodeRingsListDomainEventsTool(_DomainTool):
    name: str = "noderings_list_domain_events"
    description: str = "The activity log of one registered domain, newest first."
    args_schema: type[BaseModel] = _DomainNameInput

    async def _invoke(self, api: Api, a: _DomainNameInput) -> str:
        limit = self.policy.max_list_items
        query = {"page": 0, "pageSize": min(limit, 100)}
        r = await api.call(lambda c: c.request("GET", f"/v1/registrar/domains/{a.name}/events", query=query)) or {}
        rows = r.get("events") or []
        return self.out(f.capped((f.domain_event(e) for e in rows), "events", limit, int(r.get("totalCount") or 0)))


class ListDomainContactsInput(BaseModel):
    search: str | None = Field(default=None, max_length=255, description="Only contacts matching this text.")


class NodeRingsListDomainContactsTool(NodeRingsBaseTool):
    name: str = "noderings_list_domain_contacts"
    description: str = (
        "Saved registrant contacts (id, label, name, organization, country, email, default). New contacts are "
        "created in the NodeRings portal."
    )
    args_schema: type[BaseModel] = ListDomainContactsInput

    async def _invoke(self, api: Api, a: ListDomainContactsInput) -> str:
        limit = self.policy.max_list_items
        query: dict[str, Any] = {"page": 0, "pageSize": min(limit, 100)}
        if a.search:
            query["search"] = a.search.strip()
        r = await api.call(lambda c: c.request("GET", "/v1/registrar/contacts", query=query)) or {}
        rows = r.get("contacts") or []
        return self.out(f.capped((f.domain_contact(x) for x in rows), "contacts", limit, int(r.get("totalCount") or 0)))


class GetDomainOrderInput(BaseModel):
    order_id: str = Field(pattern=UUID_PATTERN, description="Domain order id.")


class NodeRingsGetDomainOrderTool(NodeRingsBaseTool):
    name: str = "noderings_get_domain_order"
    description: str = "One domain order with its state and per-domain progress. Poll it after checkout."
    args_schema: type[BaseModel] = GetDomainOrderInput
    resource: ClassVar[tuple[str, str] | None] = ("domain order", "order_id")

    async def _invoke(self, api: Api, a: GetDomainOrderInput) -> str:
        o = await api.call(lambda c: c.request("GET", f"/v1/registrar/orders/{a.order_id}"))
        return self.out({"order": f.domain_order(o or {})})


# --- orders ----------------------------------------------------------------------------------


class CreateDomainOrderInput(BaseModel):
    names: list[str] = Field(min_length=1, max_length=10, description="Domain names to register, e.g. ['example.com'].")
    years: int = Field(default=1, ge=1, le=10, description="Registration years for each name (1-10).")
    auto_renew: bool | None = Field(default=None, description="Renew automatically with the saved card.")
    whois_privacy: bool | None = Field(default=None, description="Add WHOIS privacy where the TLD allows it.")
    contact_id: str | None = Field(
        default=None, max_length=64, description="Registrant contact id from noderings_list_domain_contacts."
    )
    nameservers: list[str] | None = Field(
        default=None, description="2-13 custom nameservers. Leave out to use NodeRings DNS (a zone is created)."
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("names")
    @classmethod
    def _n(cls, v: list[str]) -> list[str]:
        return _names(v)

    @field_validator("nameservers")
    @classmethod
    def _ns(cls, v: list[str] | None) -> list[str] | None:
        return _nameservers(v)


class NodeRingsCreateDomainOrderTool(NodeRingsBaseTool):
    name: str = "noderings_create_domain_order"
    description: str = (
        "Start registering domains: creates an unpaid order and returns the quote with tax, the terms version "
        "and whether consent to automatic renewal charges is needed. Nothing is charged; payment is "
        "noderings_checkout_domain_order. Set confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = CreateDomainOrderInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: CreateDomainOrderInput) -> str:
        self.require_confirm(a)
        items = []
        for n in a.names:
            item: dict[str, Any] = {"kind": "DOMAIN_ORDER_ITEM_KIND_REGISTER", "domainName": n, "years": a.years}
            if a.auto_renew is not None:
                item["autoRenew"] = a.auto_renew
            if a.whois_privacy is not None:
                item["whoisPrivacy"] = a.whois_privacy
            items.append(item)
        body: dict[str, Any] = {
            "items": items,
            "nsMode": "DOMAIN_NS_MODE_CUSTOM" if a.nameservers else "DOMAIN_NS_MODE_NODERINGS",
        }
        if a.nameservers:
            body["nameservers"] = a.nameservers
        if a.contact_id:
            body["contactId"] = a.contact_id
        if (d := self.dry("POST", "/v1/registrar/orders", body)) is not None:
            return d
        body["idempotencyKey"] = str(uuid.uuid4())
        order = await api.call(lambda c: c.request("POST", "/v1/registrar/orders", body=body))
        return self.out(await _order_with_quote(api, order or {}))


class RenewDomainInput(_DomainNameInput):
    years: int = Field(default=1, ge=1, le=10, description="Years to add (1-10).")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsRenewDomainTool(_DomainTool):
    name: str = "noderings_renew_domain"
    description: str = (
        "Start renewing a registered domain: creates an unpaid renewal order and returns the quote with tax. "
        "Nothing is charged; payment is noderings_checkout_domain_order. Set confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = RenewDomainInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: RenewDomainInput) -> str:
        self.require_confirm(a)
        path = f"/v1/registrar/domains/{a.name}/renew"
        if (d := self.dry("POST", path, {"years": a.years})) is not None:
            return d
        body = {"years": a.years, "idempotencyKey": str(uuid.uuid4())}
        order = await api.call(lambda c: c.request("POST", path, body=body))
        return self.out(await _order_with_quote(api, order or {}))


class CheckoutDomainOrderInput(BaseModel):
    order_id: str = Field(
        pattern=UUID_PATTERN, description="Order id from noderings_create_domain_order or noderings_renew_domain."
    )
    accept_terms_version: str = Field(
        min_length=1, max_length=64, description="The quote's terms_version, after the user accepted those terms."
    )
    mit_consent: bool = Field(
        description="The user consents to automatic renewal charges (required when the quote says mit_consent_required)."
    )
    expected_total: str = Field(
        min_length=1, max_length=32, description="The quote total the user agreed to pay, e.g. '12.99'."
    )
    payment_method_id: str | None = Field(
        default=None, max_length=64, description="Card to charge. Leave out to use the organization's default card."
    )
    confirm: bool = Field(description=CONFIRM_PAID_DESCRIPTION)

    @field_validator("expected_total")
    @classmethod
    def _total(cls, v: str) -> str:
        _decimal(v)
        return v.strip()


class NodeRingsCheckoutDomainOrderTool(NodeRingsBaseTool):
    name: str = "noderings_checkout_domain_order"
    description: str = (
        "Pay a domain order with the saved card. THIS SPENDS MONEY: show the user the total, the terms and (if "
        "required) the automatic renewal consent first, and set confirm=true only after they explicitly agreed. "
        "Card only. Refused when the total changed. If the card needs 3-D Secure, returns a portal link where the "
        "user finishes the purchase."
    )
    args_schema: type[BaseModel] = CheckoutDomainOrderInput
    kind: ClassVar[ToolKind] = "write"
    resource: ClassVar[tuple[str, str] | None] = ("domain order", "order_id")

    def require_confirm(self, a: Any) -> None:
        if getattr(a, "confirm", False) is not True:
            raise RefusedError(
                "confirm is not true. This charges the card: show the user the total and the terms, ask them to "
                "agree explicitly, then call again with confirm=true."
            )

    async def _invoke(self, api: Api, a: CheckoutDomainOrderInput) -> str:
        self.require_confirm(a)
        card = await self._card(api, a.payment_method_id)
        path = f"/v1/registrar/orders/{a.order_id}"
        if self.policy.dry_run:
            order = await api.call(lambda c: c.request("GET", path)) or {}
            total, currency = order.get("total"), order.get("currency")
            terms = order.get("termsVersion")
            mit_required = any(i.get("autoRenew") for i in order.get("items") or [])
        else:
            quote = await _quote(api, a.order_id)
            if quote.get("taxRequiresAddress") or quote.get("billingCountryConfirmationRequired"):
                raise RefusedError(
                    "tax needs a billing address or a confirmed billing country. Ask the user to finish the "
                    f"purchase in the portal: {portal_checkout_url(a.order_id)}"
                )
            total, currency = quote.get("total"), quote.get("currency")
            terms = quote.get("termsVersion")
            mit_required = bool(quote.get("mitConsentRequired"))
        if _decimal(str(total or "0")) != _decimal(a.expected_total):
            raise RefusedError(
                f"the total is now {f.amount(str(total or '0'))} {currency or ''}, not {a.expected_total}. Show the "
                "user the new total and ask again."
            )
        if terms and a.accept_terms_version != terms:
            raise RefusedError(
                f"the current terms version is {terms}. Show the user those terms and ask them to accept them."
            )
        if mit_required and not a.mit_consent:
            raise RefusedError(
                "an item renews automatically, so the user must consent to automatic renewal charges "
                "(mit_consent=true), or turn auto-renew off for it."
            )
        body: dict[str, Any] = {
            "paymentMethodId": card["id"],
            "idempotencyKey": f"checkout:{a.order_id}:{card['id']}",
            "acceptTermsVersion": a.accept_terms_version,
            "mitConsent": a.mit_consent,
        }
        charge = {"total": f.amount(str(total or "0")), "currency": currency, "card": card.get("label")}
        if (d := self.dry("POST", f"{path}/checkout", body, charge=charge)) is not None:
            return d
        try:
            r = await api.call(lambda c: c.request("POST", f"{path}/checkout", body=body)) or {}
        except APIError as exc:
            if exc.reason == "REQUIRES_PORTAL_VERIFICATION":
                return self.out(_portal_verification(a.order_id, _metadata(exc).get("portal_url")))
            raise
        if r.get("requiresAction"):
            return self.out(_portal_verification(a.order_id, None))
        order = r.get("order") or {}
        state = f.word(r.get("state") or order.get("state"), "DOMAIN_ORDER_STATE_")
        return self.out(
            {
                "status": state,
                "order": f.domain_order(order),
                "next": (
                    "The order is under manual review; the card is authorized, not charged yet. "
                    if state == "in_review"
                    else ""
                )
                + "Poll noderings_get_domain_order every few seconds until the order is completed or failed.",
            }
        )

    async def _card(self, api: Api, payment_method_id: str | None) -> dict[str, Any]:
        if payment_method_id:
            return {"id": payment_method_id.strip()}
        r = await api.call(lambda c: c.payment_method.list_payment_methods(only_default=True))
        cards = [pm for pm in r.payment_methods if pm.id]
        cards.sort(key=lambda pm: not pm.is_default)
        if not cards:
            raise RefusedError(
                f"the organization has no saved card. Ask the user to add one in the portal ({f.PORTAL_URL}/billing) "
                "and try again. Domains are paid by card only."
            )
        pm = cards[0]
        label = " ".join(x for x in (pm.brand, f"****{pm.last_4}" if pm.last_4 else "") if x)
        return {"id": pm.id, "label": label or None}


def _metadata(exc: APIError) -> dict[str, str]:
    for d in exc.details:
        if str(d.get("@type", "")).endswith("google.rpc.ErrorInfo"):
            md = d.get("metadata") or {}
            return {str(k): str(v) for k, v in md.items()}
    return {}


def _portal_verification(order_id: str, url: str | None) -> dict[str, Any]:
    return {
        "status": "requires_portal_verification",
        "order_id": order_id,
        "portal_url": url or portal_checkout_url(order_id),
        "message": (
            "The card needs 3-D Secure verification, which only the user can do. Nothing was charged. Ask them to "
            "finish the purchase in the NodeRings portal at portal_url."
        ),
    }


# --- domain settings ---------------------------------------------------------------------


class SetDomainNameserversInput(_DomainNameInput):
    use_noderings_dns: bool | None = Field(default=None, description="Point the domain at NodeRings DNS.")
    nameservers: list[str] | None = Field(default=None, description="2-13 custom nameservers instead.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @field_validator("nameservers")
    @classmethod
    def _ns(cls, v: list[str] | None) -> list[str] | None:
        return _nameservers(v)

    @model_validator(mode="after")
    def _one(self) -> SetDomainNameserversInput:
        if bool(self.use_noderings_dns) == bool(self.nameservers):
            raise ValueError("give either use_noderings_dns=true or nameservers, not both")
        return self


class NodeRingsSetDomainNameserversTool(_DomainTool):
    name: str = "noderings_set_domain_nameservers"
    description: str = (
        "Change a registered domain's nameservers: NodeRings DNS (use_noderings_dns=true) or 2-13 custom "
        "nameservers. Wrong nameservers take the domain's websites and email offline. Set confirm=true only after "
        "the user agreed."
    )
    args_schema: type[BaseModel] = SetDomainNameserversInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: SetDomainNameserversInput) -> str:
        self.require_confirm(a)
        body: dict[str, Any] = (
            {"nsMode": "DOMAIN_NS_MODE_NODERINGS"}
            if a.use_noderings_dns
            else {"nsMode": "DOMAIN_NS_MODE_CUSTOM", "nameservers": a.nameservers}
        )
        path = f"/v1/registrar/domains/{a.name}/nameservers"
        if (d := self.dry("PUT", path, body)) is not None:
            return d
        r = await api.call(lambda c: c.request("PUT", path, body=body))
        return self.out({"domain": f.registered_domain(r or {})})


class SetDomainAutoRenewInput(_DomainNameInput):
    auto_renew: bool = Field(description="Renew automatically before expiry with the saved card.")
    mit_consent: bool = Field(
        default=False, description="The user consents to automatic renewal charges. Required to turn auto-renew on."
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsSetDomainAutoRenewTool(_DomainTool):
    name: str = "noderings_set_domain_auto_renew"
    description: str = (
        "Turn automatic renewal of a registered domain on or off. Turning it on needs the user's consent to "
        "automatic card charges (mit_consent=true). With it off, the domain expires unless renewed by hand. Set "
        "confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = SetDomainAutoRenewInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: SetDomainAutoRenewInput) -> str:
        self.require_confirm(a)
        if a.auto_renew and not a.mit_consent:
            raise RefusedError(
                "turning auto-renew on charges the card automatically before expiry. Ask the user for consent and "
                "call again with mit_consent=true."
            )
        body: dict[str, Any] = {"autoRenew": a.auto_renew}
        if a.auto_renew:
            body["mitConsent"] = True
        path = f"/v1/registrar/domains/{a.name}/auto-renew"
        if (d := self.dry("PUT", path, body)) is not None:
            return d
        r = await api.call(lambda c: c.request("PUT", path, body=body))
        return self.out({"domain": f.registered_domain(r or {})})


class SetDomainTransferLockInput(_DomainNameInput):
    locked: bool = Field(description="true locks the domain against transfers. Unlocking is done in the portal.")
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)


class NodeRingsSetDomainTransferLockTool(_DomainTool):
    name: str = "noderings_set_domain_transfer_lock"
    description: str = (
        "Lock a registered domain against transfers to another registrar. Unlocking needs the user to "
        "re-authenticate, so it is done in the NodeRings portal. Set confirm=true only after the user agreed."
    )
    args_schema: type[BaseModel] = SetDomainTransferLockInput
    kind: ClassVar[ToolKind] = "write"

    async def _invoke(self, api: Api, a: SetDomainTransferLockInput) -> str:
        self.require_confirm(a)
        if not a.locked:
            raise RefusedError(
                "unlocking a domain needs the user to re-authenticate, which these tools cannot do. Ask the user to "
                f"unlock it in the NodeRings portal: {portal_domain_url(a.name)}"
            )
        body = {"locked": True}
        path = f"/v1/registrar/domains/{a.name}/lock"
        if (d := self.dry("PUT", path, body)) is not None:
            return d
        r = await api.call(lambda c: c.request("PUT", path, body=body))
        return self.out({"domain": f.registered_domain(r or {})})


class DnskeyInput(BaseModel):
    flags: int = Field(ge=0, le=65535, description="257 for a KSK, 256 for a ZSK.")
    protocol: int = Field(default=3, ge=0, le=255, description="Always 3.")
    algorithm: int = Field(ge=0, le=255, description="DNSSEC algorithm number, e.g. 13.")
    public_key: str = Field(min_length=1, max_length=2048, description="Base64 public key.")


class DsRecordInput(BaseModel):
    key_tag: int = Field(ge=0, le=65535)
    algorithm: int = Field(ge=0, le=255)
    digest_type: int = Field(ge=0, le=255)
    digest: str = Field(min_length=1, max_length=256, pattern=r"^[0-9A-Fa-f]+$")


class SetDomainDnssecInput(_DomainNameInput):
    mode: Literal["off", "managed", "custom"] = Field(
        description="'managed': NodeRings signs and publishes the keys (NodeRings DNS). 'custom': your DNSKEY/DS "
        "records (custom nameservers). 'off': remove DNSSEC."
    )
    dnskeys: list[DnskeyInput] | None = Field(default=None, max_length=8, description="custom mode: DNSKEY records.")
    ds_records: list[DsRecordInput] | None = Field(
        default=None, max_length=8, description="custom mode: DS records, where the TLD accepts them."
    )
    confirm: bool = Field(description=CONFIRM_DESCRIPTION)

    @model_validator(mode="after")
    def _keys(self) -> SetDomainDnssecInput:
        has_keys = bool(self.dnskeys or self.ds_records)
        if self.mode == "custom" and not has_keys:
            raise ValueError("custom mode needs dnskeys or ds_records")
        if self.mode != "custom" and has_keys:
            raise ValueError("dnskeys and ds_records are only for custom mode")
        return self


class NodeRingsSetDomainDnssecTool(_DomainTool):
    name: str = "noderings_set_domain_dnssec"
    description: str = (
        "Set DNSSEC for a registered domain: managed (NodeRings keys), custom (your keys) or off. Wrong keys make "
        "the domain fail to resolve for validating resolvers. Set confirm=true only after the user agreed; for "
        "'off' only after they explicitly asked."
    )
    args_schema: type[BaseModel] = SetDomainDnssecInput
    kind: ClassVar[ToolKind] = "write"

    def require_confirm(self, a: Any) -> None:
        if getattr(a, "confirm", False) is True:
            return
        if getattr(a, "mode", "") == "off":
            raise RefusedError(
                "confirm is not true. Turning DNSSEC off removes the keys at the registry: ask the user to confirm "
                "explicitly, then call again with confirm=true."
            )
        super().require_confirm(a)

    async def _invoke(self, api: Api, a: SetDomainDnssecInput) -> str:
        self.require_confirm(a)
        body: dict[str, Any] = {"mode": f"DOMAIN_DNSSEC_MODE_{a.mode.upper()}"}
        if a.dnskeys:
            body["dnskeys"] = [
                {"flags": k.flags, "protocol": k.protocol, "algorithm": k.algorithm, "publicKey": k.public_key}
                for k in a.dnskeys
            ]
        if a.ds_records:
            body["dsRecords"] = [
                {"keyTag": d.key_tag, "algorithm": d.algorithm, "digestType": d.digest_type, "digest": d.digest}
                for d in a.ds_records
            ]
        path = f"/v1/registrar/domains/{a.name}/dnssec"
        if (d := self.dry("PUT", path, body)) is not None:
            return d
        r = await api.call(lambda c: c.request("PUT", path, body=body))
        return self.out({"domain": f.registered_domain(r or {})})
