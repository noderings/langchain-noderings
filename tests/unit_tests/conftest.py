"""A fake NodeRings API behind httpx.MockTransport. No network is used."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from noderings import AsyncNodeRings, NodeRings

from langchain_noderings import NodeRingsToolkit

# A sentinel token: tests assert it never appears in any tool output.
TOKEN = "nrt_SENTINEL_TOKEN_must_never_leak_0123456789"

VM_ID = "11111111-1111-4111-8111-111111111111"
VM2_ID = "22222222-2222-4222-8222-222222222222"
PLAN_ID = "33333333-3333-4333-8333-333333333333"
REGION_ID = "44444444-4444-4444-8444-444444444444"
KEY_ID = "55555555-5555-4555-8555-555555555555"
ZONE_ID = "66666666-6666-4666-8666-666666666666"
SNAP_ID = "77777777-7777-4777-8777-777777777777"
ORG_ID = "88888888-8888-4888-8888-888888888888"
OTHER_REGION = "99999999-9999-4999-8999-999999999999"

ORDER_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
CONTACT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
CARD_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
TERMS = "2026-12-01"

PUBLIC_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleExampleExampleExampleExampleExample test@example"


def vm(
    id: str = VM_ID, hostname: str = "web-1", tags: list[str] | None = None, status: str = "OPERATION_STATUS_STARTED"
) -> dict[str, Any]:
    return {
        "id": id,
        "hostname": hostname,
        "operationStatus": status,
        "providerName": "Example Hosting",
        "regionCity": "Amsterdam",
        "regionCountry": "Netherlands",
        "planCode": "GC-2C-4G",
        "planId": PLAN_ID,
        "regionId": REGION_ID,
        "planBillingType": "BILLING_TYPE_USAGE",
        "cpu": 2,
        "memory": 4096,
        "storage": 81920,
        "ipv4": "203.0.113.10",
        "ipv6": "2001:db8::10",
        "distro": "DISTRO_UBUNTU_24_04",
        "tags": ["agent-managed"] if tags is None else tags,
        "createTime": "2026-11-29T10:00:00Z",
        "reinstallStatus": "REINSTALL_STATUS_NONE",
    }


PLAN = {
    "planId": PLAN_ID,
    "planCode": "GC-2C-4G",
    "organizationName": "Example Hosting",
    "organizationId": ORG_ID,
    "vcpus": 2,
    "ramGb": 4,
    "diskGb": 80,
    "billingType": "BILLING_TYPE_USAGE",
    "rating": 4.5,
    "totalReviews": 12,
    "regionId": REGION_ID,
    "planPrices": [
        {
            "unitAmount": "0.015000",
            "currency": "USD",
            "unitName": "per compute-hour",
            "metricName": "compute-hours",
            "billingPeriod": "BILLING_PERIOD_MONTH",
            "pricingModel": "PRICING_MODEL_USAGE_BASED",
            "productType": "PRODUCT_TYPE_PLAN",
            "minimumCharge": "0.015000",
            "maximumCharge": "10.950000",
        },
        {"unitAmount": "0.000000", "currency": "USD", "unitName": "per GB", "productType": "PRODUCT_TYPE_PLAN"},
    ],
    "planRegions": [{"regionId": REGION_ID, "city": "Amsterdam", "country": "Netherlands"}],
}

SEARCH_RESULT = {
    "planId": PLAN_ID,
    "regionId": REGION_ID,
    "planCode": "GC-2C-4G",
    "organizationName": "Example Hosting",
    "providerLogoUrl": "https://console.example/logo.png",
    "regionCity": "Amsterdam",
    "regionCountry": "Netherlands",
    "vcpus": 2,
    "ramGb": 4,
    "diskGb": 80,
    "billingType": "BILLING_TYPE_USAGE",
    "planPrice": {"unitAmount": "0.015000", "currency": "USD", "unitName": "per compute-hour"},
    "rating": 4.5,
    "totalReviews": 12,
}

SSH_KEY = {
    "id": KEY_ID,
    "name": "laptop",
    "keyType": "ed25519",
    "fingerprint": "SHA256:example",
    "publicKey": PUBLIC_KEY,
    "organizationId": ORG_ID,
}

ZONE = {
    "id": ZONE_ID,
    "name": "example.com",
    "state": "DNS_ZONE_STATE_ACTIVE",
    "assignedNameservers": ["ns1.example.net", "ns2.example.net"],
    "delegationOk": True,
}

RECORDS = [
    {
        "name": "@",
        "type": "SOA",
        "ttl": 3600,
        "rdata": ["ns1.example.net. hostmaster.example.net. 0 1 1 1 1"],
        "system": True,
    },
    {"name": "@", "type": "NS", "ttl": 3600, "rdata": ["ns1.example.net."], "system": True},
    {"name": "www", "type": "A", "ttl": 300, "rdata": ["203.0.113.20"]},
]

SNAPSHOT = {
    "id": SNAP_ID,
    "name": "snap-1",
    "description": "before upgrade",
    "operationStatus": "SNAPSHOT_OPERATION_STATUS_COMPLETED",
    "snapshotStatus": "SNAPSHOT_STATUS_ACTIVE",
    "createdAt": "2026-11-29T11:00:00Z",
}


def search_row(name: str, availability: str = "DOMAIN_AVAILABILITY_AVAILABLE") -> dict[str, Any]:
    return {
        "name": name,
        "tld": name.split(".", 1)[1],
        "availability": availability,
        "currency": "USD",
        "firstYearPrice": "10.460000",
        "renewalPrice": "12.000000",
        "transferPrice": "10.46",
        "isPromotion": False,
        "priceGapWarning": False,
        "riskTier": "TLD_RISK_TIER_NORMAL",
    }


DOMAIN = {
    "id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    "name": "example.com",
    "tld": "com",
    "state": "REGISTERED_DOMAIN_STATE_ACTIVE",
    "holds": [],
    "expiresAt": "2027-12-01T00:00:00Z",
    "renewBy": "2027-11-20T00:00:00Z",
    "autoRenew": True,
    "transferLock": True,
    "whoisPrivacy": False,
    "nsMode": "DOMAIN_NS_MODE_NODERINGS",
    "nameservers": ["ans1.example.net", "ans2.example.net"],
    "dnsZoneId": ZONE_ID,
    "dnssec": {"mode": "DOMAIN_DNSSEC_MODE_MANAGED", "status": "DOMAIN_DNSSEC_STATUS_ACTIVE", "dsAtParent": True},
    "renewal": {"currency": "USD", "renewalPrice": "12.00", "maxExtendYears": 9},
    "registrantContactId": CONTACT_ID,
    "registrantDisplayName": "Example Org",
    "verification": {"status": "DOMAIN_VERIFICATION_STATUS_VERIFIED", "email": "owner@example.com"},
}

CONTACT = {
    "id": CONTACT_ID,
    "label": "Main",
    "firstName": "Ada",
    "lastName": "Lovelace",
    "organization": "Example Org",
    "email": "owner@example.com",
    "phone": "+31201234567",
    "street": "Main Street 1",
    "city": "Amsterdam",
    "country": "NL",
    "isDefault": True,
    "emailVerified": True,
}


def domain_order(
    state: str = "DOMAIN_ORDER_STATE_QUOTED", kind: str = "DOMAIN_ORDER_ITEM_KIND_REGISTER"
) -> dict[str, Any]:
    return {
        "id": ORDER_ID,
        "state": state,
        "currency": "USD",
        "subtotal": "10.46",
        "taxAmount": "2.20",
        "total": "12.66",
        "termsVersion": TERMS,
        "items": [
            {
                "id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                "kind": kind,
                "domainName": "example.org",
                "years": 1,
                "sellPrice": "10.46",
                "renewalPrice": "12.00",
                "lineTotal": "12.66",
                "autoRenew": True,
                "state": "DOMAIN_ORDER_ITEM_STATE_PENDING",
                "stage": "DOMAIN_ORDER_ITEM_STAGE_PENDING",
            }
        ],
    }


QUOTE = {
    "orderId": ORDER_ID,
    "currency": "USD",
    "lines": [
        {
            "domainName": "example.org",
            "kind": "DOMAIN_ORDER_ITEM_KIND_REGISTER",
            "years": 1,
            "description": "example.org, 1 year",
            "sellPrice": "10.46",
            "subtotal": "10.46",
            "taxAmount": "2.20",
            "total": "12.66",
            "renewalPrice": "12.00",
            "available": True,
        }
    ],
    "subtotal": "10.46",
    "taxAmount": "2.20",
    "total": "12.66",
    "mitConsentRequired": True,
    "termsVersion": TERMS,
    "mitConsentText": "I allow NodeRings to charge my card for renewals.",
    "termsUrl": "/legal/domain-terms",
    "state": "DOMAIN_ORDER_STATE_QUOTED",
}


class Request:
    def __init__(self, r: httpx.Request) -> None:
        self.method = r.method
        self.path = r.url.path
        self.params = dict(r.url.params)
        self.headers = dict(r.headers)
        self.body: Any = json.loads(r.content) if r.content else None

    def __repr__(self) -> str:
        return f"{self.method} {self.path}"


Handler = Callable[[Request], "tuple[int, Any] | dict[str, Any] | list[Any]"]


class FakeAPI:
    """Routes ``(method, path regex)`` to a JSON answer and records every request."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.routes: list[tuple[str, re.Pattern[str], Any]] = []
        self.defaults()

    def on(self, method: str, path: str, answer: Any, status: int = 200) -> None:
        """Add a route; newer routes win. ``answer`` may be a callable taking the request."""
        self.routes.insert(0, (method, re.compile("^" + path + "$"), (status, answer)))

    def defaults(self) -> None:
        vms = [vm(), vm(VM2_ID, "db-1", tags=[], status="OPERATION_STATUS_STOPPED")]
        self.on(
            "POST",
            "/v1/marketplace/search",
            {
                "results": [SEARCH_RESULT],
                "totalCount": 1,
                "page": 0,
                "pageSize": 10,
                "appliedBillingType": "BILLING_TYPE_USAGE",
                "parsedQuery": {
                    "minVcpus": 2,
                    "minRamGb": 4,
                    "filterCity": "Amsterdam",
                    "filterCountry": "Netherlands",
                },
            },
        )
        self.on("GET", f"/v1/marketplace/plans/{PLAN_ID}", PLAN)
        self.on(
            "GET",
            "/v1/marketplace/regions",
            {"regions": [{"city": "Amsterdam", "country": "Netherlands"}], "totalCount": 1},
        )
        self.on(
            "GET",
            "/v1/marketplace/providers",
            {
                "providers": [
                    {
                        "organizationName": "Example Hosting",
                        "planId": PLAN_ID,
                        "planPrices": PLAN["planPrices"],
                        "planRegions": PLAN["planRegions"],
                        "rating": 4.5,
                        "totalReviews": 12,
                        "ipv6AvailableInFilteredRegion": True,
                        "hasCapacityInFilteredRegion": True,
                        "ddosProvider": "example",
                    }
                ],
                "totalCount": 1,
            },
        )
        self.on(
            "GET",
            "/v1/distros",
            {
                "distros": [
                    {
                        "distro": "DISTRO_UBUNTU_24_04",
                        "label": "Ubuntu 24.04 LTS",
                        "family": "ubuntu",
                        "version": "24.04",
                        "isDefault": True,
                    },
                    {"distro": "DISTRO_UNSPECIFIED", "label": ""},
                ]
            },
        )
        self.on("GET", "/v1/ssh-keys", {"sshKeys": [SSH_KEY], "totalCount": 1})
        self.on("POST", "/v1/ssh-keys", {"sshKey": SSH_KEY})
        self.on("DELETE", f"/v1/ssh-keys/{KEY_ID}", {"success": True})
        self.on("GET", "/v1/virtual-machines", lambda r: _vm_list(r, vms))
        self.on("GET", f"/v1/virtual-machines/{VM_ID}", vm())
        self.on("GET", f"/v1/virtual-machines/{VM2_ID}", vms[1])
        self.on(
            "POST",
            "/v1/virtual-machines",
            lambda r: {
                "success": True,
                "virtualMachine": {
                    **vm(),
                    "hostname": r.body["hostname"],
                    "tags": r.body.get("tags", []),
                    "operationStatus": "OPERATION_STATUS_CREATED",
                    "ipv4": "",
                    "ipv6": "",
                },
            },
        )
        for action in ("start", "stop", "restart", "reinstall"):
            self.on("POST", f"/v1/virtual-machines/[^/]+:{action}", vm())
        self.on("PATCH", "/v1/virtual-machines/[^/]+", vm())
        self.on("DELETE", "/v1/virtual-machines/[^/]+", {"success": True})
        self.on("GET", "/v1/virtual-machines/[^/]+/snapshots", {"snapshots": [SNAPSHOT], "totalCount": 1})
        self.on("POST", "/v1/virtual-machines/[^/]+/snapshots", {"success": True, "snapshot": SNAPSHOT})
        self.on("GET", "/v1/dns/zones", {"zones": [ZONE], "totalCount": 1})
        self.on("POST", "/v1/dns/zones", lambda r: {"zone": {**ZONE, "name": r.body["name"], "delegationOk": False}})
        self.on("GET", f"/v1/dns/zones/{ZONE_ID}", {"zone": ZONE})
        self.on("GET", f"/v1/dns/zones/{ZONE_ID}/records", lambda r: _record_list(r))
        self.on("PUT", f"/v1/dns/zones/{ZONE_ID}/records", lambda r: r.body["record"])
        self.on("DELETE", f"/v1/dns/zones/{ZONE_ID}/records", {"success": True})
        self.on(
            "POST",
            "/v1/registrar/search",
            lambda r: {
                "query": r.body["query"],
                "results": [
                    search_row("evergreencoffee.com"),
                    search_row("evergreencoffee.io", "DOMAIN_AVAILABILITY_TAKEN"),
                ],
            },
        )
        self.on("POST", "/v1/registrar/check", lambda r: {"results": [search_row(n) for n in r.body["names"]]})
        self.on(
            "GET",
            "/v1/registrar/tlds",
            {
                "tlds": [
                    {
                        "tld": "com",
                        "currency": "USD",
                        "registerPrice": "10.46",
                        "renewPrice": "12.00",
                        "featured": True,
                    },
                    {"tld": "io", "currency": "USD", "registerPrice": "39.00", "renewPrice": "59.00"},
                ],
                "totalCount": 2,
            },
        )
        self.on("GET", "/v1/registrar/domains", {"domains": [DOMAIN], "totalCount": 1})
        self.on("GET", "/v1/registrar/domains/[^/]+", DOMAIN)
        self.on(
            "GET",
            "/v1/registrar/domains/[^/]+/events",
            {
                "events": [
                    {
                        "id": "e1",
                        "kind": "DOMAIN_EVENT_KIND_REGISTERED",
                        "summary": "Registered for 1 year",
                        "actorName": "NodeRings",
                        "ip": "198.51.100.1",
                        "createTime": "2026-12-01T10:00:00Z",
                    }
                ],
                "totalCount": 1,
            },
        )
        for action in ("nameservers", "auto-renew", "lock", "dnssec"):
            self.on("PUT", f"/v1/registrar/domains/[^/]+/{action}", DOMAIN)
        self.on("POST", "/v1/registrar/domains/[^/]+/renew", domain_order(kind="DOMAIN_ORDER_ITEM_KIND_RENEW"))
        self.on("GET", "/v1/registrar/contacts", {"contacts": [CONTACT], "totalCount": 1})
        self.on("POST", "/v1/registrar/orders", domain_order())
        self.on("GET", f"/v1/registrar/orders/{ORDER_ID}", domain_order())
        self.on("POST", f"/v1/registrar/orders/{ORDER_ID}/price", QUOTE)
        self.on(
            "POST",
            f"/v1/registrar/orders/{ORDER_ID}/checkout",
            {
                "state": "DOMAIN_ORDER_STATE_PROCESSING",
                "order": domain_order("DOMAIN_ORDER_STATE_PROCESSING"),
                "paymentIntentId": "pi_123",
            },
        )
        self.on(
            "GET",
            "/v1/payment-methods",
            {
                "paymentMethods": [
                    {"id": CARD_ID, "type": "card", "brand": "visa", "last4": "4242", "isDefault": True}
                ],
                "totalCount": 1,
            },
        )
        self.on(
            "GET",
            "/v1/organization",
            {"organization": {"id": ORG_ID, "name": "Example Org", "type": "ORGANIZATION_TYPE_CLIENT"}},
        )

    def error(
        self,
        method: str,
        path: str,
        status: int,
        message: str = "",
        reason: str = "",
        code: int = 0,
        metadata: dict[str, str] | None = None,
    ) -> None:
        info: dict[str, Any] = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}
        if metadata:
            info["metadata"] = metadata
        details = [info] if reason else []
        self.on(method, path, {"code": code, "message": message, "details": details}, status)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        r = Request(request)
        self.requests.append(r)
        for method, pattern, (status, answer) in self.routes:
            if method == r.method and pattern.match(r.path):
                body = answer(r) if callable(answer) else answer
                return httpx.Response(status, json=body)
        return httpx.Response(404, json={"code": 5, "message": f"no fake route for {r}"})

    # --- assertions ---------------------------------------------------------

    def writes(self) -> list[Request]:
        reads = {"/v1/marketplace/search", "/v1/registrar/search", "/v1/registrar/check"}
        return [r for r in self.requests if r.method != "GET" and r.path not in reads]

    def find(self, method: str, path_re: str) -> list[Request]:
        p = re.compile("^" + path_re + "$")
        return [r for r in self.requests if r.method == method and p.match(r.path)]


def _vm_list(r: Request, vms: list[dict[str, Any]]) -> dict[str, Any]:
    status = r.params.get("filter.operationStatus") or r.params.get("filterOperationStatus")
    rows = [v for v in vms if not status or v["operationStatus"] == status]
    return {"virtualMachines": rows, "totalCount": len(rows)}


def _record_list(r: Request) -> dict[str, Any]:
    return {"records": RECORDS, "totalCount": len(RECORDS)}


@pytest.fixture
def api() -> FakeAPI:
    return FakeAPI()


@pytest.fixture
def client(api: FakeAPI) -> Iterator[NodeRings]:
    c = NodeRings(TOKEN, http_client=httpx.Client(transport=httpx.MockTransport(api)), max_retries=0)
    yield c
    c.close()


@pytest.fixture
def aclient(api: FakeAPI) -> AsyncNodeRings:
    return AsyncNodeRings(TOKEN, http_client=httpx.AsyncClient(transport=httpx.MockTransport(api)), max_retries=0)


@pytest.fixture
def make_toolkit(client: NodeRings, aclient: AsyncNodeRings) -> Callable[..., NodeRingsToolkit]:
    def make(**kw: Any) -> NodeRingsToolkit:
        kw.setdefault("mode", "read_write")
        kw.setdefault("allow_destructive", True)
        return NodeRingsToolkit(client=client, async_client=aclient, **kw)

    return make


@pytest.fixture
def tools(make_toolkit: Callable[..., NodeRingsToolkit]) -> dict[str, Any]:
    return {t.name: t for t in make_toolkit().get_tools()}
