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
    "privileged_roles": "Privileged role assignments",
    "pim": "Privileged Identity Management (needs Entra ID P2)",
    "auth_methods_policy": "Authentication methods policy",
    "legacy_signins": "Legacy authentication sign-in logs (needs Entra ID P1)",
    "app_permissions": "Application permissions",
    "app_credentials": "App registration credentials",
    "email_dns": "Email DNS (SPF/DKIM/DMARC)",
    "sharepoint": "SharePoint tenant sharing settings (needs SharePoint Admin or Global Reader)",
    "intune_devices": "Intune managed devices",
    "entra_devices": "Entra ID devices",
    "risky_users": "Identity Protection risky users (needs Entra ID P2)",
    "incidents": "Defender XDR incidents",
}

_AZURE_LABELS = {
    "subscriptions": "Subscriptions",
    "resource_summary": "Resource inventory",
    "vms": "Virtual machines",
    "unattached_disks": "Unattached disks",
    "public_ips": "Public IPs",
    "load_balancers": "Load balancers",
    "app_service_plans": "App Service plans",
    "nsg_rules": "Network security group rules",
    "storage_accounts": "Storage accounts",
    "backup": "Azure Backup protected items",
    "advisor": "Azure Advisor recommendations",
    "defender_score": "Defender for Cloud secure score",
    "defender_assessments": "Defender for Cloud recommendations",
    "defender_plans": "Defender for Cloud plans",
    "ai_services": "Azure AI services",
    "cost": "Cost Management data (CSP customers: ask the partner or use the partner portal export)",
}


def data_gaps(ctx: Context) -> list[Finding]:
    items = [{"source": "Microsoft 365", "data": _LABELS.get(name, name), "reason": info.get("reason", "not collected")}
             for name, info in ctx.snapshot.get("sections", {}).items() if info.get("status") != "ok"]
    items += [{"source": "Azure", "data": _AZURE_LABELS.get(name, name), "reason": info.get("reason", "not collected")}
              for name, info in ctx.azure.get("sections", {}).items() if info.get("status") != "ok"]
    usage = (ctx.snapshot.get("ai") or {}).get("copilot_usage")
    if usage and _usage_concealed(usage):
        items.append({"source": "Microsoft 365", "data": "Copilot usage report",
                      "reason": "User names are concealed in usage reports - turn off 'Display concealed user, group "
                                "and site names' in the M365 admin centre (Settings > Org settings > Reports) to analyse."})
    if not items:
        return []
    licence_gap = any(re.search(r"\bP1\b|premium licen", i["reason"], re.I) for i in items)
    return [Finding(
        id="GAP-001", area="Data gaps", title=f"{len(items)} data sources could not be assessed",
        severity="info",
        summary="Some checks were skipped because data was unavailable"
                + (" - partly due to missing Entra ID P1/P2 licensing, itself a capability gap." if licence_gap else "."),
        recommendation="Grant the missing read access (Global Reader for M365, Reader on all subscriptions or the root "
                       "management group for Azure) and re-run the collection to complete the assessment.",
        horizon="Now", effort="Low", affected=len(items), items=items,
    )]


RULES = [data_gaps]
