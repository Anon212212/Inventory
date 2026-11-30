"""Synthetic M365 snapshot so the pipeline can be tried without a customer tenant."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from . import catalog

DEPARTMENTS = ["Finance", "Sales", "Operations", "HR", "IT", "Marketing", "Engineering", "Legal"]
FIRST = ["Aoife", "Sean", "Niamh", "Liam", "Ciara", "Conor", "Emma", "Jack", "Sarah", "Darragh", "Orla", "Cian",
         "Grace", "Oisin", "Kate", "Fionn", "Laura", "Ronan", "Ellen", "Mark"]
LAST = ["Murphy", "Kelly", "Byrne", "Ryan", "Walsh", "Doyle", "Brennan", "Lynch", "Quinn", "Kavanagh", "Nolan",
        "Moran", "Burke", "Keane", "Daly", "Power"]


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z") if dt else None


def build_snapshot(seed: int = 7, users: int = 250) -> dict[str, Any]:
    rnd = random.Random(seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    domain = "demo-customer.example"

    def sku(part: str, enabled: int) -> dict[str, Any]:
        return {"sku_id": str(uuid.UUID(int=rnd.getrandbits(128))), "part_number": part, "name": catalog.sku_name(part),
                "applies_to": "User", "capability_status": "Enabled", "enabled": enabled, "warning": 0,
                "suspended": 0, "consumed": 0}

    skus = {p: sku(p, n) for p, n in [
        ("SPE_E3", 230), ("SPE_E5", 20), ("ENTERPRISEPACK", 15), ("EMS", 40), ("VISIOCLIENT", 12),
        ("POWER_BI_PRO", 45), ("Microsoft_365_Copilot", 25), ("PROJECTPROFESSIONAL", 6), ("FLOW_FREE", 10000),
    ]}
    skus["VISIOCLIENT"]["capability_status"] = "Warning"
    skus["VISIOCLIENT"]["warning"] = 12

    people: list[dict[str, Any]] = []
    for i in range(users):
        first, last = rnd.choice(FIRST), rnd.choice(LAST)
        upn = f"{first}.{last}{i}@{domain}".lower()
        created = now - timedelta(days=rnd.randint(10, 2000))
        roll = rnd.random()
        enabled = roll > 0.06
        if roll < 0.06:
            last_sign = now - timedelta(days=rnd.randint(60, 400))
        elif roll < 0.13:
            last_sign = now - timedelta(days=rnd.randint(95, 500))
        elif roll < 0.16 and (now - created).days > 30:
            last_sign = None
        else:
            last_sign = now - timedelta(days=rnd.randint(0, 20), hours=rnd.randint(0, 23))
        licences = ["SPE_E5"] if i < 20 else ["SPE_E3"]
        if 20 <= i < 32:
            licences.append("ENTERPRISEPACK")  # duplicate suite
        if 30 <= i < 65:
            licences.append("EMS")             # already in M365 E3
        if rnd.random() < 0.15:
            licences.append("POWER_BI_PRO")
        if i % 40 == 5:
            licences.append("VISIOCLIENT")
        if 40 <= i < 65:
            licences.append("Microsoft_365_Copilot")
        if i >= 228:
            licences = []
        if rnd.random() < 0.6:
            licences.append("FLOW_FREE")
        people.append({
            "id": str(uuid.UUID(int=rnd.getrandbits(128))), "upn": upn, "display_name": f"{first} {last}",
            "enabled": enabled, "user_type": "Member", "created": _iso(created),
            "department": rnd.choice(DEPARTMENTS), "job_title": None, "country": "IE",
            "sku_ids": [skus[p]["sku_id"] for p in licences], "last_sign_in": _iso(last_sign),
        })
    for i in range(30):
        people.append({"id": str(uuid.uuid4()), "upn": f"guest{i}_partner.example#EXT#@{domain}",
                       "display_name": f"Guest {i}", "enabled": True, "user_type": "Guest",
                       "created": _iso(now - timedelta(days=rnd.randint(10, 900))), "department": None,
                       "job_title": None, "country": None, "sku_ids": [], "last_sign_in": None})
    for u in people:
        for sid in u["sku_ids"]:
            for s in skus.values():
                if s["sku_id"] == sid:
                    s["consumed"] += 1
    for s in skus.values():
        s["enabled"] = max(s["enabled"], s["consumed"])

    admins = [p["upn"] for p in people[:7]]
    members = [p for p in people if p["user_type"] == "Member"]
    mfa = [{"upn": p["upn"], "user_type": "member", "is_admin": p["upn"] in admins,
            "mfa_registered": rnd.random() < (0.6 if p["upn"] in admins else 0.72), "mfa_capable": False,
            "passwordless_capable": False, "methods": []} for p in members]
    for r in mfa:
        r["methods"] = ["microsoftAuthenticatorPush"] if r["mfa_registered"] else []
        r["mfa_capable"] = r["mfa_registered"]

    copilot_users = [p for p in people if skus["Microsoft_365_Copilot"]["sku_id"] in p["sku_ids"]]
    usage = [{"upn": p["upn"], "last_activity": (now - timedelta(days=rnd.randint(0, 10))).date().isoformat()
              if rnd.random() < 0.4 else None} for p in copilot_users]

    return {
        "schema": 1, "source": "m365-demo", "collected_at": _iso(now),
        "tenant": {"id": str(uuid.UUID(int=rnd.getrandbits(128))), "name": "Demo Customer Ltd", "country": "IE",
                   "domains": [domain], "default_domain": domain},
        "sections": {name: {"status": "ok"} for name in [
            "tenant", "licences", "users", "sign_in_activity", "secure_score", "security_defaults",
            "conditional_access", "mfa_registration", "global_admins", "copilot_usage", "consent_policy", "ai_apps"]},
        "skus": list(skus.values()),
        "users": people,
        "sign_in_data": True,
        "security": {
            "secure_score": {
                "current": 38.5, "max": 92.0, "date": _iso(now), "comparatives": {"AllTenants": 43.1, "TotalSeats": 47.8},
                "top_gaps": [
                    {"control": "AdminMFAV2", "title": "Ensure multifactor authentication is enabled for all users in administrative roles", "category": "Identity", "score": 0, "max_score": 10, "gap": 10, "user_impact": "Low", "implementation_cost": "Low"},
                    {"control": "BlockLegacyAuthentication", "title": "Enable policy to block legacy authentication", "category": "Identity", "score": 0, "max_score": 8, "gap": 8, "user_impact": "Moderate", "implementation_cost": "Moderate"},
                    {"control": "MFARegistrationV2", "title": "Ensure multifactor authentication is enabled for all users", "category": "Identity", "score": 4, "max_score": 9, "gap": 5, "user_impact": "Moderate", "implementation_cost": "Moderate"},
                    {"control": "mdo_safelinksforemail", "title": "Ensure Safe Links for Office Applications is Enabled", "category": "Apps", "score": 0, "max_score": 4, "gap": 4, "user_impact": "Low", "implementation_cost": "Low"},
                    {"control": "IntegratedApps", "title": "Do not allow users to grant consent to unreliable applications", "category": "Apps", "score": 0, "max_score": 4, "gap": 4, "user_impact": "Moderate", "implementation_cost": "Low"},
                ],
            },
            "security_defaults": False,
            "ca_policies": [
                {"name": "Require MFA for admins", "state": "enabled", "all_users": False, "includes_roles": True,
                 "excluded_users": 1, "all_apps": True, "requires_mfa": True, "blocks": False, "legacy_clients": False},
                {"name": "Block legacy auth", "state": "enabledForReportingButNotEnforced", "all_users": True,
                 "includes_roles": False, "excluded_users": 0, "all_apps": True, "requires_mfa": False, "blocks": True,
                 "legacy_clients": True},
                {"name": "Require compliant device - pilot", "state": "disabled", "all_users": False,
                 "includes_roles": False, "excluded_users": 0, "all_apps": True, "requires_mfa": False, "blocks": False,
                 "legacy_clients": False},
            ],
            "mfa_registration": mfa,
            "global_admins": admins,
        },
        "ai": {
            "copilot_usage": usage,
            "user_consent_allowed": True,
            "ai_apps": [
                {"name": "ChatGPT", "app_id": str(uuid.uuid4()), "publisher": "OpenAI", "verified_publisher": True,
                 "matched": "chatgpt", "added": _iso(now - timedelta(days=300)), "admin_consented": False,
                 "consented_users": 38, "scopes": ["openid", "profile", "email", "Files.Read.All", "offline_access"]},
                {"name": "Otter.ai", "app_id": str(uuid.uuid4()), "publisher": "Otter.ai", "verified_publisher": True,
                 "matched": "otter.ai", "added": _iso(now - timedelta(days=200)), "admin_consented": False,
                 "consented_users": 14, "scopes": ["openid", "Calendars.Read", "OnlineMeetings.Read", "User.Read"]},
                {"name": "Grammarly", "app_id": str(uuid.uuid4()), "publisher": "Grammarly", "verified_publisher": True,
                 "matched": "grammarly", "added": _iso(now - timedelta(days=500)), "admin_consented": False,
                 "consented_users": 22, "scopes": ["openid", "profile", "email", "User.Read"]},
                {"name": "Fireflies.ai Notetaker", "app_id": str(uuid.uuid4()), "publisher": None,
                 "verified_publisher": False, "matched": "fireflies", "added": _iso(now - timedelta(days=45)),
                 "admin_consented": False, "consented_users": 6, "scopes": ["Calendars.Read", "Mail.Read", "User.Read"]},
            ],
        },
    }
