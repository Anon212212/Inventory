"""AI adoption & governance rules: Copilot usage/readiness and shadow AI."""

from __future__ import annotations

import re

from .. import catalog
from ..findings import Finding
from . import Context
from .util import days_since, money

_HASHED = re.compile(r"^[0-9A-F]{32}$", re.I)


def _copilot_sku_ids(ctx: Context) -> set[str]:
    return {s["sku_id"] for s in ctx.snapshot.get("skus", []) if catalog.is_copilot_sku(s["part_number"])}


def _usage(ctx: Context) -> list[dict] | None:
    return (ctx.snapshot.get("ai") or {}).get("copilot_usage")


def _usage_concealed(usage: list[dict]) -> bool:
    upns = [u["upn"] for u in usage if u.get("upn")]
    return bool(upns) and sum(1 for u in upns if "@" not in u or _HASHED.match(u)) > len(upns) / 2


def copilot_adoption(ctx: Context) -> list[Finding]:
    ids = _copilot_sku_ids(ctx)
    if not ids:
        return []
    licensed = [u for u in ctx.snapshot.get("users", []) if ids & set(u.get("sku_ids", [])) and u["enabled"]]
    usage = _usage(ctx)
    if not licensed or not usage or _usage_concealed(usage):
        return []
    last = {(u["upn"] or "").lower(): u.get("last_activity") for u in usage}
    price = ctx.prices.get("Microsoft_365_Copilot")
    idle = []
    for u in licensed:
        act = last.get((u["upn"] or "").lower())
        d = days_since(act, ctx.now)
        if d is None or d > 30:
            idle.append({"user": u["upn"], "display_name": u["display_name"], "department": u.get("department"),
                         "last_copilot_activity": act or "never"})
    if not idle:
        return []
    pct_active = 100 * (len(licensed) - len(idle)) / len(licensed)
    saving = len(idle) * price if price else None
    return [Finding(
        id="AI-001", area="AI", title=f"Copilot adoption {pct_active:.0f}% - {len(idle)} licences idle",
        severity="medium" if pct_active < 60 else "low",
        summary=f"{len(idle)} of {len(licensed)} Copilot-licensed users had no Copilot activity in the last 30 days "
                f"(~{money(saving, ctx.currency)}/month of unused licences).",
        recommendation="Run a Copilot adoption programme (champions, role-based prompt libraries, training) and reassign "
                       "idle licences to engaged users before buying more.",
        horizon="Next", effort="Medium", affected=len(idle), monthly_saving=saving,
        opportunity="Copilot adoption & change management", items=idle,
    )]


def copilot_readiness(ctx: Context) -> list[Finding]:
    """Size the Copilot opportunity and flag the prerequisites that block a safe rollout."""
    skus = ctx.sku_by_id
    copilot = _copilot_sku_ids(ctx)
    eligible = [u for u in ctx.snapshot.get("users", [])
                if u["enabled"] and u["user_type"] == "Member"
                and any(skus.get(s, {}).get("part_number") in catalog.COPILOT_ELIGIBLE for s in u.get("sku_ids", []))
                and not copilot & set(u.get("sku_ids", []))]
    if not eligible:
        return []
    blockers = []
    sec = ctx.snapshot.get("security") or {}
    ss = sec.get("secure_score")
    if ss and ss.get("max") and float(ss["current"]) / float(ss["max"]) < 0.5:
        blockers.append("Secure Score below 50% - fix identity/security baseline first")
    if (ctx.snapshot.get("ai") or {}).get("user_consent_allowed"):
        blockers.append("Users can consent to third-party apps - unmanaged AI tools can access data")
    blockers.append("Confirm oversharing controls (SharePoint/Teams permissions, sensitivity labels, Purview DLP) - "
                    "Copilot surfaces anything a user can already access")
    return [Finding(
        id="AI-002", area="AI", title=f"{len(eligible)} users eligible for Microsoft 365 Copilot",
        severity="info",
        summary=f"{len(eligible)} active users have a qualifying base licence but no Copilot licence. "
                f"Readiness items: {len(blockers)}.",
        recommendation="Run a Copilot readiness assessment (data oversharing, labelling, security baseline), then a "
                       "targeted pilot with measured use cases before broad rollout.",
        horizon="Later", effort="High", affected=len(eligible),
        opportunity="Copilot readiness assessment & pilot",
        items=[{"readiness_item": b} for b in blockers],
    )]


def shadow_ai(ctx: Context) -> list[Finding]:
    apps = (ctx.snapshot.get("ai") or {}).get("ai_apps") or []
    if not apps:
        return []
    users = sum(a["consented_users"] for a in apps)
    risky_scopes = {"Mail.Read", "Mail.ReadWrite", "Files.Read.All", "Files.ReadWrite.All", "Sites.Read.All",
                    "Calendars.Read", "Chat.Read", "OnlineMeetings.Read", "OnlineMeetingTranscript.Read.All"}
    items = []
    for a in sorted(apps, key=lambda x: -x["consented_users"]):
        data_scopes = sorted(set(a["scopes"]) & risky_scopes)
        items.append({"app": a["name"], "publisher": a.get("publisher"), "verified_publisher": a.get("verified_publisher"),
                      "users_consented": a["consented_users"], "admin_consented": a["admin_consented"],
                      "data_access_scopes": ", ".join(data_scopes) or "-", "all_scopes": ", ".join(a["scopes"])})
    sensitive = sum(1 for i in items if i["data_access_scopes"] != "-")
    return [Finding(
        id="AI-003", area="AI", title=f"{len(apps)} third-party AI apps connected to the tenant",
        severity="high" if sensitive else "medium",
        summary=f"{len(apps)} AI tools (e.g. {', '.join(i['app'] for i in items[:3])}) are connected via Entra ID, "
                f"with {users} user consents; {sensitive} can read mail, files, chats or meetings.",
        recommendation="Agree an AI acceptable-use policy, review and revoke unsanctioned apps, enable the admin consent "
                       "workflow, and offer a sanctioned alternative (e.g. Copilot Chat with enterprise data protection). "
                       "Use Defender for Cloud Apps to discover browser-based AI use not visible here.",
        horizon="Next", effort="Medium", affected=users,
        opportunity="AI governance & acceptable-use / Defender for Cloud Apps", items=items,
    )]


def user_consent(ctx: Context) -> list[Finding]:
    if (ctx.snapshot.get("ai") or {}).get("user_consent_allowed") is not True:
        return []
    return [Finding(
        id="AI-004", area="AI", title="Users can grant third-party apps access to company data",
        severity="high",
        summary="The tenant lets users consent to applications themselves - the main route for unsanctioned AI tools "
                "(meeting bots, writing assistants) and consent-phishing attacks to reach mail and files.",
        recommendation="Restrict user consent to verified publishers with low-risk permissions (or disable it) and "
                       "enable the admin consent request workflow.",
        horizon="Now", effort="Low", affected=0, opportunity="AI governance",
    )]


RULES = [copilot_adoption, copilot_readiness, shadow_ai, user_consent]
