"""Identity & security posture rules (Entra ID / M365)."""

from __future__ import annotations

from ..findings import Finding
from . import Context


def _sec(ctx: Context) -> dict:
    return ctx.snapshot.get("security") or {}


def _enabled_member_upns(ctx: Context) -> set[str]:
    return {(u["upn"] or "").lower() for u in ctx.snapshot.get("users", [])
            if u["enabled"] and u["user_type"] == "Member"}


def _enforces_mfa_for_all(ctx: Context) -> bool:
    sec = _sec(ctx)
    if sec.get("security_defaults"):
        return True
    return any(p["state"] == "enabled" and p["requires_mfa"] and p["all_users"] and p["all_apps"]
               for p in sec.get("ca_policies") or [])


def _blocks_legacy(ctx: Context) -> bool:
    sec = _sec(ctx)
    if sec.get("security_defaults"):
        return True
    return any(p["state"] == "enabled" and p["blocks"] and p["legacy_clients"] and p["all_users"]
               for p in sec.get("ca_policies") or [])


def secure_score(ctx: Context) -> list[Finding]:
    ss = _sec(ctx).get("secure_score")
    if not ss or not ss.get("max"):
        return []
    pct = 100 * float(ss["current"]) / float(ss["max"])
    peers = ss.get("comparatives") or {}
    peer_txt = ""
    for basis, avg in peers.items():
        if avg is not None:
            peer_txt += f" {basis} average: {float(avg):.0f}."
    if pct >= 70:
        severity, horizon = "info", "Later"
    elif pct >= 50:
        severity, horizon = "medium", "Next"
    else:
        severity, horizon = "high", "Next"
    items = [{"improvement_action": g["title"], "category": g.get("category"), "points_available": g["gap"],
              "user_impact": g.get("user_impact"), "implementation_cost": g.get("implementation_cost")}
             for g in ss.get("top_gaps", [])]
    return [Finding(
        id="SEC-001", area="Security", title=f"Microsoft Secure Score {pct:.0f}%",
        severity=severity,
        summary=f"Secure Score is {float(ss['current']):.0f} of {float(ss['max']):.0f} ({pct:.0f}%).{peer_txt} "
                f"Top {len(items)} improvement actions listed in the detail.",
        recommendation="Work through the highest-value, low-user-impact improvement actions first; set a target score "
                       "(e.g. 70%+) and track monthly.",
        horizon=horizon, effort="Medium", affected=len(items),
        opportunity="Security posture uplift / managed security service", items=items,
    )]


def mfa_enforcement(ctx: Context) -> list[Finding]:
    if not (ctx.section_ok("security_defaults") or ctx.section_ok("conditional_access")):
        return []
    if _enforces_mfa_for_all(ctx):
        return []
    pols = _sec(ctx).get("ca_policies") or []
    partial = [p for p in pols if p["requires_mfa"]]
    return [Finding(
        id="SEC-002", area="Security", title="MFA is not enforced for all users",
        severity="critical",
        summary="Neither Security Defaults nor an enabled Conditional Access policy requires MFA for all users and apps."
                + (f" {len(partial)} narrower/report-only MFA policies exist." if partial else ""),
        recommendation="Enforce MFA for all users via Conditional Access (phishing-resistant for admins), with "
                       "break-glass accounts excluded and monitored.",
        horizon="Now", effort="Medium", affected=len(_enabled_member_upns(ctx)),
        opportunity="Zero Trust identity deployment",
        items=[{"policy": p["name"], "state": p["state"], "all_users": p["all_users"], "all_apps": p["all_apps"]} for p in partial],
    )]


def legacy_auth(ctx: Context) -> list[Finding]:
    if not (ctx.section_ok("security_defaults") or ctx.section_ok("conditional_access")):
        return []
    if _blocks_legacy(ctx):
        return []
    return [Finding(
        id="SEC-003", area="Security", title="Legacy authentication is not blocked",
        severity="high",
        summary="No enabled policy blocks legacy authentication protocols (IMAP/POP/SMTP AUTH/ActiveSync basic auth), "
                "which bypass MFA and are the main vector for password-spray attacks.",
        recommendation="Review sign-in logs for legacy clients, then enable a Conditional Access policy blocking legacy "
                       "authentication for all users.",
        horizon="Now", effort="Low", affected=len(_enabled_member_upns(ctx)),
        opportunity="Zero Trust identity deployment",
    )]


def mfa_registration(ctx: Context) -> list[Finding]:
    reg = _sec(ctx).get("mfa_registration")
    if not reg:
        return []
    active = _enabled_member_upns(ctx)
    rows = [r for r in reg if (r["upn"] or "").lower() in active] if active else reg
    findings = []
    admins = [r for r in rows if r["is_admin"] and not r["mfa_registered"]]
    if admins:
        findings.append(Finding(
            id="SEC-004", area="Security", title="Administrators without MFA registered",
            severity="critical",
            summary=f"{len(admins)} accounts holding admin roles have no MFA method registered.",
            recommendation="Register phishing-resistant MFA (FIDO2/passkeys) for every admin immediately; move to "
                           "separate cloud-only admin accounts and PIM for just-in-time elevation.",
            horizon="Now", effort="Low", affected=len(admins),
            opportunity="Privileged access hardening",
            items=[{"user": r["upn"], "methods": ", ".join(r["methods"]) or "none"} for r in admins],
        ))
    missing = [r for r in rows if not r["mfa_registered"]]
    if rows and missing:
        pct = 100 * (len(rows) - len(missing)) / len(rows)
        findings.append(Finding(
            id="SEC-005", area="Security", title=f"{len(missing)} users not registered for MFA ({pct:.0f}% coverage)",
            severity="high" if pct < 90 else "medium",
            summary=f"Only {pct:.0f}% of active member accounts have an MFA method registered.",
            recommendation="Run a registration campaign (Entra ID registration campaign / Authenticator nudge) "
                           "ahead of enforcement; target passwordless where possible.",
            horizon="Now", effort="Medium", affected=len(missing),
            opportunity="Zero Trust identity deployment / user adoption",
            items=[{"user": r["upn"], "user_type": r.get("user_type")} for r in missing],
        ))
    return findings


def global_admins(ctx: Context) -> list[Finding]:
    gas = _sec(ctx).get("global_admins")
    if gas is None:
        return []
    n = len(gas)
    if 2 <= n <= 4:
        return []
    if n < 2:
        return [Finding(
            id="SEC-006", area="Security", title="Only one Global Administrator",
            severity="medium",
            summary="A single Global Administrator is a lock-out risk.",
            recommendation="Create two cloud-only, monitored break-glass accounts with phishing-resistant credentials.",
            horizon="Now", effort="Low", affected=n, items=[{"account": a} for a in gas],
        )]
    return [Finding(
        id="SEC-006", area="Security", title=f"{n} permanent Global Administrators",
        severity="high" if n > 8 else "medium",
        summary=f"{n} accounts hold Global Administrator permanently (Microsoft recommends fewer than 5).",
        recommendation="Reduce to 2-4 (including break-glass), delegate least-privilege roles, and use PIM for "
                       "just-in-time elevation (requires Entra ID P2).",
        horizon="Now", effort="Medium", affected=n,
        opportunity="Privileged access hardening / Entra ID P2", items=[{"account": a} for a in gas],
    )]


def ca_hygiene(ctx: Context) -> list[Finding]:
    pols = _sec(ctx).get("ca_policies")
    if pols is None:
        return []
    if not pols:
        if _sec(ctx).get("security_defaults"):
            return [Finding(
                id="SEC-007", area="Security", title="Relying on Security Defaults (no Conditional Access)",
                severity="low",
                summary="Security Defaults provide a baseline but cannot do device compliance, location, risk-based "
                        "or app-specific controls.",
                recommendation="Design a Conditional Access baseline (persona-based) and migrate off Security Defaults.",
                horizon="Next", effort="Medium", opportunity="Zero Trust identity deployment",
            )]
        return []
    not_enforced = [p for p in pols if p["state"] != "enabled"]
    if not not_enforced:
        return []
    return [Finding(
        id="SEC-007", area="Security", title=f"{len(not_enforced)} Conditional Access policies not enforced",
        severity="low",
        summary=f"{len(not_enforced)} of {len(pols)} policies are disabled or report-only.",
        recommendation="Review report-only impact in the sign-in logs and either enforce or delete stale policies.",
        horizon="Next", effort="Low", affected=len(not_enforced), opportunity="Zero Trust identity deployment",
        items=[{"policy": p["name"], "state": p["state"]} for p in not_enforced],
    )]


RULES = [secure_score, mfa_enforcement, legacy_auth, mfa_registration, global_admins, ca_hygiene]
