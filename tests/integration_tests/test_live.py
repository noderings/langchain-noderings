"""End-to-end calls against the real API.

Read every read tool once; create and delete an SSH key and a throwaway DNS
zone. With NODERINGS_TEST_BILLED=1 (plus NODERINGS_TEST_PLAN_ID and
NODERINGS_TEST_REGION_ID) also create, snapshot, stop and delete a virtual
machine, which is billed for the minutes it exists. Everything created is
deleted in a ``finally`` block.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from typing import Any

import pytest

from langchain_noderings import NodeRingsToolkit

pytestmark = pytest.mark.live


def _tools(**kw: Any) -> dict[str, Any]:
    return {t.name: t for t in NodeRingsToolkit(**kw).get_tools()}


def _ok(out: str) -> dict[str, Any]:
    assert not out.startswith(("NodeRings error", "Refused")), out
    return json.loads(out)  # type: ignore[no-any-return]


def _public_key() -> str:
    # A random ed25519-shaped public key: valid wire format, no private key exists anywhere.
    blob = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20" + secrets.token_bytes(32)
    return "ssh-ed25519 " + base64.b64encode(blob).decode() + " langchain-noderings-live-test"


def test_read_tools() -> None:
    t = _tools()
    plans = _ok(t["noderings_search_plans"].invoke({"query": "2 vcpu", "limit": 3}))
    if plans["plans"]:
        p = plans["plans"][0]
        plan = _ok(t["noderings_get_plan"].invoke({"plan_id": p["plan_id"]}))
        assert plan["plan_id"] == p["plan_id"]
        _ok(
            t["noderings_compare_providers"].invoke(
                {"plan_code": p["plan_code"], "country": p["country"], "city": p["city"], "sort": "cheapest"}
            )
        )
    _ok(t["noderings_list_locations"].invoke({}))
    distros = _ok(t["noderings_list_distros"].invoke({}))
    assert any(d["distro"].startswith("DISTRO_") for d in distros["distros"])
    _ok(t["noderings_list_ssh_keys"].invoke({}))
    _ok(t["noderings_get_account"].invoke({}))
    vms = _ok(t["noderings_list_virtual_machines"].invoke({"limit": 5}))
    if vms["virtual_machines"]:
        vm_id = vms["virtual_machines"][0]["id"]
        _ok(t["noderings_get_virtual_machine"].invoke({"vm_id": vm_id}))
        _ok(t["noderings_list_snapshots"].invoke({"vm_id": vm_id}))
    zones = _ok(t["noderings_list_dns_zones"].invoke({}))
    if zones["dns_zones"]:
        _ok(t["noderings_list_dns_records"].invoke({"zone_id": zones["dns_zones"][0]["id"]}))


@pytest.mark.skipif(not os.environ.get("NODERINGS_TEST_DOMAINS"), reason="set NODERINGS_TEST_DOMAINS=1")
def test_domain_read_tools() -> None:
    t = _tools()
    found = _ok(t["noderings_search_domains"].invoke({"keywords": ["langchain noderings live test"]}))
    assert "domains" in found
    _ok(t["noderings_list_tld_prices"].invoke({"featured_only": True}))
    domains = _ok(t["noderings_list_domains"].invoke({}))
    if domains["domains"]:
        name = domains["domains"][0]["name"]
        _ok(t["noderings_get_domain"].invoke({"name": name}))
        _ok(t["noderings_list_domain_events"].invoke({"name": name}))
    _ok(t["noderings_list_domain_contacts"].invoke({}))


async def test_read_tools_async() -> None:
    t = _tools()
    _ok(await t["noderings_list_distros"].ainvoke({}))
    _ok(await t["noderings_get_account"].ainvoke({}))


def test_ssh_key_round_trip() -> None:
    t = _tools(mode="read_write", allow_destructive=True)
    name = f"lc-noderings-{secrets.token_hex(4)}"
    key_id = None
    try:
        out = _ok(t["noderings_create_ssh_key"].invoke({"name": name, "public_key": _public_key(), "confirm": True}))
        key_id = out["ssh_key"]["id"]
        listed = _ok(t["noderings_list_ssh_keys"].invoke({}))
        assert key_id in {k["id"] for k in listed["ssh_keys"]} or listed["truncated"]
    finally:
        if key_id:
            _ok(t["noderings_delete_ssh_key"].invoke({"ssh_key_id": key_id, "confirm": True}))


def test_dns_zone_and_record_round_trip() -> None:
    from noderings import NodeRings

    t = _tools(mode="read_write", allow_destructive=True)
    name = f"langchain-noderings-{secrets.token_hex(4)}.com"
    zone_id = None
    try:
        zone = _ok(t["noderings_create_dns_zone"].invoke({"name": name, "confirm": True}))["dns_zone"]
        zone_id = zone["id"]
        rec = {"zone_id": zone_id, "name": "www", "type": "A", "values": ["203.0.113.10"], "ttl": 300, "confirm": True}
        out = _ok(t["noderings_upsert_dns_record"].invoke(rec))
        assert out["replaced"] is False
        # The same name and type again is refused without allow_overwrite...
        refused = t["noderings_upsert_dns_record"].invoke({**rec, "values": ["203.0.113.11"]})
        assert "already exists" in refused
        # The full hostname names the same record (the API stores it relative to the zone).
        refused = t["noderings_upsert_dns_record"].invoke({**rec, "name": f"www.{name}.", "values": ["203.0.113.11"]})
        assert "already exists" in refused
        # Creating the zone again says it exists rather than "try again".
        dup = t["noderings_create_dns_zone"].invoke({"name": name, "confirm": True})
        assert "Already exists" in dup
        # ...and replaces the record with it.
        out = _ok(t["noderings_upsert_dns_record"].invoke({**rec, "values": ["203.0.113.11"], "allow_overwrite": True}))
        assert out["replaced"] is True
        listed = _ok(t["noderings_list_dns_records"].invoke({"zone_id": zone_id, "name": "www", "type": "A"}))
        assert [r["values"] for r in listed["records"] if r["name"] == "www"] == [["203.0.113.11"]]
        for rtype, values in [
            ("AAAA", ["2001:db8::10"]),
            ("TXT", ["hello", "v=DKIM1; k=rsa; p=" + "M" * 392]),
            ("MX", ["10 mail.example.com"]),
            ("CNAME", ["www.example.com"]),
        ]:
            label = "alias" if rtype == "CNAME" else "rec"
            _ok(t["noderings_upsert_dns_record"].invoke({**rec, "name": label, "type": rtype, "values": values}))
        _ok(
            t["noderings_upsert_dns_record"].invoke(
                {**rec, "name": "_dmarc", "type": "TXT", "values": ["v=DMARC1; p=none"]}
            )
        )
        _ok(t["noderings_delete_dns_record"].invoke({"zone_id": zone_id, "name": "www", "type": "A", "confirm": True}))
    finally:
        if zone_id:
            # The toolkit has no delete-zone tool; clean up with the SDK.
            with NodeRings() as c:
                c.dns_zone.delete_dns_zone(zone_id)


@pytest.mark.skipif(not os.environ.get("NODERINGS_TEST_BILLED"), reason="set NODERINGS_TEST_BILLED=1 to create a VM")
def test_virtual_machine_lifecycle() -> None:
    plan_id = os.environ["NODERINGS_TEST_PLAN_ID"]
    region_id = os.environ["NODERINGS_TEST_REGION_ID"]
    t = _tools(mode="read_write", allow_destructive=True, vm_tag_scope="lc-live-test")
    key_id = vm_id = None
    hostname = f"lc-live-{secrets.token_hex(3)}"
    try:
        key_id = _ok(
            t["noderings_create_ssh_key"].invoke({"name": hostname, "public_key": _public_key(), "confirm": True})
        )["ssh_key"]["id"]
        out = _ok(
            t["noderings_create_virtual_machine"].invoke(
                {
                    "hostname": hostname,
                    "plan_id": plan_id,
                    "region_id": region_id,
                    "distro": "DISTRO_UBUNTU_24_04",
                    "ssh_key_ids": [key_id],
                    "wait": True,
                    "confirm": True,
                }
            )
        )
        vm_id = out["virtual_machine"]["id"]
        assert out["cost"]["price"]
        assert "lc-live-test" in out["virtual_machine"]["tags"]
        assert out["virtual_machine"]["status"] == "started"
        _ok(t["noderings_create_snapshot"].invoke({"vm_id": vm_id, "description": "live test", "confirm": True}))
        _ok(t["noderings_power_virtual_machine"].invoke({"vm_id": vm_id, "action": "stop", "confirm": True}))
    finally:
        if vm_id:
            _ok(
                t["noderings_delete_virtual_machine"].invoke(
                    {"vm_id": vm_id, "confirm": True, "confirm_hostname": hostname}
                )
            )
        if key_id:
            _ok(t["noderings_delete_ssh_key"].invoke({"ssh_key_id": key_id, "confirm": True}))
