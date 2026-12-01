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

    snap = {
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
                 "excluded_users": 1, "all_apps": True, "requires_mfa": True, "blocks": False, "legacy_clients": False,
                 "include_roles": ["62e90394-69f5-4237-9190-012177145e10"], "exclude_roles": [], "exclude_groups": [],
                 "exclude_user_ids": [], "auth_strength": "Multifactor authentication", "phishing_resistant": False},
                {"name": "Block legacy auth", "state": "enabledForReportingButNotEnforced", "all_users": True,
                 "includes_roles": False, "excluded_users": 0, "all_apps": True, "requires_mfa": False, "blocks": True,
                 "legacy_clients": True, "exclude_groups": ["grp-legacy-exceptions"], "exclude_roles": [],
                 "exclude_user_ids": []},
                {"name": "Require compliant device - pilot", "state": "disabled", "all_users": False,
                 "includes_roles": False, "excluded_users": 0, "all_apps": True, "requires_mfa": False, "blocks": False,
                 "legacy_clients": False, "requires_compliant_device": True},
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
    _add_hardening(snap, rnd, now, domain)
    return snap


def build_azure_snapshot(seed: int = 11) -> dict[str, Any]:
    """Synthetic Azure estate: 3 subscriptions, ~40 VMs and the usual problems."""
    rnd = random.Random(seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    subs = [
        {"id": str(uuid.UUID(int=rnd.getrandbits(128))), "name": n, "state": "Enabled", "tenant_id": None,
         "offer": "EnterpriseAgreement_2014-09-01", "spending_limit": "Off"}
        for n in ("Production", "Dev-Test", "Connectivity")
    ]
    prod, dev, conn = (s["id"] for s in subs)

    def rid(sub: str, rg: str, typ: str, name: str) -> str:
        return f"/subscriptions/{sub}/resourceGroups/{rg}/providers/{typ}/{name}"

    images = [  # (osType, osName, osVersion, offer, sku, publisher, count)
        ("Windows", "Windows Server 2022 Datacenter", "10.0.20348", "WindowsServer", "2022-datacenter-azure-edition", "MicrosoftWindowsServer", 12),
        ("Windows", "Windows Server 2019 Datacenter", "10.0.17763", "WindowsServer", "2019-Datacenter", "MicrosoftWindowsServer", 8),
        ("Windows", "Windows Server 2016 Datacenter", "10.0.14393", "WindowsServer", "2016-Datacenter", "MicrosoftWindowsServer", 3),
        ("Windows", "Windows Server 2012 R2 Datacenter", "6.3.9600", "WindowsServer", "2012-R2-Datacenter", "MicrosoftWindowsServer", 4),
        ("Linux", "ubuntu", "22.04", "0001-com-ubuntu-server-jammy", "22_04-lts-gen2", "Canonical", 7),
        ("Linux", "ubuntu", "18.04", "UbuntuServer", "18.04-LTS", "Canonical", 2),
        ("Linux", "centos", "7.9.2009", "CentOS", "7_9", "OpenLogic", 2),
    ]
    vms = []
    i = 0
    for os_type, os_name, os_ver, offer, sku_, pub, count in images:
        for _ in range(count):
            i += 1
            sub = dev if i % 4 == 0 else prod
            rg = "rg-app-dev" if sub == dev else rnd.choice(["rg-erp-prod", "rg-web-prod", "rg-infra-prod"])
            name = f"vm-{'dev' if sub == dev else 'prd'}-{i:02d}"
            power = "PowerState/running"
            if i in (5, 17):
                power = "PowerState/stopped"
            elif i in (9, 21, 33):
                power = "PowerState/deallocated"
            vms.append({
                "id": rid(sub, rg, "Microsoft.Compute/virtualMachines", name), "name": name, "resourceGroup": rg,
                "subscriptionId": sub, "location": "northeurope",
                "size": rnd.choice(["Standard_D4s_v5", "Standard_D8s_v5", "Standard_E8s_v5", "Standard_B2ms", "Standard_D16s_v3"]),
                "osType": os_type, "osName": os_name, "osVersion": os_ver, "imagePublisher": pub, "imageOffer": offer,
                "imageSku": sku_, "powerState": power,
                "licenseType": "Windows_Server" if os_type == "Windows" and i % 3 == 0 else "",
                "unmanagedDisk": i == 30, "priority": "", "tags": {},
            })

    summary_counts = {
        "microsoft.compute/virtualmachines": None, "microsoft.compute/disks": 52, "microsoft.network/networkinterfaces": 41,
        "microsoft.network/publicipaddresses": 9, "microsoft.network/networksecuritygroups": 11,
        "microsoft.network/virtualnetworks": 4, "microsoft.storage/storageaccounts": 14, "microsoft.sql/servers": 3,
        "microsoft.sql/servers/databases": 9, "microsoft.web/sites": 12, "microsoft.web/serverfarms": 6,
        "microsoft.keyvault/vaults": 5, "microsoft.recoveryservices/vaults": 1,
        "microsoft.cognitiveservices/accounts": 3, "microsoft.network/loadbalancers": 3,
        "microsoft.containerservice/managedclusters": 1,
    }
    resource_summary = []
    for typ, n in summary_counts.items():
        if typ == "microsoft.compute/virtualmachines":
            for sid in (prod, dev):
                resource_summary.append({"type": typ, "location": "northeurope", "subscriptionId": sid,
                                         "count_": sum(1 for v in vms if v["subscriptionId"] == sid)})
            continue
        sid = conn if typ.startswith("microsoft.network/virtualnetworks") else prod
        resource_summary.append({"type": typ, "location": "northeurope", "subscriptionId": sid, "count_": n})

    disks = [{"id": rid(prod, "rg-erp-prod", "Microsoft.Compute/disks", f"disk-old-{n}"), "name": f"disk-old-{n}",
              "resourceGroup": "rg-erp-prod", "subscriptionId": prod, "location": "northeurope", "sku": sk,
              "sizeGb": gb, "created": _iso(now - timedelta(days=400)), "tags": {}}
             for n, (sk, gb) in enumerate([("Premium_LRS", 1024), ("Premium_LRS", 512), ("StandardSSD_LRS", 256),
                                           ("Standard_LRS", 128), ("Premium_LRS", 256)])]
    pips = [{"id": rid(conn, "rg-network", "Microsoft.Network/publicIPAddresses", f"pip-{n}"), "name": f"pip-{n}",
             "resourceGroup": "rg-network", "subscriptionId": conn, "location": "northeurope", "sku": sk,
             "ip": f"20.0.0.{n}", "attached": att}
            for n, (sk, att) in enumerate([("Standard", True)] * 4 + [("Standard", False)] * 3 + [("Basic", True)] * 2)]
    lbs = [{"id": rid(prod, "rg-web-prod", "Microsoft.Network/loadBalancers", n), "name": n, "resourceGroup": "rg-web-prod",
            "subscriptionId": prod, "location": "northeurope", "sku": sk, "backendPools": bp}
           for n, sk, bp in [("lb-web", "Standard", 1), ("lb-legacy", "Basic", 1), ("lb-unused", "Standard", 0)]]
    asps = [{"id": rid(prod, "rg-web-prod", "Microsoft.Web/serverfarms", n), "name": n, "resourceGroup": "rg-web-prod",
             "subscriptionId": prod, "location": "northeurope", "sku": sk, "tier": tier, "sites": sites}
            for n, sk, tier, sites in [("asp-web", "P1v3", "PremiumV3", 6), ("asp-api", "S1", "Standard", 4),
                                       ("asp-old", "P1v2", "PremiumV2", 0)]]
    nsg_rules = [
        {"nsg": "nsg-mgmt", "id": rid(prod, "rg-infra-prod", "Microsoft.Network/networkSecurityGroups", "nsg-mgmt"),
         "resourceGroup": "rg-infra-prod", "subscriptionId": prod, "rule": "Allow-RDP-Any", "priority": 100,
         "ports": [3389], "services": ["RDP"], "in_use": True},
        {"nsg": "nsg-dev", "id": rid(dev, "rg-app-dev", "Microsoft.Network/networkSecurityGroups", "nsg-dev"),
         "resourceGroup": "rg-app-dev", "subscriptionId": dev, "rule": "ssh", "priority": 200,
         "ports": [22], "services": ["SSH"], "in_use": True},
    ]
    storage = [{"id": rid(prod, "rg-erp-prod", "Microsoft.Storage/storageAccounts", f"stprod{n:02d}"),
                "name": f"stprod{n:02d}", "resourceGroup": "rg-erp-prod", "subscriptionId": prod, "location": "northeurope",
                "kind": "StorageV2", "sku": "Standard_LRS", "publicBlob": n in (2, 7), "minTls": "TLS1_0" if n == 4 else "TLS1_2",
                "httpsOnly": n != 4, "publicNetwork": "Enabled", "defaultAction": "Allow", "sharedKey": True}
               for n in range(14)]
    backup = [{"vmId": v["id"].lower(), "lastBackup": _iso(now - timedelta(hours=10)), "status": "Completed",
               "protectionState": "Protected"} for v in vms if v["subscriptionId"] == prod and rnd.random() < 0.6]

    def adv(cat, impact, problem, solution, vm=None, annual=None, term=None, sub=prod):
        return {"id": str(uuid.uuid4()), "subscriptionId": sub, "category": cat, "impact": impact, "problem": problem,
                "solution": solution, "resourceId": vm["id"] if vm else "", "impactedField": "", "recommendationTypeId": "",
                "impactedValue": vm["name"] if vm else "Standard_D8s_v5 (northeurope)", "savings": None,
                "annualSavings": annual, "currency": "USD", "term": term}
    advisor = [adv("Cost", "High", "Right-size or shutdown underutilized virtual machines",
                   "Right-size or shutdown underutilized virtual machines", vm=vms[k], annual=rnd.randint(900, 4200))
               for k in (1, 3, 6, 11, 14, 22, 26)]
    advisor += [
        adv("Cost", "High", "Consider virtual machine reserved instance to save over your on-demand costs",
            "Buy virtual machine reserved instances", annual=18400, term="P3Y"),
        adv("Cost", "Medium", "Consider SQL reserved capacity", "Buy SQL Database reserved capacity", annual=3900, term="P1Y"),
        adv("Cost", "High", "Consider Azure compute savings plan to save over your on-demand costs",
            "Buy a compute savings plan", annual=16100, term="P3Y"),
        adv("HighAvailability", "Medium", "Use availability zones for better resiliency", "Deploy across zones", vm=vms[2]),
        adv("Security", "High", "Enable MFA for subscription owners", "Enable MFA"),
    ]
    scores = [{"subscriptionId": s, "current": c, "max": 58.0, "percentage": c / 58.0}
              for s, c in ((prod, 24.0), (dev, 15.5), (conn, 31.0))]
    assessments = [
        {"recommendation": "Machines should have vulnerability findings resolved", "severity": "High", "resources": 23},
        {"recommendation": "Management ports should be closed on your virtual machines", "severity": "High", "resources": 6},
        {"recommendation": "EDR solution should be installed on Virtual Machines", "severity": "High", "resources": 17},
        {"recommendation": "System updates should be installed on your machines", "severity": "High", "resources": 21},
        {"recommendation": "Storage account public access should be disallowed", "severity": "Medium", "resources": 2},
        {"recommendation": "Azure SQL Database should have Microsoft Entra-only authentication enabled", "severity": "Medium", "resources": 3},
        {"recommendation": "Key Vault secrets should have an expiration date", "severity": "Low", "resources": 41},
    ]
    plans = []
    for s in (prod, dev, conn):
        for p in ("VirtualMachines", "SqlServers", "StorageAccounts", "KeyVaults", "AppServices", "Containers", "AI", "CloudPosture"):
            plans.append({"subscriptionId": s, "plan": p, "sub_plan": None,
                          "tier": "Standard" if (s == prod and p in ("SqlServers", "KeyVaults", "CloudPosture")) else "Free"})
    ai = [
        {"id": rid(prod, "rg-ai", "Microsoft.CognitiveServices/accounts", "oai-prod-ne"), "name": "oai-prod-ne",
         "type": "microsoft.cognitiveservices/accounts", "kind": "openai", "resourceGroup": "rg-ai", "subscriptionId": prod,
         "location": "swedencentral", "sku": "S0", "publicNetwork": "Enabled", "localAuthDisabled": False,
         "endpoint": "", "created": _iso(now - timedelta(days=420)),
         "deployments": [{"name": "gpt-4o", "model": "gpt-4o", "version": "2024-11-20", "sku": "GlobalStandard", "capacity": 150},
                         {"name": "embeddings", "model": "text-embedding-3-large", "version": "1", "sku": "Standard", "capacity": 120}]},
        {"id": rid(dev, "rg-ai-dev", "Microsoft.CognitiveServices/accounts", "ais-dev"), "name": "ais-dev",
         "type": "microsoft.cognitiveservices/accounts", "kind": "aiservices", "resourceGroup": "rg-ai-dev", "subscriptionId": dev,
         "location": "swedencentral", "sku": "S0", "publicNetwork": "Enabled", "localAuthDisabled": False,
         "endpoint": "", "created": _iso(now - timedelta(days=120)),
         "deployments": [{"name": "gpt-4.1-mini", "model": "gpt-4.1-mini", "version": "2025-04-14", "sku": "GlobalStandard", "capacity": 50}]},
        {"id": rid(prod, "rg-ai", "Microsoft.Search/searchServices", "srch-prod"), "name": "srch-prod",
         "type": "microsoft.search/searchservices", "kind": "", "resourceGroup": "rg-ai", "subscriptionId": prod,
         "location": "swedencentral", "sku": "standard", "publicNetwork": "Disabled", "localAuthDisabled": None,
         "endpoint": "", "created": _iso(now - timedelta(days=400)), "deployments": []},
    ]
    month = lambda back: _iso(now.replace(day=1) - timedelta(days=28 * back - 14))[:7]  # noqa: E731
    services = {"Virtual Machines": 21000, "Storage": 4200, "Azure App Service": 3800, "SQL Database": 6100,
                "Bandwidth": 900, "Azure OpenAI": 2300, "Backup": 1100, "Virtual Network": 700, "Log Analytics": 1600}
    cost = []
    for back in (3, 2, 1):
        for svc, base in services.items():
            growth = 1 + (0.18 if svc == "Azure OpenAI" else 0.03) * (3 - back)
            for sid, share in ((prod, 0.8), (dev, 0.15), (conn, 0.05)):
                cost.append({"subscriptionId": sid, "month": month(back), "service": svc,
                             "cost": round(base * share * growth * rnd.uniform(0.95, 1.05), 2), "currency": "USD"})

    names = ["subscriptions", "resource_summary", "vms", "unattached_disks", "public_ips", "load_balancers",
             "app_service_plans", "nsg_rules", "storage_accounts", "backup", "advisor", "defender_score",
             "defender_assessments", "defender_plans", "ai_services", "cost"]
    return {
        "schema": 1, "source": "azure-demo", "collected_at": _iso(now), "subscriptions": subs,
        "resource_summary": resource_summary, "vms": vms, "unattached_disks": disks, "public_ips": pips,
        "load_balancers": lbs, "app_service_plans": asps, "nsg_open_rules": nsg_rules, "storage_accounts": storage,
        "backup_items": backup, "advisor": advisor, "defender_scores": scores, "defender_assessments": assessments,
        "defender_plans": plans, "ai_services": ai, "cost": cost,
        "sections": {n: {"status": "ok"} for n in names},
    }


def _add_hardening(snap: dict[str, Any], rnd: random.Random, now: datetime, domain: str) -> None:
    """Synthetic data for the tenant-hardening checks (privileged access, apps, DNS, devices...)."""
    users = snap["users"]
    members = [u for u in users if u["user_type"] == "Member"]
    snap["tenant"].update({"directory_sync": True, "last_sync": _iso(now - timedelta(minutes=25))})
    snap["tenant"]["domains"] += ["demo-customer-old.example", "democustomer.onmicrosoft.com"]
    for u in members:
        u["synced"] = rnd.random() < 0.9
    # break-glass: one cloud-only GA on onmicrosoft.com, not used for 200 days
    bg = {"id": str(uuid.uuid4()), "upn": "breakglass01@democustomer.onmicrosoft.com", "display_name": "Break Glass 01",
          "enabled": True, "user_type": "Member", "created": _iso(now - timedelta(days=900)), "department": None,
          "job_title": None, "country": None, "sku_ids": [], "last_sign_in": _iso(now - timedelta(days=200)), "synced": False}
    users.append(bg)
    ga = "62e90394-69f5-4237-9190-012177145e10"
    roles = [(ga, "Global Administrator", u) for u in members[:7]] + [(ga, "Global Administrator", bg)]
    roles += [("29232cdf-9323-42fd-ade2-1d097af3e4de", "Exchange Administrator", members[8]),
              ("f28a1f50-f6e7-4571-818b-6a12f2af6b6c", "SharePoint Administrator", members[9]),
              ("fe930be7-5e62-47db-91af-98c3a49a38b1", "User Administrator", members[10]),
              ("9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3", "Application Administrator", members[11])]
    priv = [{"role": name, "role_id": rid, "scope": "/", "principal_id": u["id"], "principal_type": "user",
             "principal": u["upn"], "assignment": "active"} for rid, name, u in roles]
    priv.append({"role": "Exchange Administrator", "role_id": "29232cdf-9323-42fd-ade2-1d097af3e4de", "scope": "/",
                 "principal_id": str(uuid.uuid4()), "principal_type": "servicePrincipal", "principal": "svc-mailbox-sync",
                 "assignment": "active"})
    admins = {u["upn"] for _, _, u in roles}
    for r in snap["security"]["mfa_registration"]:
        if r["mfa_registered"] and rnd.random() < 0.18:
            r["methods"] = ["mobilePhone"]
        r["is_admin"] = r["upn"] in admins
    snap["security"]["global_admins"] = [u["upn"] for _, n, u in roles if n == "Global Administrator"]

    sps = {"ChatGPT": "OpenAI", "Contoso HR Sync": None, "Mailbox Archiver Pro": "ArchiveCo", "Legacy Reporting": None}
    perms = [("Mailbox Archiver Pro", "full_access_as_app", "Office 365 Exchange Online", False),
             ("Mailbox Archiver Pro", "Mail.ReadWrite", "Microsoft Graph", False),
             ("Contoso HR Sync", "User.ReadWrite.All", "Microsoft Graph", True),
             ("Contoso HR Sync", "Directory.ReadWrite.All", "Microsoft Graph", True),
             ("Legacy Reporting", "Files.Read.All", "Microsoft Graph", True),
             ("Legacy Reporting", "Reports.Read.All", "Microsoft Graph", True)]
    ids = {n: str(uuid.uuid4()) for n in sps}
    app_perms = [{"app": a, "client_id": ids[a], "app_id": ids[a], "resource": res, "permission": perm,
                  "granted": _iso(now - timedelta(days=rnd.randint(100, 1500))), "first_party": False,
                  "own_tenant": own, "publisher": sps[a], "enabled": True} for a, perm, res, own in perms]
    creds = [{"app": "Contoso HR Sync", "app_id": ids["Contoso HR Sync"], "type": "secret", "name": "prod",
              "start": _iso(now - timedelta(days=400)), "end": _iso(now + timedelta(days=3250))},
             {"app": "Legacy Reporting", "app_id": ids["Legacy Reporting"], "type": "secret", "name": "old",
              "start": _iso(now - timedelta(days=900)), "end": _iso(now - timedelta(days=170))},
             {"app": "Mailbox Archiver Pro", "app_id": "x", "type": "certificate", "name": "cert",
              "start": _iso(now - timedelta(days=340)), "end": _iso(now + timedelta(days=20))}]
    devices = [{"name": f"LT-{n:04d}", "os": "Windows", "os_version": "10.0.22631",
                "compliance": "noncompliant" if n % 6 == 0 else "compliant", "encrypted": n % 9 != 0,
                "last_sync": _iso(now - timedelta(days=120 if n % 15 == 0 else rnd.randint(0, 5))),
                "ownership": "company", "user": members[n % len(members)]["upn"]} for n in range(180)]
    entra_devices = [{"name": f"LT-{n:04d}", "os": "Windows", "trust": "AzureAd", "compliant": True, "managed": True,
                      "enabled": True, "last_sign_in": _iso(now - timedelta(days=240 if n % 8 == 0 else 2))}
                     for n in range(220)]
    snap["hardening"] = {
        "privileged_roles": priv,
        "pim": {"eligible": [], "activated": []},
        "auth_methods_policy": {"methods": {"Sms": "enabled", "Voice": "enabled", "Fido2": "disabled",
                                            "MicrosoftAuthenticator": "enabled", "TemporaryAccessPass": "disabled",
                                            "SoftwareOath": "enabled", "X509Certificate": "disabled"},
                                "registration_campaign": "default", "migration_state": "migrationInProgress"},
        "legacy_signins": [
            {"user": f"scanner@{domain}", "client": "Authenticated SMTP", "success": 412, "failure": 0,
             "last_seen": _iso(now - timedelta(hours=2)), "app": "Office 365 Exchange Online"},
            {"user": members[3]["upn"], "client": "IMAP4", "success": 0, "failure": 57,
             "last_seen": _iso(now - timedelta(days=1)), "app": "Office 365 Exchange Online"},
        ],
        "app_permissions": app_perms,
        "app_credentials": creds,
        "tenant_settings": {"user_consent_allowed": True, "admin_consent_workflow": False, "users_can_register_apps": True,
                            "users_can_create_tenants": True, "allow_invites_from": "everyone",
                            "guest_role": "Limited access (default)", "email_verified_join": False},
        "email_dns": [
            {"domain": domain, "ns": ["ns1.blacknight.com", "ns2.blacknight.com"],
             "mx": [f"{domain.replace('.', '-')}.mail.protection.outlook.com"], "m365_mx": True,
             "spf": "v=spf1 include:spf.protection.outlook.com include:sendgrid.net ~all", "spf_records": 1,
             "spf_all": "~all", "dmarc": "v=DMARC1; p=none; rua=mailto:dmarc@" + domain, "dmarc_policy": "none",
             "dmarc_pct": 100, "dmarc_rua": True, "dkim_m365": False},
            {"domain": "demo-customer-old.example", "ns": ["ns1.webagency-hosting.example"], "mx": [], "m365_mx": False, "spf": None, "spf_records": 0,
             "spf_all": None, "dmarc": None, "dmarc_policy": None, "dmarc_pct": 100, "dmarc_rua": False,
             "dkim_m365": False},
        ],
        "sharepoint": {"sharingCapability": "externalUserAndGuestSharing", "sharingDomainRestrictionMode": "none",
                       "isResharingByExternalUsersEnabled": True, "isLegacyAuthProtocolsEnabled": True},
        "intune_devices": devices,
        "entra_devices": entra_devices,
        "risky_users": [{"user": members[14]["upn"], "level": "high", "state": "atRisk",
                         "updated": _iso(now - timedelta(days=12))},
                        {"user": members[27]["upn"], "level": "medium", "state": "atRisk",
                         "updated": _iso(now - timedelta(days=40))}],
        "incidents": [{"title": "Suspicious inbox forwarding rule", "severity": "high", "assigned_to": None,
                       "created": _iso(now - timedelta(days=16)), "classification": None},
                      {"title": "Password spray against multiple users", "severity": "medium", "assigned_to": None,
                       "created": _iso(now - timedelta(days=9)), "classification": None},
                      {"title": "Malware detected on endpoint", "severity": "low", "assigned_to": "soc@" + domain,
                       "created": _iso(now - timedelta(days=2)), "classification": None}],
    }
    for name in ("privileged_roles", "pim", "auth_methods_policy", "legacy_signins", "app_permissions",
                 "app_credentials", "email_dns", "sharepoint", "intune_devices", "entra_devices", "risky_users",
                 "incidents"):
        snap["sections"][name] = {"status": "ok"}


def build_discovery() -> dict[str, Any]:
    """Synthetic workshop answers (what an imported questionnaire looks like)."""
    today = datetime.now(timezone.utc).date()

    def d(days: int) -> str:
        return (today + timedelta(days=days)).isoformat()

    return {
        "imported_at": datetime.now().isoformat(timespec="seconds"), "source_file": "questionnaire.xlsx (demo)",
        "answers": {
            "E-01": "Legal & professional services",
            "E-02": "230 staff, planning to grow to 300 over two years",
            "E-03": "Dublin HQ and Cork office; most staff hybrid (3 days in office)",
            "E-04": "Practice management (cloud), document management (on-prem server), Sage accounts",
            "E-05": "Two internal IT staff plus an MSP for out-of-hours and networking",
            "E-06": "4 physical Hyper-V hosts in the Dublin comms room, 5-7 years old; DMS and file server on-prem",
            "E-07": "Microsoft 365 and Azure (3 subscriptions); practice management is SaaS",
            "E-08": "Windows laptops, mixed ages, no standard build; iPhones for partners",
            "E-09": "On-prem Mitel PBX, contract ends soon",
            "O-01": "Win larger corporate clients by proving strong security, and give fee earners fast access from anywhere",
            "O-02": "ISO 27001 within 18 months; retire on-prem servers; pilot AI for drafting",
            "O-03": "Two corporate tenders next quarter require security evidence; cyber insurance renews in May",
            "O-05": "Losing tenders to larger firms; insurance premiums rise or cover is refused",
            "O-06": "Open a Galway office in 2027",
            "O-07": "Copilot for drafting and summarising, once confidentiality is addressed",
            "O-08": "A clear 12-month plan the partners can approve, with costs",
            "I-01": "Cork internet drops; VPN to the document server is slow",
            "I-02": "GDPR; client audits against ISO 27001; Law Society guidance on cyber security",
            "I-03": "Can't evidence MFA coverage, backups or patching in client questionnaires",
            "I-04": "Partner's mailbox compromised in 2025 - fake invoice sent to a client, caught in time",
            "I-05": "Insurer requires MFA everywhere and EDR before the next renewal in May",
            "I-06": "Microsoft Defender on laptops; servers have an older AV product",
            "I-07": "Nightly server backup to NAS; Microsoft 365 not backed up; restore never tested",
            "I-08": "No formal DR plan", "I-09": "Nobody out of hours",
            "I-10": "Annual training video, no phishing simulation", "I-11": "SSL VPN on the firewall",
            "I-12": "No", "I-13": "Some fee earners use ChatGPT; no AI policy yet",
            "DNS-01": "Blacknight - login held by the former IT manager", "DNS-02": "Blacknight, domains renew in March",
            "DNS-03": "Only the MSP; not sure if MFA is on", "DNS-04": "None besides Microsoft 365",
            "DNS-05": "Practice management system and marketing (SendGrid)", "DNS-06": "Web agency hosts the website",
            "N-01": "Managing partner signs off; COO is the technical approver",
            "N-02": "Finance director, IT manager, practice heads",
            "N-03": "Decision at the March partners' meeting; insurance renewal in May; MSP contract ends in ~4 months",
            "N-04": "Approx. EUR 120-150k over 12 months, mostly opex; not yet formally allocated",
            "N-05": "Financial year ends 31 December; partners approve spend over EUR 25k",
            "N-07": "Incumbent MSP renewal; one other local partner pitching",
        },
        "questions": {},
        "working_well": [
            {"area": "Support / service", "description": "Internal IT team is responsive and knows the business", "raised_by": "COO"},
            {"area": "Microsoft 365", "description": "Teams has worked well for hybrid working and client calls", "raised_by": "Managing partner"},
            {"area": "Applications", "description": "Cloud practice management system is reliable", "raised_by": "IT manager"},
        ],
        "challenges": [
            {"area": "Identity & security", "description": "Client security questionnaires are hard to answer with evidence", "impact": "High", "raised_by": "COO"},
            {"area": "Network & connectivity", "description": "Cork office loses internet a few times a month and work stops", "impact": "High", "raised_by": "Office manager"},
            {"area": "End-user / devices", "description": "Laptops are slow and inconsistent; no standard build", "impact": "Medium", "raised_by": "Fee earners"},
            {"area": "Servers & cloud", "description": "Document management server is ageing and hard to access remotely", "impact": "Medium", "raised_by": "IT manager"},
            {"area": "AI & data", "description": "Partners want to use AI but worry about client confidentiality", "impact": "Medium", "raised_by": "Managing partner"},
        ],
        "providers": [
            {"service": "IT support / managed service provider", "provider": "Acme Managed IT", "contact": "Account manager",
             "contract_end": d(110), "annual_cost": 38000, "satisfaction": 2, "notes": "Slow response on network issues", "detected": None},
            {"service": "Microsoft licensing partner (CSP / EA)", "provider": "Acme Managed IT", "contract_end": d(150),
             "satisfaction": 3, "contact": None, "annual_cost": None, "notes": "Annual CSP commitment", "detected": None},
            {"service": "Internet (ISP) - main site", "provider": "Eir Business", "contract_end": d(400), "satisfaction": 4,
             "contact": None, "annual_cost": None, "notes": None, "detected": None},
            {"service": "Telephony / Teams Phone", "provider": "Legacy on-prem PBX (Mitel)", "contract_end": d(60),
             "satisfaction": 2, "contact": None, "annual_cost": 9000, "notes": "Considering Teams Phone", "detected": None},
            {"service": "DNS hosting", "provider": "Blacknight", "contract_end": None, "satisfaction": None, "contact": None,
             "annual_cost": None, "notes": None, "detected": "Detected from NS records: Blacknight"},
        ],
        "sites": [
            {"site": "Dublin HQ", "users": 170, "isp": "Eir Business", "connection_type": "Fibre", "bandwidth": "1 Gbps",
             "backup_link": "Vodafone 5G", "firewall_vendor": "Fortinet", "firewall_model": "FortiGate 100F",
             "firmware_version": "7.2.8", "firewall_support_expiry": d(300), "firewall_managed_by": "Acme Managed IT",
             "wi_fi": "Meraki", "notes": None},
            {"site": "Cork office", "users": 60, "isp": "Local wireless ISP", "connection_type": "Fixed wireless",
             "bandwidth": "100 Mbps", "backup_link": None, "firewall_vendor": "SonicWall", "firewall_model": "TZ400",
             "firmware_version": "6.5", "firewall_support_expiry": d(-200), "firewall_managed_by": "Acme Managed IT",
             "wi_fi": "Consumer router", "notes": "Outages a few times per month"},
        ],
        "issues": [
            {"id": 1, "issue": "Cork office internet outages stop work several times a month", "area": "Network & connectivity",
             "impact": "High", "priority": "High", "raised_by": "Office manager", "date_raised": d(-3), "owner": None,
             "status": "Open", "notes": None},
            {"id": 2, "issue": "Need evidence for client ISO 27001 security questionnaires", "area": "Identity & security",
             "impact": "High", "priority": "High", "raised_by": "COO", "date_raised": d(-3), "owner": "COO",
             "status": "Open", "notes": "Two tenders due next quarter"},
            {"id": 3, "issue": "Remote access to document management is slow over VPN", "area": "Servers & cloud",
             "impact": "Medium", "priority": "Medium", "raised_by": "Fee earners", "date_raised": d(-3), "owner": None,
             "status": "Open", "notes": None},
            {"id": 4, "issue": "Agree an AI acceptable-use policy before wider ChatGPT use", "area": "AI & data",
             "impact": "Medium", "priority": "Low", "raised_by": "Managing partner", "date_raised": d(-3), "owner": None,
             "status": "Open", "notes": None},
        ],
        "stakeholders": [
            {"name": "Managing partner", "role": "Managing partner", "influence": "Decision maker",
             "what_they_care_about": "Winning corporate clients; cost", "stance": "Supportive", "notes": None},
            {"name": "COO", "role": "Chief operating officer", "influence": "Approver",
             "what_they_care_about": "Security evidence for tenders; insurance", "stance": "Champion", "notes": None},
            {"name": "IT manager", "role": "IT manager", "influence": "Influencer",
             "what_they_care_about": "Fewer outages; less firefighting", "stance": "Supportive", "notes": None},
            {"name": "Finance director", "role": "Finance director", "influence": "Influencer",
             "what_they_care_about": "Predictable opex", "stance": "Neutral", "notes": None},
        ],
        "actions": [
            {"action": "Share findings and roadmap with the COO", "owner": "Your Company", "due_date": d(7), "status": "Open"},
            {"action": "Provide firewall and backup configuration exports", "owner": "IT manager", "due_date": d(10), "status": "Open"},
            {"action": "Costed proposal for Now-phase items", "owner": "Your Company", "due_date": d(21), "status": "Open"},
            {"action": "Present to partners' meeting", "owner": "COO", "due_date": d(90), "status": "Open"},
        ],
        "industry": {
            "label": "Legal & professional services",
            "selected_points": [
                {"point": "Client confidentiality and privilege - data loss is reputational as well as regulatory", "comment": None},
                {"point": "Business email compromise targeting client funds and conveyancing transactions",
                 "comment": "Happened to us in 2025"},
                {"point": "Clients and panels demanding security questionnaires and certifications (ISO 27001, Cyber Essentials)",
                 "comment": "Biggest commercial driver"},
                {"point": "Using generative AI for drafting and research without exposing client data", "comment": None},
            ],
            "answers": {"IND-01": "Corporate clients pushing security requirements down to their law firms",
                        "IND-02": "Insurers tightening cyber cover; clients asking for ISO 27001",
                        "IND-03": "Larger firms piloting AI drafting tools and client portals"},
        },
    }
