"""Marketplace tools: search plans, plan details, locations, provider comparison."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from noderings import models as m
from pydantic import BaseModel, Field

from .. import _format as f
from .base import UUID_PATTERN, Api, NodeRingsBaseTool

_BILLING = {"subscription": "BILLING_TYPE_SUBSCRIPTION", "usage": "BILLING_TYPE_USAGE"}
_SORT = {
    "cheapest": "PROVIDER_PLAN_PRICE_SORT_LEAST_EXPENSIVE_FIRST",
    "most_expensive": "PROVIDER_PLAN_PRICE_SORT_MOST_EXPENSIVE_FIRST",
}


class SearchPlansInput(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=200,
        description="Short natural-language query, for example '2 vcpu 4 GB in Amsterdam' or 'cheapest 1 vcpu in Ashburn'.",
    )
    billing_type: Literal["subscription", "usage"] | None = Field(
        default=None, description="Only monthly subscription plans or only hourly usage-billed plans."
    )
    limit: int = Field(default=10, ge=1, le=50, description="Most plans to return (1-50).")


def _matches(p: dict[str, Any], q: m.MarketplaceSearchParsedQuery) -> bool:
    """Whether a formatted search result satisfies the filters the API parsed from the query."""

    def same(have: Any, want: str | None) -> bool:
        return not want or str(have or "").casefold() == want.casefold()

    return (
        same(p.get("city"), q.filter_city)
        and same(p.get("country"), q.filter_country)
        and same(p.get("plan_code"), q.filter_plan_code)
        and (p.get("vcpus") or 0) >= (q.min_vcpus or 0)
        and (p.get("ram_gb") or 0) >= (q.min_ram_gb or 0)
        and (p.get("disk_gb") or 0) >= (q.min_disk_gb or 0)
    )


class NodeRingsSearchPlansTool(NodeRingsBaseTool):
    name: str = "noderings_search_plans"
    description: str = (
        "Search the NodeRings marketplace for virtual machine (Compute Instance) plans with a short "
        "natural-language query, for example '2 vcpu 4 GB in Frankfurt' or 'cheapest 1 vcpu in Ashburn'. "
        "Returns plan_id, region_id, provider, city, country, vCPUs, RAM GB, disk GB, billing type and listed "
        "price. Use plan_id and region_id with noderings_create_virtual_machine. Never invent prices or plans; "
        "only quote what this tool returns."
    )
    args_schema: type[BaseModel] = SearchPlansInput

    async def _invoke(self, api: Api, a: SearchPlansInput) -> str:
        limit = min(a.limit, self.policy.max_list_items)
        r = await api.call(
            lambda c: c.marketplace.search_marketplace(
                query=a.query.strip(),
                page=0,
                page_size=limit,
                filter_billing_type=_BILLING[a.billing_type] if a.billing_type else None,
            )
        )
        out = f.capped((f.search_result(x) for x in r.results), "plans", limit, r.total_count)
        q = r.parsed_query
        if q is not None:
            # When nothing matches, the API drops the parsed filters and returns other plans without saying so.
            missed = [p for p in out["plans"] if not _matches(p, q)]
            for p in missed:
                p["matches_query"] = False
            if missed:
                out["note"] = (
                    "No plan matched every part of the query (see understood_as). Plans with matches_query=false "
                    "are other plans, not what was asked for: say so to the user instead of offering them as a match."
                )
            if a.billing_type is None and (missed or not out["plans"]):
                out["hint"] = (
                    "Only hourly (usage) plans were searched. Monthly plans may match: call again with "
                    "billing_type='subscription'."
                    if r.applied_billing_type == _BILLING["usage"]
                    else "Try billing_type='usage' or billing_type='subscription', or a shorter query."
                )
            out["understood_as"] = {
                "min_vcpus": q.min_vcpus or None,
                "min_ram_gb": q.min_ram_gb or None,
                "min_disk_gb": q.min_disk_gb or None,
                "city": q.filter_city,
                "country": q.filter_country,
                "plan_code": q.filter_plan_code,
                "billing_type": f.enum_word(r.applied_billing_type or q.filter_billing_type),
            }
        return self.out(out)


class GetPlanInput(BaseModel):
    plan_id: str = Field(pattern=UUID_PATTERN, description="plan_id from noderings_search_plans.")


class NodeRingsGetPlanTool(NodeRingsBaseTool):
    name: str = "noderings_get_plan"
    description: str = (
        "Get one marketplace plan by plan_id: specs, prices, provider rating and every region_id it can be deployed in."
    )
    args_schema: type[BaseModel] = GetPlanInput
    resource: ClassVar[tuple[str, str] | None] = ("plan", "plan_id")

    async def _invoke(self, api: Api, a: GetPlanInput) -> str:
        p = await api.call(lambda c: c.marketplace.get_marketplace_plan(a.plan_id))
        return self.out(f.plan(p))


class NoInput(BaseModel):
    """This tool takes no arguments."""


class NodeRingsListLocationsTool(NodeRingsBaseTool):
    name: str = "noderings_list_locations"
    description: str = (
        "List the cities and countries where virtual machine plans are sold on NodeRings. Use a city or country "
        "in a noderings_search_plans query."
    )
    args_schema: type[BaseModel] = NoInput

    async def _invoke(self, api: Api, a: NoInput) -> str:
        r = await api.call(lambda c: c.marketplace.list_available_regions(filter_asset_type="ASSET_TYPE_VM"))
        rows = [{"city": x.city, "country": x.country} for x in r.regions]
        return self.out(f.capped(rows, "locations", self.policy.max_list_items))


class CompareProvidersInput(BaseModel):
    plan_code: str = Field(
        min_length=1, max_length=100, description="plan_code from noderings_search_plans or noderings_get_plan."
    )
    country: str = Field(
        min_length=1, max_length=100, description="Country name as returned by the search, e.g. 'Netherlands'."
    )
    city: str = Field(
        min_length=1, max_length=100, description="City name as returned by the search, e.g. 'Amsterdam'."
    )
    sort: Literal["cheapest", "most_expensive"] | None = Field(default=None, description="Order by price.")
    ipv6_only: bool = Field(default=False, description="Only providers that offer IPv6 in this city.")
    limit: int = Field(default=10, ge=1, le=50, description="Most providers to return (1-50).")


class NodeRingsCompareProvidersTool(NodeRingsBaseTool):
    name: str = "noderings_compare_providers"
    description: str = (
        "Compare the providers that sell one plan code in one city, with prices, ratings, IPv6 availability and "
        "capacity. plan_code, country and city come from noderings_search_plans or noderings_get_plan results."
    )
    args_schema: type[BaseModel] = CompareProvidersInput

    async def _invoke(self, api: Api, a: CompareProvidersInput) -> str:
        limit = min(a.limit, self.policy.max_list_items)
        kw: dict[str, Any] = {
            "page": 0,
            "page_size": limit,
            "filter_plan_code": a.plan_code.strip(),
            "filter_country": a.country.strip(),
            "filter_city": a.city.strip(),
        }
        if a.sort:
            kw["plan_price_sort"] = _SORT[a.sort]
        if a.ipv6_only:
            kw["filter_ipv6_available_only"] = True
        r = await api.call(lambda c: c.marketplace.list_providers(**kw))
        return self.out(f.capped((f.provider(p) for p in r.providers), "providers", limit, r.total_count))
