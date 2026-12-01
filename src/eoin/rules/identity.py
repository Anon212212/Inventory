"""Identity hardening: privileged access, PIM, emergency access, authentication methods, CA design, legacy auth."""

from __future__ import annotations

from datetime import date

from .. import catalog
from ..findings import Finding
from . import Context
from .util import days_since

GA = catalog.GLOBAL_ADMIN_ROLE_TEMPLATE


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _h(ctx: Context) -> dict:
    return ctx.snapshot.get("hardening") or {}


def _users_by_id(ctx: Context) -> dict[str, dict]:
    return {u["id"]: u for u in ctx.snapshot.get("users", [])}


def _activated(ctx: Context) -> set[tuple[str, str]]:
    pim = _h(ctx).get("pim") or {}
    return {(a["principal_id"], a["role_id"]) for a in pim.get("activated", [])}


def _standing(ctx: Context) -> list[dict]:
    """Active privileged assignments that are not just-in-time PIM activations."""
    act = _activated(ctx)
    return [a for a in _h(ctx).get("privileged_roles") or [] if (a["principal_id"], a["role_id"]) not in act]


def emergency_accounts(ctx: Context) -> list[dict]:
    """Heuristic: permanent Global Admins that are cloud-only users on the *.onmicrosoft.com domain."""
    users = _users_by_id(ctx)
    out = []
    for a in _standing(ctx):
        u = users.get(a["principal_id"])
        if a["role_id"] == GA and a["principal_type"] == "user" and u and not u.get("synced") \
                and (u.get("upn") or "").lower().endswith(".onmicrosoft.com"):
            out.append(u)
    return out


def _has_paid_suite(ctx: Context, user: dict) -> bool:
    skus = ctx.sku_by_id
    return any(skus.get(s, {}).get("part_number") in catalog.BASE_SUITES for s in user.get("sku_ids", []))


# -- privileged access (checks 2-4) ---------------------------------------------------

def privileged_access(ctx: Context) -> list[Finding]:
    roles = _h(ctx).get("privileged_roles")
    if not roles:
        return []
    users = _users_by_id(ctx)
    standing = _standing(ctx)
    breakglass = {u["id"] for u in emergency_accounts(ctx)}
    out = []

    synced = [a for a in standing if users.get(a["principal_id"], {}).get("synced")]
    if synced:
        out.append(Finding(
            id="PRIV-001", area="Identity", title=f"{len({a['principal_id'] for a in synced})} admins are synced from on-prem AD",
            severity="high",
            summary=f"{len(synced)} privileged role assignments are held by accounts synchronised from Active Directory. "
                    "A compromise of on-prem AD (or Entra Connect) then becomes a compromise of the cloud tenant.",
            recommendation="Move privileged roles to cloud-only admin accounts (no on-prem dependency) with phishing-"
                           "resistant MFA; keep synced accounts for day-to-day work only.",
            horizon="Now", effort="Medium", affected=len(synced), opportunity="Privileged access hardening",
            items=[{"account": a["principal"], "role": a["role"]} for a in synced],
        ))

    caps = catalog.capabilities(ctx.snapshot)
    pim = _h(ctx).get("pim")
    eligible = (pim or {}).get("eligible", [])
    non_bg = [a for a in standing if a["principal_id"] not in breakglass]
    if non_bg:
        if caps.get("entra_p2"):
            sev, title = ("high", f"{len(non_bg)} standing admin role assignments - PIM licensed but "
                                  + ("not used" if not eligible else "under-used"))
        else:
            sev, title = "medium", f"{len(non_bg)} standing admin role assignments (no PIM)"
        out.append(Finding(
            id="PRIV-002", area="Identity", title=title, severity=sev,
            summary=f"{len(non_bg)} privileged assignments are permanently active ({len(eligible)} eligible via PIM). "
                    "A compromised admin identity already holds the keys; nothing time-limits or audits elevation."
                    + ("" if pim is not None else " PIM data could not be read, so some of these may be PIM activations."),
            recommendation="Make admins eligible rather than active in Privileged Identity Management: time-bound "
                           "activation, phishing-resistant authentication, justification, approval for Tier-0 roles, "
                           "and quarterly access reviews. Keep only the break-glass accounts permanent.",
            horizon="Now" if caps.get("entra_p2") else "Next", effort="Medium", affected=len(non_bg),
            opportunity="Privileged Identity Management deployment", requires="entra_p2",
            items=[{"account": a["principal"], "type": a["principal_type"], "role": a["role"]}
                   for a in sorted(non_bg, key=lambda a: (a["role"], a["principal"] or ""))],
        ))

    licensed_admins = {a["principal_id"]: a for a in standing
                       if a["principal_type"] == "user" and _has_paid_suite(ctx, users.get(a["principal_id"], {}))}
    if licensed_admins:
        out.append(Finding(
            id="PRIV-003", area="Identity", title=f"{len(licensed_admins)} admins use their everyday licensed account",
            severity="medium",
            summary="These privileged accounts also hold mailbox/Office licences, so the same identity that reads email "
                    "and browses the web holds admin rights - one phishing email from a tenant compromise.",
            recommendation="Create separate, unlicensed, cloud-only admin accounts and remove roles from daily accounts.",
            horizon="Now", effort="Low", affected=len(licensed_admins), opportunity="Privileged access hardening",
            items=[{"account": a["principal"], "role": ", ".join(sorted({r["role"] for r in standing
                                                                        if r["principal_id"] == pid}))}
                   for pid, a in licensed_admins.items()],
        ))

    workload = [a for a in standing if a["principal_type"] in ("servicePrincipal", "group")]
    if workload:
        out.append(Finding(
            id="PRIV-004", area="Identity", title=f"{_n(len(workload), 'privileged role')} assigned to apps or groups",
            severity="medium",
            summary="Service principals with directory roles can act without a person or MFA; role-assignable groups "
                    "make the real admin list depend on group membership.",
            recommendation="Confirm owner and purpose for each; replace directory roles with least-privilege API "
                           "permissions or managed identities, and put role-assignable groups under PIM for Groups.",
            horizon="Next", effort="Medium", affected=len(workload), opportunity="Application governance",
            items=[{"principal": a["principal"], "type": a["principal_type"], "role": a["role"]} for a in workload],
        ))
    return out


def emergency_access(ctx: Context) -> list[Finding]:
    if _h(ctx).get("privileged_roles") is None:
        return []
    bg = emergency_accounts(ctx)
    issues = []
    if len(bg) < 2:
        issues.append({"check": "At least two cloud-only *.onmicrosoft.com Global Admin accounts",
                       "result": f"{len(bg)} found"})
    pols = (ctx.snapshot.get("security") or {}).get("ca_policies") or []
    ids = {u["id"] for u in bg}
    for p in pols:
        if p["state"] == "enabled" and p["all_users"] and (p["requires_mfa"] or p["blocks"]) and bg \
                and not ids & set(p.get("exclude_user_ids", [])) and not p.get("exclude_groups"):
            issues.append({"check": "Break-glass excluded from Conditional Access",
                           "result": f"Not excluded from '{p['name']}' - lockout risk"})
    if ctx.snapshot.get("sign_in_data"):
        for u in bg:
            d = days_since(u.get("last_sign_in"), ctx.now)
            if d is None or d > 90:
                issues.append({"check": "Validated in the last 90 days", "result":
                               f"{u['upn']}: {'never signed in' if d is None else f'last sign-in {d} days ago'}"})
    if not issues:
        return []
    return [Finding(
        id="PRIV-005", area="Identity", title="Emergency access (break-glass) accounts not in place or not validated",
        severity="high" if not bg else "medium",
        summary=f"{len(bg)} candidate emergency accounts identified (permanent, cloud-only, *.onmicrosoft.com Global "
                f"Admins); {len(issues)} issues. Without them a Conditional Access or federation mistake can lock "
                "everyone out of the tenant.",
        recommendation="Maintain two cloud-only emergency accounts on the .onmicrosoft.com domain with phishing-resistant "
                       "credentials different from normal admins, excluded from Conditional Access, alerting on every "
                       "sign-in, and test them at least every 90 days.",
        horizon="Now", effort="Low", affected=len(issues), opportunity="Privileged access hardening", items=issues,
    )]


# -- authentication (check 5) -----------------------------------------------------------

def _active_member_upns(ctx: Context) -> set[str]:
    return {(u["upn"] or "").lower() for u in ctx.snapshot.get("users", []) if u["enabled"] and u["user_type"] == "Member"}


def _admin_upns(ctx: Context) -> set[str]:
    upns = {(a["principal"] or "").lower() for a in _h(ctx).get("privileged_roles") or [] if a["principal_type"] == "user"}
    reg = (ctx.snapshot.get("security") or {}).get("mfa_registration") or []
    return upns | {(r["upn"] or "").lower() for r in reg if r.get("is_admin")}


def sms_voice_dependency(ctx: Context) -> list[Finding]:
    reg = (ctx.snapshot.get("security") or {}).get("mfa_registration")
    if not reg:
        return []
    active = _active_member_upns(ctx)
    admins = _admin_upns(ctx)
    phone_only = [r for r in reg if r["methods"] and set(r["methods"]) <= catalog.WEAK_ONLY_METHODS
                  and (not active or (r["upn"] or "").lower() in active)]
    policy = ((_h(ctx).get("auth_methods_policy") or {}).get("methods") or {})
    telephony_on = [m for m in ("Sms", "Voice") if (policy.get(m) or "").lower() == "enabled"]
    if not phone_only:
        return []
    days = (date.fromisoformat(catalog.SMS_VOICE_RETIREMENT_USERS) - ctx.now.date()).days
    return [Finding(
        id="AUTH-001", area="Identity",
        title=f"{len(phone_only)} users rely only on SMS/voice MFA - Microsoft retires it {catalog.SMS_VOICE_RETIREMENT_USERS}",
        severity="high" if days < 180 else "medium",
        summary=f"{len(phone_only)} users (incl. {sum(1 for r in phone_only if (r['upn'] or '').lower() in admins)} admins) "
                f"have only phone-based methods. Microsoft-provided SMS/voice delivery retires on "
                f"{catalog.SMS_VOICE_RETIREMENT_USERS} for most users ({days} days) and "
                f"{catalog.SMS_VOICE_RETIREMENT_ADMINS} for Global Admins and external users. SMS is also phishable."
                + (f" Enabled in the methods policy: {', '.join(telephony_on)}." if telephony_on else ""),
        recommendation="Run a registration campaign to move these users to Microsoft Authenticator / passkeys (use "
                       "Temporary Access Pass to bootstrap), then disable SMS and voice in the Authentication Methods "
                       "policy - or plan a supported customer-managed telephony provider where phones are unavoidable.",
        horizon="Now", effort="Medium", affected=len(phone_only), opportunity="Passwordless / phishing-resistant MFA rollout",
        items=[{"user": r["upn"], "methods": ", ".join(r["methods"]), "admin": (r["upn"] or "").lower() in admins}
               for r in sorted(phone_only, key=lambda r: (r["upn"] or "").lower() not in admins)],
    )]


def admin_phishing_resistant(ctx: Context) -> list[Finding]:
    reg = (ctx.snapshot.get("security") or {}).get("mfa_registration")
    if not reg:
        return []
    admins = _admin_upns(ctx)
    weak = [r for r in reg if (r["upn"] or "").lower() in admins and r["mfa_registered"]
            and not set(r["methods"]) & catalog.PHISHING_RESISTANT_METHODS]
    pols = (ctx.snapshot.get("security") or {}).get("ca_policies") or []
    enforced = any(p["state"] == "enabled" and p.get("include_roles") and p.get("phishing_resistant") for p in pols)
    policy = ((_h(ctx).get("auth_methods_policy") or {}).get("methods") or {})
    fido_off = (policy.get("Fido2") or "enabled").lower() != "enabled" if policy else False
    if not weak and enforced:
        return []
    return [Finding(
        id="AUTH-002", area="Identity",
        title=f"{len(weak)} admins without phishing-resistant MFA" + ("" if enforced else "; not enforced by policy"),
        severity="high",
        summary=f"{len(weak)} privileged users have only phishable methods (push, OTP, SMS). "
                + ("No enabled Conditional Access policy requires a phishing-resistant authentication strength for admin "
                   "roles. " if not enforced else "")
                + ("Passkeys/FIDO2 are disabled in the Authentication Methods policy." if fido_off else ""),
        recommendation="Enable passkeys (FIDO2) / Windows Hello for Business, register them for every admin, then "
                       "enforce the 'Phishing-resistant MFA' authentication strength for all admin roles via Conditional "
                       "Access (and for PIM activation).",
        horizon="Now", effort="Medium", affected=len(weak), opportunity="Passwordless / phishing-resistant MFA rollout",
        requires="entra_p1",
        items=[{"admin": r["upn"], "methods": ", ".join(r["methods"]) or "none"} for r in weak],
    )]


# -- Conditional Access design (check 6) ------------------------------------------------

def ca_design(ctx: Context) -> list[Finding]:
    pols = (ctx.snapshot.get("security") or {}).get("ca_policies")
    if not pols:
        return []
    caps = catalog.capabilities(ctx.snapshot)
    enabled = [p for p in pols if p["state"] == "enabled"]
    items = []
    if caps.get("entra_p2") and not any(p.get("user_risk") or p.get("signin_risk") for p in enabled):
        items.append({"check": "Risk-based policies", "detail": "Entra ID P2 licensed but no enabled policy acts on "
                                                                "user or sign-in risk"})
    if caps.get("intune") and not any(p.get("requires_compliant_device") for p in enabled):
        items.append({"check": "Device trust", "detail": "Intune licensed but no enabled policy requires a compliant or "
                                                         "hybrid-joined device"})
    if not any(p.get("include_roles") and (p["requires_mfa"] or p["blocks"]) for p in enabled):
        items.append({"check": "Privileged identities", "detail": "No enabled policy specifically targets admin roles"})
    for p in enabled:
        if p.get("exclude_roles"):
            items.append({"check": "Role exclusion", "detail": f"'{p['name']}' excludes {len(p['exclude_roles'])} "
                                                               "directory role(s) - all holders bypass it"})
        if p.get("exclude_groups"):
            items.append({"check": "Group exclusion", "detail": f"'{p['name']}' excludes {len(p['exclude_groups'])} "
                                                                "group(s) - confirm owner and review date"})
        if p.get("excluded_users", 0) > 5:
            items.append({"check": "User exclusions", "detail": f"'{p['name']}' excludes {p['excluded_users']} users"})
    if not items:
        return []
    return [Finding(
        id="CA-001", area="Identity", title=f"Conditional Access design gaps ({len(items)})",
        severity="medium",
        summary="The policy set is missing expected building blocks or carries exclusions that silently widen access.",
        recommendation="Restructure into a persona-based baseline (all users, admins, guests, workload identities) "
                       "covering MFA, legacy auth, risk, device trust and sensitive apps; document every exclusion with "
                       "an owner and review date; stage changes in report-only.",
        horizon="Next", effort="Medium", affected=len(items), opportunity="Zero Trust identity deployment",
        requires="entra_p1", items=items,
    )]


# -- legacy authentication in practice (check 7) ----------------------------------------

def legacy_signins(ctx: Context) -> list[Finding]:
    rows = _h(ctx).get("legacy_signins")
    if not rows:
        return []
    ok = [r for r in rows if r["success"]]
    clients = sorted({r["client"] for r in (ok or rows)})
    if ok:
        return [Finding(
            id="AUTH-003", area="Identity", title=f"Legacy authentication still succeeding for {_n(len({r['user'] for r in ok}), 'account')}",
            severity="high",
            summary=f"Successful legacy-protocol sign-ins in the last 7 days via {', '.join(clients)}. These bypass MFA "
                    "and Conditional Access grant controls.",
            recommendation="Identify the owner of each dependency (printers/scanners, line-of-business apps, service "
                           "accounts), move them to modern auth or OAuth SMTP / connectors, then block legacy auth "
                           "(report-only first).",
            horizon="Now", effort="Medium", affected=len(ok), opportunity="Zero Trust identity deployment", items=rows,
        )]
    return [Finding(
        id="AUTH-003", area="Identity", title=f"Failed legacy-auth sign-in attempts against {_n(len({r['user'] for r in rows}), 'account')}",
        severity="medium",
        summary=f"Legacy-protocol attempts in the last 7 days ({', '.join(clients)}) all failed - typical of password "
                "spray. Confirms why legacy auth must stay blocked.",
        recommendation="Keep legacy authentication blocked; check targeted accounts have strong MFA and review "
                       "Identity Protection for related risk.",
        horizon="Next", effort="Low", affected=len(rows), items=rows,
    )]


RULES = [privileged_access, emergency_access, sms_voice_dependency, admin_phishing_resistant, ca_design, legacy_signins]
