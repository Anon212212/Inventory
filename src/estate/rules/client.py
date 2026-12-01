"""Findings from the discovery workshop: client-raised issues, firewall/ISP resilience, provider renewals."""

from __future__ import annotations

from datetime import date

from ..findings import Finding
from . import Context

_LEVEL = {"high": ("high", "Now"), "medium": ("medium", "Next"), "low": ("low", "Later")}


def _d(ctx: Context) -> dict:
    return ctx.discovery or {}


def _date(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def client_issues(ctx: Context) -> list[Finding]:
    out = []
    for n, i in enumerate(_d(ctx).get("issues", []), 1):
        if (i.get("status") or "").lower() == "closed":
            continue
        sev, _ = _LEVEL.get((i.get("impact") or "").lower(), ("medium", "Next"))
        _, horizon = _LEVEL.get((i.get("priority") or i.get("impact") or "").lower(), ("medium", "Next"))
        raised = f" Raised by {i['raised_by']}." if i.get("raised_by") else ""
        out.append(Finding(
            id=f"CLI-{n:03d}", area="Client priorities", title=i["issue"][:120],
            severity=sev,
            summary=f"Issue raised in the discovery workshop ({i.get('area') or 'general'}).{raised}"
                    + (f" {i['notes']}" if i.get("notes") else ""),
            recommendation=i.get("notes") or "Agree an owner and approach with the client; link to related findings.",
            horizon=horizon, effort="Medium", affected=1, opportunity="Client-raised priority",
            items=[{k: v for k, v in i.items() if v}],
        ))
    return out


def firewalls(ctx: Context) -> list[Finding]:
    sites = _d(ctx).get("sites", [])
    today = ctx.now.date()
    items = []
    for s in sites:
        exp = _date(s.get("firewall_support_expiry"))
        fw = " ".join(x for x in (s.get("firewall_vendor"), s.get("firewall_model")) if x)
        if not fw:
            items.append({"site": s["site"], "firewall": "Unknown", "issue": "Firewall not identified"})
        elif exp and exp < today:
            items.append({"site": s["site"], "firewall": fw, "issue": f"Support/licence expired {exp.isoformat()}"})
        elif exp and (exp - today).days <= 180:
            items.append({"site": s["site"], "firewall": fw, "issue": f"Support/licence expires {exp.isoformat()}"})
    if not items:
        return []
    expired = any("expired" in i["issue"] for i in items)
    return [Finding(
        id="NET-001", area="Network", title=f"Firewall support issues at {len({i['site'] for i in items})} sites",
        severity="high" if expired else "medium",
        summary="; ".join(f"{i['site']}: {i['firewall']} - {i['issue']}" for i in items) + ". An unsupported "
                "firewall gets no security updates or threat-intelligence feeds and is a common initial access point.",
        recommendation="Renew or replace out-of-support firewalls, confirm firmware is current, and review remote-access "
                       "(VPN) exposure. Consider consolidating onto a managed firewall / SASE service.",
        horizon="Now" if expired else "Next", effort="Medium", affected=len(items),
        opportunity="Network & firewall refresh / managed firewall", items=items,
    )]


def connectivity(ctx: Context) -> list[Finding]:
    sites = _d(ctx).get("sites", [])
    single = [s for s in sites if s.get("isp") and not s.get("backup_link")]
    if not single:
        return []
    return [Finding(
        id="NET-002", area="Network", title=f"{len(single)} sites rely on a single internet connection",
        severity="medium",
        summary="With Microsoft 365 and cloud apps, losing the internet line stops work: "
                + ", ".join(f"{s['site']} ({s['isp']}{', ' + str(s['bandwidth']) if s.get('bandwidth') else ''})"
                            for s in single) + ".",
        recommendation="Add a diverse backup link (different carrier / technology, e.g. 5G or FTTP) with automatic "
                       "failover, sized for critical services.",
        horizon="Next", effort="Medium", affected=len(single), opportunity="Connectivity / SD-WAN",
        items=[{"site": s["site"], "isp": s["isp"], "bandwidth": s.get("bandwidth"), "users": s.get("users")} for s in single],
    )]


def provider_renewals(ctx: Context) -> list[Finding]:
    today = ctx.now.date()
    soon, unhappy = [], []
    for p in _d(ctx).get("providers", []):
        end = _date(p.get("contract_end"))
        if end and 0 <= (end - today).days <= 180:
            soon.append({"service": p["service"], "provider": p.get("provider"), "contract_end": end.isoformat(),
                         "satisfaction": p.get("satisfaction")})
        try:
            sat = int(p.get("satisfaction") or 0)
        except (TypeError, ValueError):
            sat = 0
        if 0 < sat <= 2:
            unhappy.append({"service": p["service"], "provider": p.get("provider"), "satisfaction": sat,
                            "notes": p.get("notes")})
    out = []
    if soon:
        out.append(Finding(
            id="PRV-001", area="Providers", title=f"{len(soon)} provider contracts renew within 6 months",
            severity="info",
            summary="Upcoming renewals: " + ", ".join(f"{s['service']} ({s['provider'] or '?'}, {s['contract_end']})"
                                                       for s in soon) + ". Renewals are the natural point to change.",
            recommendation="Align the roadmap with these dates; review requirements and alternatives at least 90 days "
                           "before each renewal.",
            horizon="Now", effort="Low", affected=len(soon), opportunity="Contract renewal / consolidation", items=soon,
        ))
    if unhappy:
        out.append(Finding(
            id="PRV-002", area="Providers", title=f"Client dissatisfied with {len(unhappy)} providers",
            severity="medium",
            summary="Rated 1-2 out of 5: " + ", ".join(f"{u['service']} ({u['provider'] or '?'})" for u in unhappy) + ".",
            recommendation="Understand the root cause (service levels, responsiveness, cost) and include replacement or "
                           "improvement options in the proposal.",
            horizon="Next", effort="Low", affected=len(unhappy), opportunity="Service transition", items=unhappy,
        ))
    return out


RULES = [client_issues, firewalls, connectivity, provider_renewals]
