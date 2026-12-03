"""Domain tools: search merging, order and checkout safety, portal hand-offs."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from conftest import CARD_ID, ORDER_ID, QUOTE, TERMS, FakeAPI, domain_order

from langchain_noderings import TOOL_NAMES

CHECKOUT = {
    "order_id": ORDER_ID,
    "accept_terms_version": TERMS,
    "mit_consent": True,
    "expected_total": "12.66",
    "confirm": True,
}


def call(tools: dict[str, Any], name: str, /, **args: Any) -> dict[str, Any]:
    out = tools[name].invoke(args)
    assert not out.startswith(("NodeRings error", "Refused")), out
    return json.loads(out)  # type: ignore[no-any-return]


def refused(tools: dict[str, Any], name: str, /, **args: Any) -> str:
    out = tools[name].invoke(args)
    assert out.startswith("Refused, nothing was changed:"), out
    return out  # type: ignore[no-any-return]


def test_no_auth_code_tool() -> None:
    assert not [n for n in TOOL_NAMES if "auth_code" in n or "transfer_out" in n]


def test_search_merges_keywords(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_search_domains",
        keywords=["evergreen coffee", "evergreencoffee.com"],
        tlds=[".COM", "io"],
        include_suggestions=True,
    )
    reqs = api.find("POST", "/v1/registrar/search")
    assert [r.body for r in reqs] == [
        {"query": "evergreen coffee", "includeSuggestions": True, "tlds": ["com", "io"]},
        {"query": "evergreencoffee.com", "includeSuggestions": True, "tlds": ["com", "io"]},
    ]
    assert [d["name"] for d in out["domains"]] == ["evergreencoffee.com", "evergreencoffee.io"]
    assert out["domains"][0] == {
        "name": "evergreencoffee.com",
        "availability": "available",
        "currency": "USD",
        "first_year_price": "10.46",
        "renewal_price": "12",
    }
    assert out["domains"][1]["availability"] == "taken"


@pytest.mark.parametrize("args", [{"keywords": []}, {"keywords": ["a"] * 6}, {"keywords": ["x"], "tlds": ["c om"]}])
def test_search_validates(args: dict[str, Any], tools: dict[str, Any], api: FakeAPI) -> None:
    assert tools["noderings_search_domains"].invoke(args).startswith("NodeRings error: invalid arguments")
    assert api.requests == []


def test_check_and_prices(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_check_domains", names=["Example.ORG.", "example.org"])
    assert api.requests[-1].body == {"names": ["example.org"]}
    assert out["domains"][0]["name"] == "example.org"
    out = call(tools, "noderings_list_tld_prices", featured_only=True, tlds=["io"])
    assert api.requests[-1].params["featuredOnly"] == "true"
    assert out["tlds"] == [{"tld": "io", "currency": "USD", "register_price": "39", "renew_price": "59"}]


def test_domain_reads(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_list_domains", expiring_soon=True, search="ex")
    assert api.requests[-1].params == {"page": "0", "pageSize": "50", "search": "ex", "expiringSoon": "true"}
    d = out["domains"][0]
    assert d["state"] == "active" and d["nameservers_mode"] == "noderings" and d["dnssec"]["mode"] == "managed"
    assert d["registrant"] == "Example Org" and "auth_code" not in json.dumps(out)
    out = call(tools, "noderings_get_domain", name="Example.com")
    assert api.requests[-1].path == "/v1/registrar/domains/example.com"
    out = call(tools, "noderings_list_domain_events", name="example.com")
    assert out["events"][0] == {
        "time": "2026-12-01T10:00:00Z",
        "kind": "registered",
        "summary": "Registered for 1 year",
        "actor": "NodeRings",
    }
    out = call(tools, "noderings_list_domain_contacts")
    assert out["contacts"][0] == {
        "id": out["contacts"][0]["id"],
        "label": "Main",
        "name": "Ada Lovelace",
        "organization": "Example Org",
        "country": "NL",
        "email": "owner@example.com",
        "is_default": True,
        "email_verified": True,
    }  # no phone or street


def test_create_order_and_quote(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_create_domain_order",
        names=["example.org"],
        years=2,
        auto_renew=True,
        nameservers=["NS1.example.net.", "ns2.example.net"],
        confirm=True,
    )
    body = api.find("POST", "/v1/registrar/orders")[0].body
    assert len(body.pop("idempotencyKey")) == 36
    assert body == {
        "items": [
            {"kind": "DOMAIN_ORDER_ITEM_KIND_REGISTER", "domainName": "example.org", "years": 2, "autoRenew": True}
        ],
        "nsMode": "DOMAIN_NS_MODE_CUSTOM",
        "nameservers": ["ns1.example.net", "ns2.example.net"],
    }
    assert api.find("POST", f"/v1/registrar/orders/{ORDER_ID}/price")
    assert out["order_id"] == ORDER_ID
    q = out["quote"]
    assert q["total"] == "12.66" and q["terms_version"] == TERMS and q["mit_consent_required"] is True
    assert q["terms_url"] == "https://noderings.com/legal/domain-terms"
    assert "noderings_checkout_domain_order" in out["next"] and "Nothing is charged" in out["next"]
    assert not api.find("POST", ".*/checkout")


def test_create_order_defaults_to_noderings_dns(tools: dict[str, Any], api: FakeAPI) -> None:
    call(tools, "noderings_create_domain_order", names=["example.org"], contact_id="c1", confirm=True)
    body = api.find("POST", "/v1/registrar/orders")[0].body
    assert body["nsMode"] == "DOMAIN_NS_MODE_NODERINGS" and body["contactId"] == "c1" and "nameservers" not in body


def test_quote_needing_address_points_to_portal(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("POST", f"/v1/registrar/orders/{ORDER_ID}/price", {**QUOTE, "taxRequiresAddress": True})
    out = call(tools, "noderings_create_domain_order", names=["example.org"], confirm=True)
    assert f"https://noderings.com/domains/checkout/{ORDER_ID}" in out["next"]
    out = tools["noderings_checkout_domain_order"].invoke(CHECKOUT)
    assert out.startswith("Refused") and "/domains/checkout/" in out
    assert not api.find("POST", ".*/checkout")


def test_renew_creates_an_order(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_renew_domain", name="example.com", years=3, confirm=True)
    body = api.find("POST", "/v1/registrar/domains/example.com/renew")[0].body
    assert body["years"] == 3 and len(body["idempotencyKey"]) == 36
    assert out["order"]["items"][0]["kind"] == "renew"
    assert not api.find("POST", ".*/checkout")


def test_checkout_charges_default_card(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_checkout_domain_order", **CHECKOUT)
    assert api.find("GET", "/v1/payment-methods")[0].params["onlyDefault"] == "true"
    body = api.find("POST", f"/v1/registrar/orders/{ORDER_ID}/checkout")[0].body
    assert body == {
        "paymentMethodId": CARD_ID,
        "idempotencyKey": f"checkout:{ORDER_ID}:{CARD_ID}",
        "acceptTermsVersion": TERMS,
        "mitConsent": True,
    }
    assert out["status"] == "processing" and "noderings_get_domain_order" in out["next"]


def test_checkout_with_explicit_card_and_in_review(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on(
        "POST",
        f"/v1/registrar/orders/{ORDER_ID}/checkout",
        {"state": "DOMAIN_ORDER_STATE_IN_REVIEW", "order": domain_order("DOMAIN_ORDER_STATE_IN_REVIEW")},
    )
    out = call(tools, "noderings_checkout_domain_order", **CHECKOUT, payment_method_id="pm_123")
    assert not api.find("GET", "/v1/payment-methods")
    assert api.find("POST", ".*/checkout")[0].body["paymentMethodId"] == "pm_123"
    assert out["status"] == "in_review" and "manual review" in out["next"]


@pytest.mark.parametrize(
    ("change", "expect"),
    [
        ({"expected_total": "9.99"}, "the total is now 12.66 USD"),
        ({"accept_terms_version": "2025-01-01"}, f"the current terms version is {TERMS}"),
        ({"mit_consent": False}, "consent to automatic renewal charges"),
    ],
)
def test_checkout_refusals_send_no_charge(
    change: dict[str, Any], expect: str, tools: dict[str, Any], api: FakeAPI
) -> None:
    out = refused(tools, "noderings_checkout_domain_order", **{**CHECKOUT, **change})
    assert expect in out
    assert not api.find("POST", ".*/checkout")


def test_checkout_total_compares_amounts(tools: dict[str, Any], api: FakeAPI) -> None:
    call(tools, "noderings_checkout_domain_order", **{**CHECKOUT, "expected_total": "12.660"})


def test_checkout_without_confirm_is_explicit(tools: dict[str, Any], api: FakeAPI) -> None:
    out = refused(tools, "noderings_checkout_domain_order", **{**CHECKOUT, "confirm": False})
    assert "charges the card" in out
    assert api.requests == []


def test_checkout_without_card(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("GET", "/v1/payment-methods", {"paymentMethods": [], "totalCount": 0})
    out = refused(tools, "noderings_checkout_domain_order", **CHECKOUT)
    assert "no saved card" in out
    assert api.writes() == []


def test_checkout_3ds_returns_portal_link(tools: dict[str, Any], api: FakeAPI) -> None:
    link = f"https://portal.example/domains/checkout/{ORDER_ID}"
    api.error(
        "POST",
        f"/v1/registrar/orders/{ORDER_ID}/checkout",
        400,
        "This card needs verification.",
        reason="REQUIRES_PORTAL_VERIFICATION",
        code=9,
        metadata={"portal_url": link},
    )
    out = call(tools, "noderings_checkout_domain_order", **CHECKOUT)
    assert out["status"] == "requires_portal_verification" and out["portal_url"] == link
    aout = json.loads(asyncio.run(tools["noderings_checkout_domain_order"].ainvoke(CHECKOUT)))
    assert aout == out


def test_checkout_requires_action_never_leaks_client_secret(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on(
        "POST",
        f"/v1/registrar/orders/{ORDER_ID}/checkout",
        {"requiresAction": True, "clientSecret": "pi_secret_SENTINEL", "order": domain_order()},
    )
    out = tools["noderings_checkout_domain_order"].invoke(CHECKOUT)
    assert "SENTINEL" not in out
    data = json.loads(out)
    assert data["portal_url"] == f"https://noderings.com/domains/checkout/{ORDER_ID}"


def test_checkout_other_errors(tools: dict[str, Any], api: FakeAPI) -> None:
    api.error(
        "POST",
        f"/v1/registrar/orders/{ORDER_ID}/checkout",
        400,
        "The card was declined. Try another card.",
        reason="CARD_DECLINED",
        code=9,
    )
    out = tools["noderings_checkout_domain_order"].invoke(CHECKOUT)
    assert out == "NodeRings error: The card was declined. Try another card."


def test_dry_run_checkout_reads_only(make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(dry_run=True).get_tools()}
    out = call(tools, "noderings_checkout_domain_order", **CHECKOUT)
    assert out["dry_run"] is True and out["charge"] == {"total": "12.66", "currency": "USD", "card": "visa ****4242"}
    assert {r.method for r in api.requests} == {"GET"}


def test_nameservers(tools: dict[str, Any], api: FakeAPI) -> None:
    call(tools, "noderings_set_domain_nameservers", name="example.com", use_noderings_dns=True, confirm=True)
    assert api.requests[-1].body == {"nsMode": "DOMAIN_NS_MODE_NODERINGS"}
    call(
        tools,
        "noderings_set_domain_nameservers",
        name="example.com",
        nameservers=["ns1.example.net", "ns2.example.net"],
        confirm=True,
    )
    assert api.requests[-1].body == {
        "nsMode": "DOMAIN_NS_MODE_CUSTOM",
        "nameservers": ["ns1.example.net", "ns2.example.net"],
    }


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"use_noderings_dns": True, "nameservers": ["ns1.example.net", "ns2.example.net"]},
        {"nameservers": ["ns1.example.net"]},
        {"nameservers": ["ns1.example.net", "not a host"]},
    ],
)
def test_nameservers_validation(args: dict[str, Any], tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_set_domain_nameservers"].invoke({"name": "example.com", "confirm": True, **args})
    assert out.startswith("NodeRings error: invalid arguments")
    assert api.requests == []


def test_auto_renew_needs_consent(tools: dict[str, Any], api: FakeAPI) -> None:
    out = refused(tools, "noderings_set_domain_auto_renew", name="example.com", auto_renew=True, confirm=True)
    assert "mit_consent=true" in out and api.requests == []
    call(tools, "noderings_set_domain_auto_renew", name="example.com", auto_renew=True, mit_consent=True, confirm=True)
    assert api.requests[-1].body == {"autoRenew": True, "mitConsent": True}
    call(tools, "noderings_set_domain_auto_renew", name="example.com", auto_renew=False, confirm=True)
    assert api.requests[-1].body == {"autoRenew": False}


def test_unlock_goes_to_portal(tools: dict[str, Any], api: FakeAPI) -> None:
    out = refused(tools, "noderings_set_domain_transfer_lock", name="example.com", locked=False, confirm=True)
    assert "https://noderings.com/organization/domains/example.com" in out
    assert api.requests == []
    call(tools, "noderings_set_domain_transfer_lock", name="example.com", locked=True, confirm=True)
    assert api.requests[-1].body == {"locked": True}


def test_reauth_required_error(tools: dict[str, Any], api: FakeAPI) -> None:
    api.error("PUT", "/v1/registrar/domains/[^/]+/lock", 400, "Re-authenticate.", reason="REAUTH_REQUIRED", code=9)
    out = tools["noderings_set_domain_transfer_lock"].invoke({"name": "example.com", "locked": True, "confirm": True})
    assert out.startswith("NodeRings error: This change needs the user to re-authenticate")


def test_dnssec(tools: dict[str, Any], api: FakeAPI) -> None:
    out = refused(tools, "noderings_set_domain_dnssec", name="example.com", mode="off", confirm=False)
    assert "confirm explicitly" in out and api.requests == []
    call(tools, "noderings_set_domain_dnssec", name="example.com", mode="off", confirm=True)
    assert api.requests[-1].body == {"mode": "DOMAIN_DNSSEC_MODE_OFF"}
    call(
        tools,
        "noderings_set_domain_dnssec",
        name="example.com",
        mode="custom",
        dnskeys=[{"flags": 257, "algorithm": 13, "public_key": "AAAA"}],
        ds_records=[{"key_tag": 1, "algorithm": 13, "digest_type": 2, "digest": "ABCD"}],
        confirm=True,
    )
    assert api.requests[-1].body == {
        "mode": "DOMAIN_DNSSEC_MODE_CUSTOM",
        "dnskeys": [{"flags": 257, "protocol": 3, "algorithm": 13, "publicKey": "AAAA"}],
        "dsRecords": [{"keyTag": 1, "algorithm": 13, "digestType": 2, "digest": "ABCD"}],
    }
    for args in (
        {"mode": "custom"},
        {"mode": "managed", "ds_records": [{"key_tag": 1, "algorithm": 13, "digest_type": 2, "digest": "AB"}]},
    ):
        assert (
            tools["noderings_set_domain_dnssec"]
            .invoke({"name": "example.com", "confirm": True, **args})
            .startswith("NodeRings error: invalid arguments")
        )


def test_order_not_found(tools: dict[str, Any], api: FakeAPI) -> None:
    api.error("GET", f"/v1/registrar/orders/{ORDER_ID}", 404, "not found", code=5)
    out = tools["noderings_get_domain_order"].invoke({"order_id": ORDER_ID})
    assert out == f"NodeRings error: Not found: domain order {ORDER_ID}. List the resources first; do not guess ids."
