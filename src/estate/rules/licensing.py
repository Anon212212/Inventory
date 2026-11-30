"""Licensing optimisation rules - where the money is."""

from __future__ import annotations

from .. import catalog
from ..findings import Finding
from . import Context
from .util import days_since, money


def _price(ctx: Context, part: str) -> float | None:
    return ctx.prices.get(part)


def _user_parts(ctx: Context, user: dict) -> list[str]:
    skus = ctx.sku_by_id
    return [skus[s]["part_number"] for s in user.get("sku_ids", []) if s in skus]


def _paid_parts(ctx: Context, user: dict) -> list[str]:
    return [p for p in _user_parts(ctx, user) if not catalog.is_free_sku(p)]


def _cost_of(ctx: Context, parts: list[str]) -> float:
    return sum(_price(ctx, p) or 0 for p in parts)


def unassigned_licences(ctx: Context) -> list[Finding]:
    items, saving = [], 0.0
    for s in ctx.snapshot.get("skus", []):
        if catalog.is_free_sku(s["part_number"]) or s.get("capability_status") not in (None, "Enabled", "Warning"):
            continue
        spare = int(s["enabled"]) - int(s["consumed"])
        if spare <= 0:
            continue
        price = _price(ctx, s["part_number"])
        cost = spare * price if price is not None else None
        saving += cost or 0
        items.append({"licence": s["name"], "part_number": s["part_number"], "purchased": s["enabled"],
                      "assigned": s["consumed"], "unassigned": spare, "unit_price": price, "monthly_cost": cost})
    if not items:
        return []
    total = sum(i["unassigned"] for i in items)
    return [Finding(
        id="LIC-001", area="Licensing", title="Purchased licences not assigned to anyone",
        severity="high" if saving > 500 else "medium",
        summary=f"{total} paid licences across {len(items)} products are purchased but unassigned, "
                f"costing ~{money(saving, ctx.currency)}/month.",
        recommendation="Reduce quantities at next renewal/anniversary (or reassign to joiners before buying more). "
                       "Check CSP vs EA terms for when reductions are allowed.",
        horizon="Now", effort="Low", affected=total, monthly_saving=round(saving, 2),
        opportunity="Licence optimisation / CSP transition",
        items=sorted(items, key=lambda i: -(i["monthly_cost"] or 0)),
    )]


def disabled_licensed_users(ctx: Context) -> list[Finding]:
    items = []
    for u in ctx.snapshot.get("users", []):
        parts = _paid_parts(ctx, u)
        if u["enabled"] or not parts:
            continue
        items.append({"user": u["upn"], "display_name": u["display_name"], "licences": ", ".join(map(catalog.sku_name, parts)),
                      "last_sign_in": u.get("last_sign_in"), "monthly_cost": _cost_of(ctx, parts)})
    if not items:
        return []
    saving = sum(i["monthly_cost"] for i in items)
    return [Finding(
        id="LIC-002", area="Licensing", title="Disabled accounts still holding paid licences",
        severity="high" if saving > 300 else "medium",
        summary=f"{len(items)} blocked/disabled accounts still consume licences (~{money(saving, ctx.currency)}/month).",
        recommendation="Remove licences from leavers (convert mailboxes to shared or inactive mailboxes if retention is needed) "
                       "and fix the leaver process so licence removal is automatic (group-based licensing / lifecycle workflows).",
        horizon="Now", effort="Low", affected=len(items), monthly_saving=round(saving, 2),
        opportunity="Identity lifecycle automation", items=items,
    )]


def inactive_licensed_users(ctx: Context) -> list[Finding]:
    if not ctx.snapshot.get("sign_in_data"):
        return []
    items = []
    for u in ctx.snapshot.get("users", []):
        parts = _paid_parts(ctx, u)
        if not u["enabled"] or not parts or u["user_type"] != "Member":
            continue
        age = days_since(u.get("created"), ctx.now)
        idle = days_since(u.get("last_sign_in"), ctx.now)
        if idle is None:
            if age is not None and age < 30:
                continue  # new starter
            status = "Never signed in"
        elif idle >= ctx.inactive_days:
            status = f"Inactive {idle} days"
        else:
            continue
        items.append({"user": u["upn"], "display_name": u["display_name"], "status": status,
                      "last_sign_in": u.get("last_sign_in"), "created": u.get("created"),
                      "licences": ", ".join(map(catalog.sku_name, parts)), "monthly_cost": _cost_of(ctx, parts)})
    if not items:
        return []
    saving = sum(i["monthly_cost"] for i in items)
    never = sum(1 for i in items if i["status"] == "Never signed in")
    return [Finding(
        id="LIC-003", area="Licensing", title=f"Enabled, licensed users with no sign-in for {ctx.inactive_days}+ days",
        severity="high" if saving > 500 else "medium",
        summary=f"{len(items)} licensed accounts appear unused ({never} have never signed in), "
                f"~{money(saving, ctx.currency)}/month. These are also an attack surface.",
        recommendation="Validate with HR/line managers, then disable and reclaim licences. Introduce access reviews "
                       "for inactive accounts.",
        horizon="Now", effort="Low", affected=len(items), monthly_saving=round(saving, 2),
        opportunity="Licence optimisation / Entra ID Governance", items=items,
    )]


def overlapping_licences(ctx: Context) -> list[Finding]:
    items = []
    for u in ctx.snapshot.get("users", []):
        parts = set(_paid_parts(ctx, u))
        if len(parts) < 2 or not u["enabled"]:  # disabled users are covered by LIC-002
            continue
        redundant: list[str] = []
        suites = sorted((p for p in parts if p in catalog.BASE_SUITES), key=lambda p: -(_price(ctx, p) or 0))
        redundant.extend(suites[1:])  # keep the most capable suite
        for addon, covered_by in catalog.ADDON_COVERED_BY.items():
            if addon in parts and addon not in redundant and parts & covered_by - {addon}:
                redundant.append(addon)
        if redundant:
            items.append({"user": u["upn"], "display_name": u["display_name"],
                          "licences": ", ".join(sorted(map(catalog.sku_name, parts))),
                          "redundant": ", ".join(map(catalog.sku_name, redundant)),
                          "monthly_cost": _cost_of(ctx, redundant)})
    if not items:
        return []
    saving = sum(i["monthly_cost"] for i in items)
    return [Finding(
        id="LIC-004", area="Licensing", title="Users with overlapping / duplicate licences",
        severity="medium",
        summary=f"{len(items)} users hold licences whose features are already included in another licence they have "
                f"(~{money(saving, ctx.currency)}/month).",
        recommendation="Remove the redundant add-ons/suites (check for service plans deliberately disabled first) and move "
                       "to group-based licensing to stop it recurring.",
        horizon="Now", effort="Low", affected=len(items), monthly_saving=round(saving, 2),
        opportunity="Licence optimisation", items=items,
    )]


def expiring_subscriptions(ctx: Context) -> list[Finding]:
    items = [{"licence": s["name"], "status": s.get("capability_status"), "in_warning": s.get("warning", 0),
              "suspended": s.get("suspended", 0), "assigned": s["consumed"]}
             for s in ctx.snapshot.get("skus", [])
             if not catalog.is_free_sku(s["part_number"]) and (s.get("warning") or s.get("suspended")
                                                                or s.get("capability_status") in ("Warning", "Suspended"))]
    if not items:
        return []
    return [Finding(
        id="LIC-005", area="Licensing", title="Subscriptions expired or in grace period",
        severity="high",
        summary=f"{len(items)} subscriptions are in warning/suspended state - users may lose service.",
        recommendation="Confirm renewal intent; use the renewal as the moment to right-size and consolidate licensing.",
        horizon="Now", effort="Low", affected=sum(int(i["assigned"]) for i in items),
        opportunity="Renewal / CSP transition", items=items,
    )]


RULES = [unassigned_licences, disabled_licensed_users, inactive_licensed_users, overlapping_licences, expiring_subscriptions]
