"""Safety layers: tool selection, confirm, hostname, tag scope, dry run, key and overwrite checks."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from conftest import (
    KEY_ID,
    ORDER_ID,
    OTHER_REGION,
    PLAN_ID,
    PUBLIC_KEY,
    REGION_ID,
    TERMS,
    VM2_ID,
    VM_ID,
    ZONE_ID,
    FakeAPI,
)

from langchain_noderings import TOOL_NAMES, NodeRingsToolkit

READ = {
    "noderings_search_plans",
    "noderings_get_plan",
    "noderings_list_locations",
    "noderings_compare_providers",
    "noderings_list_distros",
    "noderings_list_ssh_keys",
    "noderings_list_virtual_machines",
    "noderings_get_virtual_machine",
    "noderings_list_snapshots",
    "noderings_list_dns_zones",
    "noderings_list_dns_records",
    "noderings_get_account",
    "noderings_search_domains",
    "noderings_check_domains",
    "noderings_list_tld_prices",
    "noderings_list_domains",
    "noderings_get_domain",
    "noderings_list_domain_events",
    "noderings_list_domain_contacts",
    "noderings_get_domain_order",
}
DESTRUCTIVE = {
    "noderings_delete_virtual_machine",
    "noderings_reinstall_virtual_machine",
    "noderings_delete_dns_record",
    "noderings_delete_ssh_key",
}
WRITE = set(TOOL_NAMES) - READ - DESTRUCTIVE

VM_ARGS = {
    "hostname": "web-2",
    "plan_id": PLAN_ID,
    "region_id": REGION_ID,
    "distro": "DISTRO_UBUNTU_24_04",
    "ssh_key_ids": [KEY_ID],
}

# Arguments for each write tool, without confirm.
WRITE_ARGS: dict[str, dict[str, Any]] = {
    "noderings_create_ssh_key": {"name": "laptop", "public_key": PUBLIC_KEY},
    "noderings_create_virtual_machine": VM_ARGS,
    "noderings_power_virtual_machine": {"vm_id": VM_ID, "action": "stop"},
    "noderings_tag_virtual_machine": {"vm_id": VM_ID, "add": ["x"]},
    "noderings_create_snapshot": {"vm_id": VM_ID},
    "noderings_create_dns_zone": {"name": "example.org"},
    "noderings_upsert_dns_record": {"zone_id": ZONE_ID, "name": "api", "type": "A", "values": ["203.0.113.30"]},
    "noderings_reinstall_virtual_machine": {
        "vm_id": VM_ID,
        "distro": "DISTRO_DEBIAN_12",
        "ssh_key_ids": [KEY_ID],
        "confirm_hostname": "web-1",
    },
    "noderings_delete_virtual_machine": {"vm_id": VM_ID, "confirm_hostname": "web-1"},
    "noderings_delete_dns_record": {"zone_id": ZONE_ID, "name": "www", "type": "A"},
    "noderings_delete_ssh_key": {"ssh_key_id": KEY_ID},
    "noderings_create_domain_order": {"names": ["example.org"]},
    "noderings_renew_domain": {"name": "example.com", "years": 2},
    "noderings_checkout_domain_order": {
        "order_id": ORDER_ID,
        "accept_terms_version": TERMS,
        "mit_consent": True,
        "expected_total": "12.66",
    },
    "noderings_set_domain_nameservers": {"name": "example.com", "nameservers": ["ns1.example.net", "ns2.example.net"]},
    "noderings_set_domain_auto_renew": {"name": "example.com", "auto_renew": True, "mit_consent": True},
    "noderings_set_domain_transfer_lock": {"name": "example.com", "locked": True},
    "noderings_set_domain_dnssec": {"name": "example.com", "mode": "managed"},
}


def names(tk: NodeRingsToolkit) -> set[str]:
    return {t.name for t in tk.get_tools()}


# --- 1-3: tool selection -----------------------------------------------------------


def test_read_only_by_default() -> None:
    tk = NodeRingsToolkit()
    assert names(tk) == READ
    assert tk.write_tool_names() == set()
    assert tk.destructive_tool_names() == set()


def test_read_write_hides_destructive_without_opt_in() -> None:
    tk = NodeRingsToolkit(mode="read_write")
    assert names(tk) == READ | WRITE
    assert tk.write_tool_names() == WRITE
    assert tk.destructive_tool_names() == set()


def test_destructive_needs_read_write_too() -> None:
    assert names(NodeRingsToolkit(allow_destructive=True)) == READ
    tk = NodeRingsToolkit(mode="read_write", allow_destructive=True)
    assert names(tk) == set(TOOL_NAMES)
    assert tk.destructive_tool_names() == DESTRUCTIVE
    assert tk.write_tool_names() == WRITE | DESTRUCTIVE


def test_include_and_exclude() -> None:
    tk = NodeRingsToolkit(include=["noderings_search_plans", "noderings_get_plan"])
    assert names(tk) == {"noderings_search_plans", "noderings_get_plan"}
    tk = NodeRingsToolkit(mode="read_write", exclude=["noderings_create_virtual_machine"])
    assert "noderings_create_virtual_machine" not in names(tk)
    assert "noderings_create_virtual_machine" not in tk.write_tool_names()


@pytest.mark.parametrize("field", ["include", "exclude"])
def test_unknown_tool_names_raise(field: str) -> None:
    with pytest.raises(ValueError, match="noderings_serch_plans"):
        NodeRingsToolkit(**{field: ["noderings_serch_plans"]})


def test_include_of_a_tool_the_mode_hides_raises() -> None:
    with pytest.raises(ValueError, match="mode='read_write'"):
        NodeRingsToolkit(include=["noderings_create_virtual_machine"])
    with pytest.raises(ValueError, match="allow_destructive"):
        NodeRingsToolkit(mode="read_write", include=["noderings_delete_virtual_machine"])


def test_invalid_tag_scope_raises() -> None:
    with pytest.raises(ValueError):
        NodeRingsToolkit(vm_tag_scope="has space")


# --- 4: confirm and confirm_hostname ----------------------------------------------------


@pytest.mark.parametrize("name", sorted(WRITE_ARGS))
@pytest.mark.parametrize("confirm", [False, None])
def test_without_confirm_no_request_is_made(
    name: str, confirm: bool | None, tools: dict[str, Any], api: FakeAPI
) -> None:
    args = dict(WRITE_ARGS[name])
    if confirm is not None:
        args["confirm"] = confirm
    out = tools[name].invoke(args)
    if confirm is None:
        assert "confirm" in out and "Field required" in out
    else:
        assert out.startswith("Refused, nothing was changed: confirm is not true")
    assert api.requests == []
    aout = asyncio.run(tools[name].ainvoke(args))
    assert aout == out
    assert api.requests == []


def test_every_write_tool_requires_confirm() -> None:
    from langchain_noderings.tools import ALL_TOOLS, tool_name

    for cls in ALL_TOOLS:
        fields = cls.model_fields["args_schema"].default.model_fields
        if tool_name(cls) in WRITE | DESTRUCTIVE:
            assert fields["confirm"].is_required(), tool_name(cls)
        else:
            assert "confirm" not in fields


@pytest.mark.parametrize("name", ["noderings_delete_virtual_machine", "noderings_reinstall_virtual_machine"])
def test_wrong_hostname_makes_no_write(name: str, tools: dict[str, Any], api: FakeAPI) -> None:
    args = {**WRITE_ARGS[name], "confirm": True, "confirm_hostname": "db-1"}
    out = tools[name].invoke(args)
    assert "confirm_hostname does not match" in out
    assert api.writes() == []
    assert [r.method for r in api.requests] == ["GET"]  # only read the VM


def test_hostname_is_required_for_delete(tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_delete_virtual_machine"].invoke({"vm_id": VM_ID, "confirm": True})
    assert "confirm_hostname" in out and "Field required" in out
    assert api.requests == []


# --- 5: tag scope -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "noderings_power_virtual_machine",
        "noderings_tag_virtual_machine",
        "noderings_create_snapshot",
        "noderings_reinstall_virtual_machine",
        "noderings_delete_virtual_machine",
    ],
)
def test_tag_scope_blocks_untagged_vms(name: str, make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(vm_tag_scope="agent-managed").get_tools()}
    args = {**WRITE_ARGS[name], "vm_id": VM2_ID, "confirm": True}
    if "confirm_hostname" in args:
        args["confirm_hostname"] = "db-1"
    out = tools[name].invoke(args)
    assert "only change virtual machines tagged 'agent-managed'" in out
    assert api.writes() == []
    # The tagged VM is allowed.
    args = {**WRITE_ARGS[name], "vm_id": VM_ID, "confirm": True}
    out = tools[name].invoke(args)
    assert not out.startswith(("Refused", "NodeRings error")), out
    assert len(api.writes()) == 1


def test_tag_scope_tag_cannot_be_removed(make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(vm_tag_scope="agent-managed").get_tools()}
    out = tools["noderings_tag_virtual_machine"].invoke({"vm_id": VM_ID, "remove": ["agent-managed"], "confirm": True})
    assert "cannot be removed" in out
    assert api.requests == []


def test_tag_scope_is_added_on_create(make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(vm_tag_scope="agent-managed").get_tools()}
    out = json.loads(tools["noderings_create_virtual_machine"].invoke({**VM_ARGS, "tags": ["web"], "confirm": True}))
    (r,) = api.find("POST", "/v1/virtual-machines")
    assert r.body["tags"] == ["web", "agent-managed"]
    assert out["virtual_machine"]["tags"] == ["web", "agent-managed"]


def test_without_tag_scope_power_does_not_read_the_vm(tools: dict[str, Any], api: FakeAPI) -> None:
    tools["noderings_power_virtual_machine"].invoke({"vm_id": VM2_ID, "action": "start", "confirm": True})
    assert [repr(r) for r in api.requests] == [f"POST /v1/virtual-machines/{VM2_ID}:start"]


# --- 6: dry run ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(WRITE_ARGS))
def test_dry_run_makes_no_write(name: str, make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(dry_run=True, vm_tag_scope="agent-managed").get_tools()}
    out = json.loads(tools[name].invoke({**WRITE_ARGS[name], "confirm": True}))
    assert out["dry_run"] is True
    assert out["would_call"].split()[0] in {"POST", "PUT", "PATCH", "DELETE"}
    assert api.writes() == []


def test_dry_run_create_vm_shows_body_and_cost(make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(dry_run=True, vm_tag_scope="agent-managed").get_tools()}
    out = json.loads(tools["noderings_create_virtual_machine"].invoke({**VM_ARGS, "confirm": True}))
    assert out["would_call"] == "POST /v1/virtual-machines"
    assert out["body"]["tags"] == ["agent-managed"]
    assert out["cost"]["price"]["amount"] == "0.015"


def test_dry_run_still_checks_hostname(make_toolkit: Any, api: FakeAPI) -> None:
    tools = {t.name: t for t in make_toolkit(dry_run=True).get_tools()}
    out = tools["noderings_delete_virtual_machine"].invoke(
        {"vm_id": VM_ID, "confirm": True, "confirm_hostname": "nope"}
    )
    assert "confirm_hostname does not match" in out


def test_dry_run_ssh_key_does_not_echo_the_key(make_toolkit: Any) -> None:
    tools = {t.name: t for t in make_toolkit(dry_run=True).get_tools()}
    out = tools["noderings_create_ssh_key"].invoke({"name": "k", "public_key": PUBLIC_KEY, "confirm": True})
    assert PUBLIC_KEY not in out


# --- 8: no secrets -------------------------------------------------------------------------

PRIVATE = (
    "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
    "-----END OPENSSH PRIVATE KEY-----\n"
)


@pytest.mark.parametrize(
    "key",
    [PRIVATE, PRIVATE.replace("OPENSSH", "RSA"), "PuTTY-User-Key-File-3: ssh-ed25519\nEncryption: none"],
)
def test_private_keys_are_rejected_and_not_echoed(key: str, tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_create_ssh_key"].invoke({"name": "k", "public_key": key, "confirm": True})
    assert "PRIVATE key" in out
    assert "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUA" not in out
    assert "Encryption" not in out
    assert api.requests == []


@pytest.mark.parametrize("key", ["ssh-dss AAAAB3NzaC1kc3MAAACBAexample", "not a key at all, really"])
def test_other_key_types_are_rejected(key: str, tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_create_ssh_key"].invoke({"name": "k", "public_key": key, "confirm": True})
    assert "must start with" in out
    assert api.requests == []


def test_no_tool_accepts_passwords_or_user_data() -> None:
    from langchain_noderings.tools import ALL_TOOLS

    for cls in ALL_TOOLS:
        fields = set(cls.model_fields["args_schema"].default.model_fields)
        assert not fields & {"password", "user_data", "private_key", "root_password"}


# --- DNS overwrite and other input checks ----------------------------------------------------


def test_existing_record_is_not_overwritten(tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_upsert_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": "www", "type": "A", "values": ["203.0.113.21"], "confirm": True}
    )
    assert "already exists" in out and "allow_overwrite=true" in out
    assert "203.0.113.20" in out
    assert api.writes() == []


def test_system_records_are_refused(tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_delete_dns_record"].invoke({"zone_id": ZONE_ID, "name": "@", "type": "NS", "confirm": True})
    assert "managed by NodeRings" in out
    out = tools["noderings_delete_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": "nope", "type": "A", "confirm": True}
    )
    assert "no A record named 'nope'" in out
    assert api.writes() == []


@pytest.mark.parametrize(
    ("rtype", "value"),
    [
        ("A", "2001:db8::1"),
        ("AAAA", "203.0.113.1"),
        ("CNAME", "bad host"),
        ("MX", "mx.example.com"),
        ("TXT", "x" * 4001),
        ("A", " "),
    ],
)
def test_record_values_must_fit_the_type(rtype: str, value: str, tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_upsert_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": "x", "type": rtype, "values": [value], "confirm": True}
    )
    assert out.startswith("NodeRings error: invalid arguments")
    assert api.requests == []


def test_record_type_limited_and_ttl_range(tools: dict[str, Any], api: FakeAPI) -> None:
    t = tools["noderings_upsert_dns_record"]
    base = {"zone_id": ZONE_ID, "name": "x", "values": ["203.0.113.1"], "confirm": True}
    assert "invalid arguments" in t.invoke({**base, "type": "NS"})
    assert "invalid arguments" in t.invoke({**base, "type": "A", "ttl": 29})
    assert "invalid arguments" in t.invoke({**base, "type": "CNAME", "values": ["a.example.com", "b.example.com"]})
    assert "invalid arguments" in t.invoke({**base, "type": "A", "name": "bad name"})
    assert api.requests == []


@pytest.mark.parametrize("zone", ["localhost", "203.0.113.1", "-bad.com", "a..com", "exa mple.com", "_bad.com"])
def test_zone_names_are_apex_domains(zone: str, tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_create_dns_zone"].invoke({"name": zone, "confirm": True})
    assert "invalid arguments" in out
    assert api.requests == []


def test_idn_zone_names_are_punycoded(tools: dict[str, Any], api: FakeAPI) -> None:
    tools["noderings_create_dns_zone"].invoke({"name": "bücher.example", "confirm": True})
    (r,) = api.find("POST", "/v1/dns/zones")
    assert r.body == {"name": "xn--bcher-kva.example"}


def test_create_vm_region_must_belong_to_plan(tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_create_virtual_machine"].invoke({**VM_ARGS, "region_id": OTHER_REGION, "confirm": True})
    assert "region_id is not a region of this plan" in out
    assert api.writes() == []


@pytest.mark.parametrize(
    "patch",
    [
        {"hostname": "-bad"},
        {"hostname": "a" * 64},
        {"hostname": "under_score"},
        {"distro": "ubuntu"},
        {"ssh_key_ids": []},
        {"ssh_key_ids": ["laptop"]},
        {"plan_id": "plan-1"},
        {"tags": ["has space"]},
    ],
)
def test_create_vm_input_validation(patch: dict[str, Any], tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_create_virtual_machine"].invoke({**VM_ARGS, **patch, "confirm": True})
    assert out.startswith("NodeRings error: invalid arguments"), out
    assert api.requests == []


def test_tag_needs_something_to_do(tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_tag_virtual_machine"].invoke({"vm_id": VM_ID, "confirm": True})
    assert "at least one tag" in out
    assert api.requests == []


@pytest.mark.parametrize("name", ["www.example.com", "WWW.Example.COM.", "www"])
def test_full_hostname_cannot_bypass_overwrite_check(name: str, tools: dict[str, Any], api: FakeAPI) -> None:
    out = tools["noderings_upsert_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": name, "type": "A", "values": ["203.0.113.99"], "confirm": True}
    )
    assert out.lower().startswith("refused, nothing was changed: a a record named 'www' already exists")
    assert api.writes() == []


def test_full_hostname_is_sent_relative(tools: dict[str, Any], api: FakeAPI) -> None:
    t = tools["noderings_upsert_dns_record"]
    t.invoke({"zone_id": ZONE_ID, "name": "api.example.com.", "type": "A", "values": ["203.0.113.5"], "confirm": True})
    t.invoke({"zone_id": ZONE_ID, "name": "example.com", "type": "AAAA", "values": ["2001:db8::5"], "confirm": True})
    t.invoke({"zone_id": ZONE_ID, "name": "a.b", "type": "A", "values": ["203.0.113.6"], "confirm": True})
    names = [r.body["record"]["name"] for r in api.find("PUT", f"/v1/dns/zones/{ZONE_ID}/records")]
    assert names == ["api", "@", "a.b"]
    out = tools["noderings_delete_dns_record"].invoke(
        {"zone_id": ZONE_ID, "name": "www.example.com", "type": "A", "confirm": True}
    )
    assert '"deleted"' in out
    (d,) = api.find("DELETE", f"/v1/dns/zones/{ZONE_ID}/records")
    assert d.params["name"] == "www"
