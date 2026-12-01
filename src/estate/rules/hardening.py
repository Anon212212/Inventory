"""Tenant hardening beyond identity: applications, guests, email authentication, SharePoint,
devices, audit, detection and licensed-but-unused security capabilities."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from .. import catalog
from ..findings import Finding
from . import Context
from .identity import _h
from .util import days_since, parse_dt


# -- applications (check 9) ---------------------------------------------------------------

def app_permissions(ctx: Context) -> list[Finding]:
    perms = _h(ctx).get("app_permissions")
    if not perms:
        return []
    by_app: dict[str, dict] = {}
    for p in perms:
        if p["first_party"] or not p.get("enabled", True) or p["permission"] not in catalog.HIGH_RISK_APP_PERMISSIONS:
            continue
        a = by_app.setdefault(p["client_id"], {"app": p["app"], "publisher": p.get("publisher") or "-",
                                               "origin": "Own tenant" if p.get("own_tenant") else "Third party",
                                               "permissions": set(), "granted": p.get("granted")})
        a["permissions"].add(f"{p['permission']} ({'Graph' if 'Graph' in (p['resource'] or '') else p['resource']})")
    if not by_app:
        return []
    third = sum(1 for a in by_app.values() if a["origin"] == "Third party")
    return [Finding(
        id="APP-001", area="Applications", title=f"{len(by_app)} apps hold high-risk application permissions",
        severity="high",
        summary=f"{len(by_app)} applications ({third} third-party) can read or change mail, files, directory or "
                "security configuration tenant-wide, unattended and without MFA. A compromised app secret is equivalent "
                "to a compromised admin.",
        recommendation="Confirm owner and business need for each; reduce to least privilege (e.g. Sites.Selected, "
                       "Exchange RBAC for Applications), remove unused apps, and monitor with App Governance.",
        horizon="Now", effort="Medium", affected=len(by_app), opportunity="Application governance / App Governance (MDCA)",
        items=[{**{k: v for k, v in a.items() if k != "permissions"}, "permissions": ", ".join(sorted(a["permissions"]))}
               for a in sorted(by_app.values(), key=lambda a: (a["origin"] != "Third party", -len(a["permissions"])))],
    )]


def app_credentials(ctx: Context) -> list[Finding]:
    creds = _h(ctx).get("app_credentials")
    if not creds:
        return []
    items = []
    for c in creds:
        start, end = parse_dt(c.get("start")), parse_dt(c.get("end"))
        if not end:
            continue
        issue = None
        if end < ctx.now:
            issue = "Expired - remove"
        elif c["type"] == "secret" and start and (end - start) > timedelta(days=730):
            issue = f"Secret valid {(end - start).days // 365}+ years"
        elif end - ctx.now < timedelta(days=30):
            issue = f"Expires in {(end - ctx.now).days} days"
        if issue:
            items.append({"app": c["app"], "type": c["type"], "credential": c.get("name"), "expires": c.get("end")[:10],
                          "issue": issue})
    if not items:
        return []
    long_lived = sum(1 for i in items if i["issue"].startswith("Secret valid"))
    return [Finding(
        id="APP-002", area="Applications", title=f"App registration credential hygiene ({len(items)} issues)",
        severity="medium" if long_lived else "low",
        summary=f"{long_lived} long-lived client secrets, {sum(1 for i in items if i['issue'].startswith('Expired'))} expired "
                f"credentials left in place and {sum(1 for i in items if i['issue'].startswith('Expires'))} expiring within "
                "30 days.",
        recommendation="Prefer managed identities or workload identity federation; otherwise certificates with <=12 "
                       "month lifetimes in Key Vault. Remove expired credentials and set an app-credential policy.",
        horizon="Next", effort="Low", affected=len(items), opportunity="Application governance", items=items,
    )]


def tenant_app_settings(ctx: Context) -> list[Finding]:
    t = _h(ctx).get("tenant_settings") or {}
    if not t:
        return []
    items = []
    if t.get("users_can_register_apps"):
        items.append({"setting": "Users can register applications", "current": "Yes", "recommended": "No"})
    if t.get("admin_consent_workflow") is False:
        items.append({"setting": "Admin consent request workflow", "current": "Off", "recommended": "On"})
    if t.get("users_can_create_tenants"):
        items.append({"setting": "Users can create new tenants", "current": "Yes", "recommended": "No"})
    if not items:
        return []
    return [Finding(
        id="APP-003", area="Applications", title="Default user permissions allow app and tenant sprawl",
        severity="low",
        summary="; ".join(f"{i['setting']}: {i['current']}" for i in items) + ".",
        recommendation="Restrict app registration and tenant creation to admins and turn on the admin consent workflow "
                       "so users have a governed route for legitimate app requests.",
        horizon="Now", effort="Low", affected=len(items), items=items,
    )]


# -- guests (check 10) ----------------------------------------------------------------------

def guests(ctx: Context) -> list[Finding]:
    out = []
    if ctx.snapshot.get("sign_in_data"):
        stale = []
        for u in ctx.snapshot.get("users", []):
            if u["user_type"] != "Guest" or not u["enabled"]:
                continue
            idle, age = days_since(u.get("last_sign_in"), ctx.now), days_since(u.get("created"), ctx.now)
            if (idle is None and (age or 0) > 30) or (idle is not None and idle > 90):
                stale.append({"guest": u["upn"], "display_name": u["display_name"], "created": (u.get("created") or "")[:10],
                              "last_sign_in": (u.get("last_sign_in") or "never")[:10]})
        if stale:
            total = sum(1 for u in ctx.snapshot.get("users", []) if u["user_type"] == "Guest")
            out.append(Finding(
                id="GST-001", area="Collaboration", title=f"{len(stale)} of {total} guests inactive 90+ days",
                severity="medium",
                summary=f"{len(stale)} guest accounts have not signed in for 90+ days (or never). They often keep Team, "
                        "site and app access long after projects end.",
                recommendation="Remove or disable stale guests after owner confirmation; introduce recurring guest access "
                               "reviews and inactive-guest expiry (Entra ID Governance).",
                horizon="Now", effort="Low", affected=len(stale), opportunity="Identity governance",
                requires="id_governance", items=stale,
            ))
    t = _h(ctx).get("tenant_settings") or {}
    items = []
    if t.get("allow_invites_from") == "everyone":
        items.append({"setting": "Who can invite guests", "current": "Anyone, including guests",
                      "recommended": "Admins and Guest Inviters (or members only)"})
    if t.get("guest_role") == "Same access as members":
        items.append({"setting": "Guest user access", "current": "Same as members", "recommended": "Limited or restricted"})
    if t.get("email_verified_join"):
        items.append({"setting": "Email-verified users can join", "current": "Yes", "recommended": "No"})
    if items:
        out.append(Finding(
            id="GST-002", area="Collaboration", title="Guest invitation and access settings too permissive",
            severity="medium", summary="; ".join(f"{i['setting']}: {i['current']}" for i in items) + ".",
            recommendation="Limit who can invite, restrict guest directory access and align with cross-tenant access "
                           "settings and SharePoint/Teams sharing.",
            horizon="Now", effort="Low", affected=len(items), items=items,
        ))
    return out


# -- email authentication (check 12) ----------------------------------------------------------

def email_dns(ctx: Context) -> list[Finding]:
    domains = _h(ctx).get("email_dns")
    if not domains:
        return []
    items, worst = [], "low"
    for d in domains:
        if d.get("error"):
            continue
        sending = bool(d.get("mx") or d.get("spf"))
        issues = []
        if sending:
            if not d.get("spf_records"):
                issues.append(("high", "No SPF record"))
            elif d["spf_records"] > 1:
                issues.append(("high", f"{d['spf_records']} SPF records (invalid - receivers fail SPF)"))
            elif d.get("spf_all") in ("+all", "?all", None):
                issues.append(("medium", f"SPF ends with {d.get('spf_all') or 'no all mechanism'}"))
            if not d.get("dmarc"):
                issues.append(("high", "No DMARC record"))
            elif d.get("dmarc_policy") == "none":
                issues.append(("medium", "DMARC p=none (monitor only - no protection)"))
            elif d.get("dmarc_pct", 100) < 100:
                issues.append(("low", f"DMARC applies to {d['dmarc_pct']}% of mail"))
            if d.get("dmarc") and not d.get("dmarc_rua"):
                issues.append(("low", "DMARC has no rua reporting address"))
            if d.get("m365_mx") and not d.get("dkim_m365"):
                issues.append(("medium", "DKIM not enabled for Microsoft 365 (selector1/selector2 missing)"))
        else:
            if d.get("dmarc_policy") != "reject":
                issues.append(("low", "Parked domain: publish 'v=spf1 -all' and DMARC p=reject to stop spoofing"))
        for sev, text in issues:
            items.append({"domain": d["domain"], "sends_mail": sending, "issue": text, "severity": sev,
                          "spf": d.get("spf") if isinstance(d.get("spf"), str) else "; ".join(d.get("spf") or []),
                          "dmarc": d.get("dmarc")})
            if ["low", "medium", "high"].index(sev) > ["low", "medium", "high"].index(worst):
                worst = sev
    if not items:
        return []
    return [Finding(
        id="MAIL-001", area="Email", title=f"Email authentication gaps on {len({i['domain'] for i in items})} domains",
        severity=worst,
        summary=f"{len(items)} SPF / DKIM / DMARC issues across the tenant's custom domains. Weak email authentication "
                "lets attackers spoof the organisation to customers, suppliers and staff (invoice fraud).",
        recommendation="Inventory every system that sends as each domain (M365, CRM, ticketing, web forms), align SPF and "
                       "DKIM for each, then move DMARC from p=none to quarantine/reject using aggregate reports. Lock "
                       "down parked domains immediately.",
        horizon="Now", effort="Medium", affected=len(items), opportunity="Email security (DMARC programme)", items=items,
    )]


# -- SharePoint / OneDrive (check 14) -----------------------------------------------------------

def sharepoint(ctx: Context) -> list[Finding]:
    s = _h(ctx).get("sharepoint")
    if not s:
        return []
    items = []
    if s.get("sharingCapability") == "externalUserAndGuestSharing":
        items.append({"setting": "External sharing", "current": "Anyone links (anonymous) allowed tenant-wide",
                      "recommended": "New and existing guests; allow Anyone links only on specific sites, with expiry"})
    if s.get("isLegacyAuthProtocolsEnabled"):
        items.append({"setting": "Legacy authentication to SharePoint", "current": "Allowed", "recommended": "Blocked"})
    if s.get("isResharingByExternalUsersEnabled"):
        items.append({"setting": "Guests can reshare items they don't own", "current": "Yes", "recommended": "No"})
    if s.get("sharingCapability") not in (None, "disabled") and (s.get("sharingDomainRestrictionMode") or "none") == "none":
        items.append({"setting": "Domain allow/block list", "current": "None", "recommended": "Consider for sensitive tenants"})
    if not items:
        return []
    return [Finding(
        id="SPO-001", area="Collaboration", title="SharePoint / OneDrive sharing defaults need tightening",
        severity="high" if any("Anyone" in i["current"] or "Legacy" in i["setting"] for i in items) else "medium",
        summary="; ".join(f"{i['setting']}: {i['current']}" for i in items) + ".",
        recommendation="Set sharing by context: restrictive tenant default, site-level exceptions for collaboration "
                       "sites, link expiry, default link type 'specific people', and tighter rules on sensitive sites.",
        horizon="Next", effort="Medium", affected=len(items), opportunity="Data governance / Copilot readiness",
        items=items,
    )]


# -- devices (check 16) ---------------------------------------------------------------------------

def devices(ctx: Context) -> list[Finding]:
    out = []
    intune = _h(ctx).get("intune_devices")
    if intune:
        noncompliant = [d for d in intune if (d.get("compliance") or "").lower() in ("noncompliant", "ingraceperiod", "error")]
        unencrypted = [d for d in intune if d.get("encrypted") is False and (d.get("os") or "").lower() in ("windows", "macos")]
        stale = [d for d in intune if (days_since(d.get("last_sync"), ctx.now) or 0) > 90]
        items = ([{**d, "issue": "Non-compliant"} for d in noncompliant] + [{**d, "issue": "Not encrypted"} for d in unencrypted]
                 + [{**d, "issue": "No check-in 90+ days"} for d in stale])
        if items:
            pct = 100 * len(noncompliant) / len(intune)
            out.append(Finding(
                id="DEV-001", area="Devices", title=f"Device posture: {pct:.0f}% non-compliant, {len(unencrypted)} unencrypted",
                severity="medium" if pct > 10 or unencrypted else "low",
                summary=f"Of {len(intune)} Intune-managed devices: {len(noncompliant)} non-compliant, {len(unencrypted)} "
                        f"Windows/macOS devices unencrypted, {len(stale)} not checked in for 90+ days.",
                recommendation="Remediate compliance failures, enforce BitLocker/FileVault, retire stale records, then "
                               "require compliant devices in Conditional Access (with Defender for Endpoint risk).",
                horizon="Next", effort="Medium", affected=len(items), opportunity="Modern endpoint management",
                requires="intune",
                items=[{"device": i["name"], "os": f"{i.get('os')} {i.get('os_version') or ''}".strip(),
                        "user": i.get("user"), "issue": i["issue"], "last_sync": (i.get("last_sync") or "")[:10]}
                       for i in items],
            ))
    entra = _h(ctx).get("entra_devices")
    if entra:
        stale = [d for d in entra if d.get("enabled") and (days_since(d.get("last_sign_in"), ctx.now) or 0) > 180]
        if stale:
            out.append(Finding(
                id="DEV-002", area="Devices", title=f"{len(stale)} stale device objects in Entra ID",
                severity="low",
                summary=f"{len(stale)} of {len(entra)} enabled device records have not signed in for 180+ days. Stale "
                        "devices clutter inventory and can satisfy device-based access rules.",
                recommendation="Disable after 90-180 days of inactivity and delete after a further grace period; "
                               "automate the clean-up.",
                horizon="Later", effort="Low", affected=len(stale),
                items=[{"device": d["name"], "os": d.get("os"), "trust": d.get("trust"),
                        "last_sign_in": (d.get("last_sign_in") or "never")[:10]} for d in stale],
            ))
    return out


# -- audit and detection (checks 17, 19) ------------------------------------------------------------

def audit_retention(ctx: Context) -> list[Finding]:
    if not ctx.snapshot.get("skus"):
        return []
    caps = catalog.capabilities(ctx.snapshot)
    if caps.get("audit_premium"):
        return []
    return [Finding(
        id="AUD-001", area="Detection & response", title="Audit log retention limited to 180 days",
        severity="low",
        summary="No Purview Audit (Premium) licensing was found, so most audit records are kept for 180 days. A "
                "compromise discovered later than that cannot be fully reconstructed.",
        recommendation="Agree the required investigation window; extend retention with Audit (Premium) for key users or "
                       "export audit/sign-in logs to Sentinel / Log Analytics / a SIEM. Confirm unified audit logging is on.",
        horizon="Next", effort="Low", affected=0, opportunity="SIEM / log retention (Microsoft Sentinel)",
        requires="audit_premium",
    )]


def risky_users(ctx: Context) -> list[Finding]:
    risky = _h(ctx).get("risky_users")
    if not risky:
        return []
    high = [r for r in risky if (r.get("level") or "").lower() == "high"]
    return [Finding(
        id="DET-001", area="Detection & response",
        title=f"{len(risky)} users flagged at risk by Identity Protection ({len(high)} high)",
        severity="high" if high else "medium",
        summary="These users are still 'at risk' - leaked credentials, anomalous sign-ins or attacker activity were "
                "detected and nobody has remediated or dismissed them.",
        recommendation="Investigate and remediate now (reset password, revoke sessions, confirm/dismiss); then enforce "
                       "risk-based Conditional Access so high user risk forces secure password change automatically.",
        horizon="Now", effort="Low", affected=len(risky), opportunity="Managed detection & response",
        requires="entra_p2",
        items=[{"user": r["user"], "risk_level": r.get("level"), "updated": (r.get("updated") or "")[:10]} for r in risky],
    )]


def incidents(ctx: Context) -> list[Finding]:
    inc = _h(ctx).get("incidents")
    if not inc:
        return []
    stale = [i for i in inc if not i.get("assigned_to") and (days_since(i.get("created"), ctx.now) or 0) > 7]
    serious = [i for i in stale if (i.get("severity") or "").lower() in ("high", "medium")]
    if not stale:
        return []
    by_sev = defaultdict(int)
    for i in stale:
        by_sev[(i.get("severity") or "unknown").lower()] += 1
    return [Finding(
        id="DET-002", area="Detection & response",
        title=f"{len(stale)} Defender XDR incidents unassigned for 7+ days",
        severity="high" if serious else "medium",
        summary=f"{len(inc)} active incidents; {len(stale)} have no owner and are older than a week ("
                + ", ".join(f"{n} {s}" for s, n in by_sev.items()) + "). Signals are produced but nobody is working them.",
        recommendation="Define ownership and an out-of-hours route (who triages, who can disable accounts, isolate "
                       "devices, revoke OAuth grants); consider a managed SOC / MDR service.",
        horizon="Now", effort="Medium", affected=len(stale), opportunity="Managed detection & response (SOC)",
        items=[{"incident": i.get("title"), "severity": i.get("severity"), "created": (i.get("created") or "")[:10]}
               for i in stale],
    )]


# -- licensed but unused (checks 1, 20) ----------------------------------------------------------------

def unused_capabilities(ctx: Context) -> list[Finding]:
    caps = catalog.capabilities(ctx.snapshot)
    h = _h(ctx)
    pols = (ctx.snapshot.get("security") or {}).get("ca_policies") or []
    enabled = [p for p in pols if p["state"] == "enabled"]
    items = []
    if caps.get("entra_p2") and h.get("pim") is not None and not h["pim"].get("eligible"):
        items.append({"capability": "Entra ID P2 - Privileged Identity Management", "seats": caps["entra_p2"],
                      "evidence": "No eligible (just-in-time) role assignments"})
    if caps.get("entra_p2") and pols and not any(p.get("user_risk") or p.get("signin_risk") for p in enabled):
        items.append({"capability": "Entra ID P2 - Identity Protection", "seats": caps["entra_p2"],
                      "evidence": "No risk-based Conditional Access"})
    if caps.get("intune") and h.get("intune_devices") is not None and not h["intune_devices"]:
        items.append({"capability": "Microsoft Intune", "seats": caps["intune"], "evidence": "No managed devices"})
    elif caps.get("intune") and pols and not any(p.get("requires_compliant_device") for p in enabled):
        items.append({"capability": "Microsoft Intune", "seats": caps["intune"],
                      "evidence": "Device compliance not used in Conditional Access"})
    if not items:
        return []
    return [Finding(
        id="CAP-001", area="Security", title="Paid-for security capabilities not deployed",
        severity="medium",
        summary="The tenant is licensed for security features that show no sign of being configured: "
                + "; ".join(f"{i['capability']} ({i['evidence'].lower()})" for i in items) + ".",
        recommendation="Prioritise deploying what is already paid for before buying new tools - typically the fastest "
                       "security uplift available.",
        horizon="Next", effort="Medium", affected=len(items), opportunity="Security licensing value realisation",
        items=items,
    )]


RULES = [app_permissions, app_credentials, tenant_app_settings, guests, email_dns, sharepoint, devices,
         audit_retention, risky_users, incidents, unused_capabilities]
