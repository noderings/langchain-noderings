"""Request shape and output format of every tool, on the sync and async paths."""

from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import (
    KEY_ID,
    ORDER_ID,
    PLAN_ID,
    PUBLIC_KEY,
    REGION_ID,
    SEARCH_RESULT,
    TERMS,
    TOKEN,
    VM2_ID,
    VM_ID,
    ZONE_ID,
    FakeAPI,
    vm,
)

from langchain_noderings import TOOL_NAMES, NodeRingsToolkit

# One sample call per tool: (tool name, args).
CALLS: list[tuple[str, dict[str, Any]]] = [
    ("noderings_search_plans", {"query": "2 vcpu 4 GB in Amsterdam"}),
    ("noderings_get_plan", {"plan_id": PLAN_ID}),
    ("noderings_list_locations", {}),
    ("noderings_compare_providers", {"plan_code": "GC-2C-4G", "country": "Netherlands", "city": "Amsterdam"}),
    ("noderings_list_distros", {}),
    ("noderings_list_ssh_keys", {}),
    ("noderings_list_virtual_machines", {}),
    ("noderings_get_virtual_machine", {"vm_id": VM_ID}),
    ("noderings_list_snapshots", {"vm_id": VM_ID}),
    ("noderings_list_dns_zones", {}),
    ("noderings_list_dns_records", {"zone_id": ZONE_ID}),
    ("noderings_get_account", {}),
    ("noderings_create_ssh_key", {"name": "laptop", "public_key": PUBLIC_KEY, "confirm": True}),
    (
        "noderings_create_virtual_machine",
        {
            "hostname": "web-2",
            "plan_id": PLAN_ID,
            "region_id": REGION_ID,
            "distro": "DISTRO_UBUNTU_24_04",
            "ssh_key_ids": [KEY_ID],
            "confirm": True,
        },
    ),
    ("noderings_power_virtual_machine", {"vm_id": VM_ID, "action": "stop", "confirm": True}),
    ("noderings_tag_virtual_machine", {"vm_id": VM_ID, "add": ["prod"], "confirm": True}),
    ("noderings_create_snapshot", {"vm_id": VM_ID, "description": "before upgrade", "confirm": True}),
    ("noderings_create_dns_zone", {"name": "Example.ORG.", "confirm": True}),
    (
        "noderings_upsert_dns_record",
        {"zone_id": ZONE_ID, "name": "api", "type": "A", "values": ["203.0.113.30"], "confirm": True},
    ),
    (
        "noderings_reinstall_virtual_machine",
        {
            "vm_id": VM_ID,
            "distro": "DISTRO_DEBIAN_12",
            "ssh_key_ids": [KEY_ID],
            "confirm": True,
            "confirm_hostname": "web-1",
        },
    ),
    ("noderings_delete_virtual_machine", {"vm_id": VM_ID, "confirm": True, "confirm_hostname": "web-1"}),
    ("noderings_delete_dns_record", {"zone_id": ZONE_ID, "name": "www", "type": "A", "confirm": True}),
    ("noderings_delete_ssh_key", {"ssh_key_id": KEY_ID, "confirm": True}),
    ("noderings_search_domains", {"keywords": ["evergreen coffee"]}),
    ("noderings_check_domains", {"names": ["example.org"]}),
    ("noderings_list_tld_prices", {}),
    ("noderings_list_domains", {}),
    ("noderings_get_domain", {"name": "example.com"}),
    ("noderings_list_domain_events", {"name": "example.com"}),
    ("noderings_list_domain_contacts", {}),
    ("noderings_get_domain_order", {"order_id": ORDER_ID}),
    ("noderings_create_domain_order", {"names": ["example.org"], "confirm": True}),
    ("noderings_renew_domain", {"name": "example.com", "confirm": True}),
    (
        "noderings_checkout_domain_order",
        {
            "order_id": ORDER_ID,
            "accept_terms_version": TERMS,
            "mit_consent": True,
            "expected_total": "12.66",
            "confirm": True,
        },
    ),
    ("noderings_set_domain_nameservers", {"name": "example.com", "use_noderings_dns": True, "confirm": True}),
    ("noderings_set_domain_auto_renew", {"name": "example.com", "auto_renew": False, "confirm": True}),
    ("noderings_set_domain_transfer_lock", {"name": "example.com", "locked": True, "confirm": True}),
    ("noderings_set_domain_dnssec", {"name": "example.com", "mode": "managed", "confirm": True}),
]


def test_every_tool_has_a_sample_call() -> None:
    assert sorted(n for n, _ in CALLS) == sorted(TOOL_NAMES)
    assert len(TOOL_NAMES) == 38


@pytest.mark.parametrize(("name", "args"), CALLS, ids=[c[0] for c in CALLS])
def test_sync_and_async_give_the_same_answer(
    name: str, args: dict[str, Any], tools: dict[str, Any], api: FakeAPI
) -> None:
    out = tools[name].invoke(args)
    data = json.loads(out)
    assert "NodeRings error" not in out
    assert TOKEN not in out
    assert PUBLIC_KEY not in out
    assert "console.example" not in out  # no console / logo URLs
    n = len(api.requests)

    import asyncio

    aout = asyncio.run(tools[name].ainvoke(args))
    assert json.loads(aout) == data
    assert len(api.requests) == 2 * n  # the async path made the same calls


def call(tools: dict[str, Any], tool_name_: str, /, **args: Any) -> dict[str, Any]:
    out = tools[tool_name_].invoke(args)
    assert not out.startswith("NodeRings error"), out
    assert not out.startswith("Refused"), out
    return json.loads(out)  # type: ignore[no-any-return]


def test_search_plans(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_search_plans", query=" 2 vcpu ", billing_type="subscription", limit=5)
    (r,) = api.find("POST", "/v1/marketplace/search")
    assert r.body == {"query": "2 vcpu", "page": 0, "pageSize": 5, "filterBillingType": "BILLING_TYPE_SUBSCRIPTION"}
    assert out["plans"] == [
        {
            "plan_id": PLAN_ID,
            "region_id": REGION_ID,
            "plan_code": "GC-2C-4G",
            "provider": "Example Hosting",
            "city": "Amsterdam",
            "country": "Netherlands",
            "vcpus": 2,
            "ram_gb": 4,
            "disk_gb": 80,
            "billing_type": "usage",
            "price": {"amount": "0.015", "currency": "USD", "unit": "per compute-hour"},
            "rating": 4.5,
            "reviews": 12,
        }
    ]
    assert out["total"] == 1 and out["truncated"] is False
    assert out["understood_as"] == {
        "min_vcpus": 2,
        "min_ram_gb": 4,
        "city": "Amsterdam",
        "country": "Netherlands",
        "billing_type": "usage",
    }


def test_get_plan(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_get_plan", plan_id=PLAN_ID)
    assert out["price"] == {
        "amount": "0.015",
        "currency": "USD",
        "unit": "per compute-hour",
        "metric": "compute-hours",
        "pricing_model": "usage_based",
        "minimum_charge": "0.015",
        "maximum_charge": "10.95",
    }
    assert out["regions"] == [{"region_id": REGION_ID, "city": "Amsterdam", "country": "Netherlands"}]


def test_list_locations_asks_for_vm_regions(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_list_locations")
    (r,) = api.find("GET", "/v1/marketplace/regions")
    assert r.params == {"filterAssetType": "ASSET_TYPE_VM"}
    assert out == {"locations": [{"city": "Amsterdam", "country": "Netherlands"}], "total": 1, "truncated": False}


def test_compare_providers(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_compare_providers",
        plan_code="GC-2C-4G",
        country="Netherlands",
        city="Amsterdam",
        sort="cheapest",
        ipv6_only=True,
        limit=3,
    )
    (r,) = api.find("GET", "/v1/marketplace/providers")
    assert r.params["filterPlanCode"] == "GC-2C-4G"
    assert r.params["filterCity"] == "Amsterdam"
    assert r.params["planPriceSort"] == "PROVIDER_PLAN_PRICE_SORT_LEAST_EXPENSIVE_FIRST"
    assert r.params["filterIpv6AvailableOnly"] == "true"
    assert r.params["pageSize"] == "3"
    assert out["providers"][0]["ipv6_available"] is True
    assert out["providers"][0]["price"]["amount"] == "0.015"


def test_list_distros_skips_unspecified(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_list_distros")
    assert out["distros"] == [
        {
            "distro": "DISTRO_UBUNTU_24_04",
            "label": "Ubuntu 24.04 LTS",
            "family": "ubuntu",
            "version": "24.04",
            "default": True,
        }
    ]


def test_list_ssh_keys_hides_the_key_body(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_list_ssh_keys")
    assert out["ssh_keys"] == [{"id": KEY_ID, "name": "laptop", "type": "ed25519", "fingerprint": "SHA256:example"}]


def test_list_virtual_machines_output_shape(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_list_virtual_machines")
    assert out["total"] == 2 and out["truncated"] is False
    assert out["virtual_machines"][0] == {
        "id": VM_ID,
        "hostname": "web-1",
        "status": "started",
        "provider": "Example Hosting",
        "city": "Amsterdam",
        "country": "Netherlands",
        "plan_code": "GC-2C-4G",
        "vcpus": 2,
        "memory_mb": 4096,
        "ipv4": "203.0.113.10",
        "ipv6": "2001:db8::10",
        "tags": ["agent-managed"],
        "created": "2026-11-29T10:00:00Z",
    }
    assert out["virtual_machines"][1]["status"] == "stopped"


def test_list_virtual_machines_filters(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_list_virtual_machines", status="stopped")
    assert [v["id"] for v in out["virtual_machines"]] == [VM2_ID]
    (r,) = api.find("GET", "/v1/virtual-machines")
    assert "OPERATION_STATUS_STOPPED" in r.params.values()
    out = call(tools, "noderings_list_virtual_machines", tag="agent-managed")
    assert [v["id"] for v in out["virtual_machines"]] == [VM_ID]
    assert out["total"] == 1


def test_list_truncates(make_toolkit: Any) -> None:
    tools = {t.name: t for t in make_toolkit(max_list_items=1).get_tools()}
    out = call(tools, "noderings_list_virtual_machines")
    assert len(out["virtual_machines"]) == 1
    assert out["total"] == 2 and out["truncated"] is True
    out = call(tools, "noderings_list_virtual_machines", limit=50)
    assert len(out["virtual_machines"]) == 1  # max_list_items wins over limit


def test_unknown_enum_values_pass_through(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("GET", f"/v1/virtual-machines/{VM_ID}", vm(status="OPERATION_STATUS_HIBERNATING"))
    out = call(tools, "noderings_get_virtual_machine", vm_id=VM_ID)
    assert out["virtual_machine"]["status"] == "OPERATION_STATUS_HIBERNATING"


def test_get_virtual_machine_detail(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_get_virtual_machine", vm_id=VM_ID)["virtual_machine"]
    assert out["distro"] == "DISTRO_UBUNTU_24_04"
    assert out["storage_mb"] == 81920
    assert out["billing_type"] == "usage"
    assert out["backups_enabled"] is False
    assert out["reinstall_status"] == "none"


def test_snapshots(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_list_snapshots", vm_id=VM_ID)
    assert out["snapshots"][0]["status"] == "completed"
    assert out["snapshots"][0]["state"] == "active"
    out = call(tools, "noderings_create_snapshot", vm_id=VM_ID, description=" pre ", confirm=True)
    (r,) = api.find("POST", f"/v1/virtual-machines/{VM_ID}/snapshots")
    assert r.body == {"description": "pre"}


def test_dns_zone_and_records(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_list_dns_zones")
    assert out["dns_zones"][0]["nameservers"] == ["ns1.example.net", "ns2.example.net"]
    out = call(tools, "noderings_list_dns_records", zone_id=ZONE_ID, name="www", type="a")
    r = api.find("GET", f"/v1/dns/zones/{ZONE_ID}/records")[-1]
    assert r.params["name"] == "www" and r.params["type"] == "A"
    assert out["records"][2] == {"name": "www", "type": "A", "ttl": 300, "values": ["203.0.113.20"]}
    out = call(tools, "noderings_create_dns_zone", name="Example.ORG.", confirm=True)
    (r,) = api.find("POST", "/v1/dns/zones")
    assert r.body == {"name": "example.org"}
    assert out["dns_zone"]["name"] == "example.org"


def test_upsert_dns_record_body(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_upsert_dns_record",
        zone_id=ZONE_ID,
        name="mail",
        type="MX",
        ttl=600,
        values=["10 mx.example.net"],
        confirm=True,
    )
    (r,) = api.find("PUT", f"/v1/dns/zones/{ZONE_ID}/records")
    assert r.body == {"record": {"name": "mail", "type": "MX", "ttl": 600, "rdata": ["10 mx.example.net"]}}
    assert out == {
        "record": {"name": "mail", "type": "MX", "ttl": 600, "values": ["10 mx.example.net"]},
        "replaced": False,
    }


def test_upsert_dns_record_overwrite_allowed(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_upsert_dns_record",
        zone_id=ZONE_ID,
        name="WWW",
        type="A",
        values=["203.0.113.21"],
        allow_overwrite=True,
        confirm=True,
    )
    assert out["replaced"] is True
    assert len(api.find("PUT", f"/v1/dns/zones/{ZONE_ID}/records")) == 1


def test_delete_dns_record(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_delete_dns_record", zone_id=ZONE_ID, name="www", type="a", confirm=True)
    (r,) = api.find("DELETE", f"/v1/dns/zones/{ZONE_ID}/records")
    assert r.params == {"name": "www", "type": "A"}
    assert out["deleted"][0]["values"] == ["203.0.113.20"]


def test_create_virtual_machine_body_and_cost(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(
        tools,
        "noderings_create_virtual_machine",
        hostname="Web-2",
        plan_id=PLAN_ID,
        region_id=REGION_ID,
        distro="DISTRO_UBUNTU_24_04",
        ssh_key_ids=[KEY_ID, KEY_ID],
        tags=["demo"],
        confirm=True,
    )
    (r,) = api.find("POST", "/v1/virtual-machines")
    assert len(r.body.pop("idempotencyKey")) == 36  # the SDK makes the create safe to retry
    assert r.body == {
        "hostname": "web-2",
        "planId": PLAN_ID,
        "regionId": REGION_ID,
        "distro": "DISTRO_UBUNTU_24_04",
        "sshKeyIds": [KEY_ID],
        "tags": ["demo"],
    }
    assert out["cost"] == {
        "plan_code": "GC-2C-4G",
        "provider": "Example Hosting",
        "billing_type": "usage",
        "price": {
            "amount": "0.015",
            "currency": "USD",
            "unit": "per compute-hour",
            "metric": "compute-hours",
            "pricing_model": "usage_based",
            "minimum_charge": "0.015",
            "maximum_charge": "10.95",
        },
    }
    assert out["virtual_machine"]["status"] == "created"
    assert "ssh root@<ipv4>" in out["next"]


def test_create_virtual_machine_wait(tools: dict[str, Any], api: FakeAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    import langchain_noderings.tools.base as base

    monkeypatch.setattr(base, "WAIT_INTERVAL", 0.0)
    out = call(
        tools,
        "noderings_create_virtual_machine",
        hostname="web-2",
        plan_id=PLAN_ID,
        region_id=REGION_ID,
        distro="DISTRO_UBUNTU_24_04",
        ssh_key_ids=[KEY_ID],
        wait=True,
        confirm=True,
    )
    assert out["virtual_machine"]["status"] == "started"
    assert out["virtual_machine"]["ipv4"] == "203.0.113.10"
    assert api.find("GET", f"/v1/virtual-machines/{VM_ID}")


async def test_create_virtual_machine_wait_async(tools: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    import langchain_noderings.tools.base as base

    monkeypatch.setattr(base, "WAIT_INTERVAL", 0.0)
    out = json.loads(
        await tools["noderings_create_virtual_machine"].ainvoke(
            {
                "hostname": "web-2",
                "plan_id": PLAN_ID,
                "region_id": REGION_ID,
                "distro": "DISTRO_UBUNTU_24_04",
                "ssh_key_ids": [KEY_ID],
                "wait": True,
                "confirm": True,
            }
        )
    )
    assert out["virtual_machine"]["ipv4"] == "203.0.113.10"


def test_power_and_tag_and_reinstall(tools: dict[str, Any], api: FakeAPI) -> None:
    for action in ("start", "stop", "restart"):
        out = call(tools, "noderings_power_virtual_machine", vm_id=VM_ID, action=action, confirm=True)
        assert out["action"] == action
        assert api.find("POST", f"/v1/virtual-machines/{VM_ID}:{action}")
    call(tools, "noderings_tag_virtual_machine", vm_id=VM_ID, add=["a", "a"], remove=["b"], confirm=True)
    (r,) = api.find("PATCH", f"/v1/virtual-machines/{VM_ID}")
    assert r.body == {"addTags": ["a"], "removeTags": ["b"]}
    call(
        tools,
        "noderings_reinstall_virtual_machine",
        vm_id=VM_ID,
        distro="DISTRO_DEBIAN_12",
        ssh_key_ids=[KEY_ID],
        confirm=True,
        confirm_hostname="WEB-1",
    )
    (r,) = api.find("POST", f"/v1/virtual-machines/{VM_ID}:reinstall")
    assert r.body == {"distro": "DISTRO_DEBIAN_12", "sshKeyIds": [KEY_ID]}


def test_ssh_key_create_and_delete(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_create_ssh_key", name=" laptop ", public_key=PUBLIC_KEY + "\n", confirm=True)
    (r,) = api.find("POST", "/v1/ssh-keys")
    assert r.body == {"name": "laptop", "publicKey": PUBLIC_KEY}
    assert out["ssh_key"]["id"] == KEY_ID
    out = call(tools, "noderings_delete_ssh_key", ssh_key_id=KEY_ID, confirm=True)
    assert out == {"deleted": True, "ssh_key_id": KEY_ID}
    assert api.find("DELETE", f"/v1/ssh-keys/{KEY_ID}")


def test_delete_virtual_machine(tools: dict[str, Any], api: FakeAPI) -> None:
    out = call(tools, "noderings_delete_virtual_machine", vm_id=VM_ID, confirm=True, confirm_hostname="web-1")
    assert out == {"deleted": True, "vm_id": VM_ID, "hostname": "web-1"}
    assert api.find("DELETE", f"/v1/virtual-machines/{VM_ID}")


def test_get_account(tools: dict[str, Any]) -> None:
    out = call(tools, "noderings_get_account")
    assert out == {
        "organization": {
            "id": "88888888-8888-4888-8888-888888888888",
            "name": "Example Org",
            "type": "client",
            "verified": False,
        }
    }


def test_standalone_tool_with_token(api: FakeAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    """A tool built on its own makes its own client from token/base_url."""
    import httpx

    from langchain_noderings import NodeRingsGetAccountTool

    real = httpx.Client

    def patched(*a: Any, **kw: Any) -> httpx.Client:
        kw["transport"] = httpx.MockTransport(api)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "Client", patched)
    tool = NodeRingsGetAccountTool(token=TOKEN, base_url="https://api.example.test", organization_id=VM_ID)
    out = json.loads(tool.invoke({}))
    assert out["organization"]["name"] == "Example Org"
    assert api.requests[0].headers["x-organization-id"] == VM_ID
    assert api.requests[0].headers["user-agent"].startswith("langchain-noderings/")
    assert TOKEN not in repr(tool)
    assert TOKEN not in str(tool.model_dump())


def test_toolkit_without_token_builds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NODERINGS_TOKEN", raising=False)
    tools = NodeRingsToolkit().get_tools()
    assert len(tools) == 20
    out = tools[0].invoke({"query": "x"})
    assert out.startswith("NodeRings error: The NodeRings token is missing")


def _search(api: FakeAPI, results: list[dict[str, Any]], applied: str = "BILLING_TYPE_USAGE") -> None:
    parsed = {"minVcpus": 2, "minRamGb": 4, "filterCity": "Amsterdam", "filterCountry": "Netherlands"}
    body = {"results": results, "totalCount": len(results), "appliedBillingType": applied, "parsedQuery": parsed}
    api.on("POST", "/v1/marketplace/search", body)


def test_search_flags_plans_that_do_not_match_the_query(tools: dict[str, Any], api: FakeAPI) -> None:
    # The API drops its parsed filters when nothing matches and returns other plans.
    other = {**SEARCH_RESULT, "regionCity": "Ashburn", "regionCountry": "United States", "vcpus": 1, "ramGb": 1}
    _search(api, [other])
    out = json.loads(tools["noderings_search_plans"].invoke({"query": "2 vcpu 4 GB in Amsterdam"}))
    assert out["plans"][0]["matches_query"] is False
    assert "No plan matched every part of the query" in out["note"]
    assert "billing_type='subscription'" in out["hint"]


def test_search_matching_plans_carry_no_note(tools: dict[str, Any], api: FakeAPI) -> None:
    out = json.loads(tools["noderings_search_plans"].invoke({"query": "2 vcpu 4 GB in amsterdam"}))
    assert "matches_query" not in out["plans"][0]
    assert "note" not in out and "hint" not in out


def test_search_hint_only_when_billing_type_was_not_chosen(tools: dict[str, Any], api: FakeAPI) -> None:
    _search(api, [], applied="BILLING_TYPE_SUBSCRIPTION")
    t = tools["noderings_search_plans"]
    assert "hint" not in json.loads(t.invoke({"query": "x", "billing_type": "subscription"}))
    assert "Try billing_type='usage'" in json.loads(t.invoke({"query": "x"}))["hint"]


@pytest.mark.parametrize(
    ("name", "rtype", "value"),
    [
        ("_dmarc", "TXT", "v=DMARC1; p=none"),
        ("sel._domainkey", "TXT", "v=DKIM1; k=rsa; p=" + "A" * 3900),
        ("_acme-challenge", "TXT", "token"),
        ("autodiscover", "CNAME", "sel._domainkey.mail.example.net."),
    ],
)
def test_underscore_names_and_long_txt_are_accepted(
    name: str, rtype: str, value: str, tools: dict[str, Any], api: FakeAPI
) -> None:
    out = tools["noderings_upsert_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": name, "type": rtype, "values": [value], "confirm": True}
    )
    assert '"replaced":false' in out
    (r,) = api.find("PUT", f"/v1/dns/zones/{ZONE_ID}/records")
    assert r.body["record"] == {"name": name, "type": rtype, "ttl": 300, "rdata": [value]}


def test_create_vm_names_the_missing_id(tools: dict[str, Any], api: FakeAPI) -> None:
    api.on("POST", "/v1/virtual-machines", {"code": 5, "message": "ssh key not found"}, 404)
    out = tools["noderings_create_virtual_machine"].invoke(
        {
            "hostname": "web-2",
            "plan_id": PLAN_ID,
            "region_id": REGION_ID,
            "distro": "DISTRO_UBUNTU_24_04",
            "ssh_key_ids": [KEY_ID],
            "confirm": True,
        }
    )
    assert out.startswith("NodeRings error: Not found: one of the SSH keys, the region or the cloud-init id.")
    assert "plan" not in out.split(".")[0].replace("cloud-init", "")
