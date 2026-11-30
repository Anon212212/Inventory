"""Turn data that could not be collected into explicit findings, so nothing is silently missing."""

from __future__ import annotations

import re

from ..findings import Finding
from . import Context
from .ai import _usage_concealed

_LABELS = {
    "tenant": "Tenant details",
    "licences": "Licence subscriptions",
    "users": "Users",
    "sign_in_activity": "User sign-in activity",
    "secure_score": "Secure Score",
    "security_defaults": "Security Defaults",
    "conditional_access": "Conditional Access policies",
    "mfa_registration": "MFA registration details",
    "global_admins": "Global Administrators",
    "copilot_usage": "Copilot usage report",
    "consent_policy": "App consent policy",
    "ai_apps": "Third-party AI apps",
}


def data_gaps(ctx: Context) -> list[Finding]:
    items = [{"data": _LABELS.get(name, name), "reason": info.get("reason", "not collected")}
             for name, info in ctx.snapshot.get("sections", {}).items() if info.get("status") != "ok"]
    usage = (ctx.snapshot.get("ai") or {}).get("copilot_usage")
    if usage and _usage_concealed(usage):
        items.append({"data": "Copilot usage report",
                      "reason": "User names are concealed in usage reports - turn off 'Display concealed user, group "
                                "and site names' in the M365 admin centre (Settings > Org settings > Reports) to analyse."})
    if not items:
        return []
    licence_gap = any(re.search(r"P1|licen", i["reason"], re.I) for i in items)
    return [Finding(
        id="GAP-001", area="Data gaps", title=f"{len(items)} data sources could not be assessed",
        severity="info",
        summary="Some checks were skipped because data was unavailable"
                + (" - partly due to missing Entra ID P1/P2 licensing, itself a capability gap." if licence_gap else "."),
        recommendation="Grant the missing read permissions (or have a Global Reader run the collection) and re-run "
                       "`estate m365 collect` to complete the assessment.",
        horizon="Now", effort="Low", affected=len(items), items=items,
    )]


RULES = [data_gaps]
