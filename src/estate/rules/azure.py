"""Azure rules: cost optimisation, security posture, resilience, lifecycle and AI governance."""

from __future__ import annotations

from collections import Counter, defaultdict

from .. import azure_catalog as ac
from ..findings import Finding
from . import Context
from .util import money


def _az(ctx: Context, key: str) -> list[dict]:
    return ctx.azure.get(key) or []


def _sub_names(ctx: Context) -> dict[str, str]:
    return {s["id"].lower(): s.get("name") or s["id"] for s in _az(ctx, "subscriptions")}


def _sub(ctx: Context, sid: str | None) -> str:
    return _sub_names(ctx).get((sid or "").lower(), sid or "")


def _advisor_cost(ctx: Context) -> tuple[list[dict], list[dict]]:
    """Split Advisor cost recommendations into commitments (reservations / savings plans) and waste."""
    commit, waste = [], []
    for r in _az(ctx, "advisor"):
        if (r.get("category") or "").lower() != "cost":
            continue
        annual = r.get("annualSavings") or ((r.get("savings") or 0) * 12)
        rec = {**r, "monthly": round((annual or 0) / 12, 2)}
        text = f"{r.get('problem', '')} {r.get('solution', '')}".lower()
        (commit if ("reserv" in text or "savings plan" in text) else waste).append(rec)
    return commit, waste


# -- cost ------------------------------------------------------------------------

def advisor_waste(ctx: Context) -> list[Finding]:
    _, waste = _advisor_cost(ctx)
    if not waste:
        return []
    saving = sum(r["monthly"] for r in waste)
    by_problem: dict[str, dict] = {}
    for r in waste:
        g = by_problem.setdefault(r["problem"], {"recommendation": r["problem"], "action": r["solution"],
                                                 "resources": 0, "monthly_saving": 0.0})
        g["resources"] += 1
        g["monthly_saving"] = round(g["monthly_saving"] + r["monthly"], 2)
    items = sorted(by_problem.values(), key=lambda g: -g["monthly_saving"])
    items += [{"recommendation": r["problem"], "action": r["solution"], "resource": r.get("impactedValue"),
               "subscription": _sub(ctx, r.get("subscriptionId")), "monthly_saving": r["monthly"]}
              for r in sorted(waste, key=lambda r: -r["monthly"])]
    return [Finding(
        id="AZ-COST-001", area="Azure Cost", title="Azure Advisor right-sizing and idle-resource savings",
        severity="high" if saving > 1000 else "medium",
        summary=f"Advisor flags {len(waste)} under-used or idle resources (right-size / shut down / delete), "
                f"worth ~{money(saving, ctx.currency)}/month.",
        recommendation="Validate with workload owners, then right-size or shut down. Put auto-shutdown on dev/test and "
                       "a monthly FinOps review in place so it doesn't creep back.",
        horizon="Now", effort="Medium", affected=len(waste), monthly_saving=round(saving, 2),
        opportunity="Azure cost optimisation / FinOps service", items=items,
    )]


def advisor_commitments(ctx: Context) -> list[Finding]:
    commit, _ = _advisor_cost(ctx)
    if not commit:
        return []
    ri = sum(r["monthly"] for r in commit if "reserv" in (r["problem"] + r["solution"]).lower())
    sp = sum(r["monthly"] for r in commit if "savings plan" in (r["problem"] + r["solution"]).lower())
    saving = max(ri, sp)  # reservations and savings plans cover the same usage - don't add them up
    return [Finding(
        id="AZ-COST-002", area="Azure Cost", title="Reservation / savings plan coverage opportunity",
        severity="medium",
        summary=f"Advisor recommends {len(commit)} commitment purchases. Best single option saves "
                f"~{money(saving, ctx.currency)}/month (reservations ~{money(ri, ctx.currency)}, savings plans "
                f"~{money(sp, ctx.currency)} - alternatives, not cumulative).",
        recommendation="Right-size first, then commit: reservations for stable VM/SQL estates, a compute savings plan "
                       "for the flexible remainder. Align term to the customer's migration roadmap.",
        horizon="Next", effort="Low", affected=len(commit), monthly_saving=round(saving, 2),
        opportunity="Azure cost optimisation / FinOps service",
        items=[{"recommendation": r["problem"], "detail": r["impactedValue"], "term": r.get("term"),
                "subscription": _sub(ctx, r.get("subscriptionId")), "monthly_saving": r["monthly"]}
               for r in sorted(commit, key=lambda r: -r["monthly"])],
    )]


def orphaned_resources(ctx: Context) -> list[Finding]:
    # Skip anything Advisor already prices in AZ-COST-001 so savings aren't counted twice.
    _, waste = _advisor_cost(ctx)
    advised = {(r.get("resourceId") or "").lower() for r in waste}
    items = []
    for d in _az(ctx, "unattached_disks"):
        if d["id"].lower() in advised:
            continue
        price = ac.DISK_GB_MONTH.get((d.get("sku") or "").lower(), 0.075)
        items.append({"type": "Unattached disk", "name": d["name"], "detail": f"{d.get('sku')} {d.get('sizeGb')} GB",
                      "resource_group": d.get("resourceGroup"), "subscription": _sub(ctx, d.get("subscriptionId")),
                      "monthly_cost": round(price * (d.get("sizeGb") or 0), 2)})
    for ip in _az(ctx, "public_ips"):
        if not ip.get("attached") and ip["id"].lower() not in advised:
            items.append({"type": "Unused public IP", "name": ip["name"], "detail": f"{ip.get('sku')} {ip.get('ip') or ''}",
                          "resource_group": ip.get("resourceGroup"), "subscription": _sub(ctx, ip.get("subscriptionId")),
                          "monthly_cost": ac.PUBLIC_IP_MONTH})
    for p in _az(ctx, "app_service_plans"):
        if p.get("sites") == 0:
            cost = ac.APP_SERVICE_PLAN_MONTH.get((p.get("tier") or "").lower().replace(" ", ""), 0)
            if cost:
                items.append({"type": "Empty App Service plan", "name": p["name"], "detail": f"{p.get('tier')} {p.get('sku')}",
                              "resource_group": p.get("resourceGroup"), "subscription": _sub(ctx, p.get("subscriptionId")),
                              "monthly_cost": cost})
    for lb in _az(ctx, "load_balancers"):
        if not lb.get("backendPools") and (lb.get("sku") or "").lower() == "standard":
            items.append({"type": "Load balancer with no backends", "name": lb["name"], "detail": lb.get("sku"),
                          "resource_group": lb.get("resourceGroup"), "subscription": _sub(ctx, lb.get("subscriptionId")),
                          "monthly_cost": 18.0})
    if not items:
        return []
    saving = sum(i["monthly_cost"] for i in items)
    counts = Counter(i["type"] for i in items)
    return [Finding(
        id="AZ-COST-003", area="Azure Cost", title=f"{len(items)} orphaned Azure resources still billing",
        severity="medium",
        summary=", ".join(f"{n} {t.lower()}{'s' if n > 1 else ''}" for t, n in counts.items())
                + f" - ~{money(saving, ctx.currency)}/month (indicative list prices).",
        recommendation="Snapshot anything that may be needed, then delete. Add a tagging policy (owner, environment) "
                       "and a scheduled orphan-resource report.",
        horizon="Now", effort="Low", affected=len(items),
        monthly_saving=round(saving, 2),
        opportunity="Azure cost optimisation / FinOps service",
        items=sorted(items, key=lambda i: -i["monthly_cost"]),
    )]


def stopped_vms(ctx: Context) -> list[Finding]:
    stopped = [v for v in _az(ctx, "vms") if (v.get("powerState") or "").lower() == "powerstate/stopped"]
    dealloc = [v for v in _az(ctx, "vms") if (v.get("powerState") or "").lower() == "powerstate/deallocated"]
    out = []
    if stopped:
        out.append(Finding(
            id="AZ-COST-004", area="Azure Cost", title=f"{len(stopped)} VMs stopped but not deallocated",
            severity="medium",
            summary="These VMs were shut down from inside the OS, so compute is still billed in full.",
            recommendation="Deallocate from the portal/automation (or delete if no longer needed) and use auto-shutdown "
                           "schedules.",
            horizon="Now", effort="Low", affected=len(stopped), opportunity="Azure cost optimisation / FinOps service",
            items=[{"vm": v["name"], "size": v.get("size"), "resource_group": v.get("resourceGroup"),
                    "subscription": _sub(ctx, v.get("subscriptionId"))} for v in stopped],
        ))
    if dealloc:
        out.append(Finding(
            id="AZ-COST-005", area="Azure Cost", title=f"{len(dealloc)} deallocated VMs to review",
            severity="low",
            summary="Deallocated VMs don't pay for compute but still pay for disks and reserved IPs; long-term stopped "
                    "VMs are usually forgotten.",
            recommendation="Confirm with owners; delete (keeping a snapshot) or document why they are kept.",
            horizon="Next", effort="Low", affected=len(dealloc), opportunity="Azure governance",
            items=[{"vm": v["name"], "size": v.get("size"), "resource_group": v.get("resourceGroup"),
                    "subscription": _sub(ctx, v.get("subscriptionId"))} for v in dealloc],
        ))
    return out


def hybrid_benefit(ctx: Context) -> list[Finding]:
    vms = [v for v in _az(ctx, "vms")
           if (v.get("osType") or "").lower() == "windows" and not v.get("licenseType")
           and "desktop" not in (v.get("imagePublisher") or "").lower()
           and (v.get("priority") or "").lower() != "spot"]
    if not vms:
        return []
    return [Finding(
        id="AZ-COST-006", area="Azure Cost", title=f"Azure Hybrid Benefit not applied to {len(vms)} Windows VMs",
        severity="medium",
        summary="These Windows Server VMs pay for the Windows licence by the hour. If the customer owns Windows Server "
                "licences with Software Assurance (or subscriptions), Hybrid Benefit removes that charge (typically "
                "~35-45% of the VM price).",
        recommendation="Confirm Windows Server/SQL licence entitlement with Software Assurance, then enable Azure Hybrid "
                       "Benefit (can be enforced with Azure Policy).",
        horizon="Next", effort="Low", affected=len(vms), opportunity="Licensing advisory / Azure Hybrid Benefit",
        items=[{"vm": v["name"], "size": v.get("size"), "os": v.get("osName") or v.get("imageSku"),
                "subscription": _sub(ctx, v.get("subscriptionId"))} for v in vms],
    )]


# -- security ----------------------------------------------------------------------

def defender_score(ctx: Context) -> list[Finding]:
    scores = [s for s in _az(ctx, "defender_scores") if s.get("max")]
    if not scores:
        return []
    cur, mx = sum(s["current"] for s in scores), sum(s["max"] for s in scores)
    pct = 100 * cur / mx
    if pct >= 75:
        return []
    top = [a for a in _az(ctx, "defender_assessments") if (a.get("severity") or "").lower() == "high"][:15]
    return [Finding(
        id="AZ-SEC-001", area="Azure Security", title=f"Defender for Cloud secure score {pct:.0f}%",
        severity="high" if pct < 50 else "medium",
        summary=f"Combined secure score across {len(scores)} subscriptions is {pct:.0f}%. "
                f"{len(_az(ctx, 'defender_assessments'))} recommendation types are unhealthy, {len(top)} rated high.",
        recommendation="Work the high-severity recommendations first (endpoint protection, vulnerability assessment, "
                       "MFA on subscription owners, public network exposure); assign owners and track monthly.",
        horizon="Next", effort="Medium", affected=sum(a.get("resources", 0) for a in _az(ctx, "defender_assessments")),
        opportunity="Azure security posture uplift / managed security service",
        items=[{"recommendation": s.get("recommendation"), "severity": s.get("severity"), "unhealthy_resources": s.get("resources")}
               for s in _az(ctx, "defender_assessments")[:40]],
    )]


def defender_plans(ctx: Context) -> list[Finding]:
    plans = _az(ctx, "defender_plans")
    if not ctx.azure_ok("defender_plans") or not plans:
        return []
    tier = {(p["subscriptionId"].lower(), p["plan"]): (p.get("tier") or "").lower() for p in plans}
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for r in _az(ctx, "resource_summary"):
        counts[(r["subscriptionId"].lower(), r["type"])] += r.get("count_", 0)
    items = []
    for sub in _az(ctx, "subscriptions"):
        sid = sub["id"].lower()
        for plan, (label, types) in ac.DEFENDER_PLANS.items():
            n = sum(counts.get((sid, t), 0) for t in types)
            if n and tier.get((sid, plan), "free") != "standard":
                items.append({"subscription": sub.get("name"), "plan": label, "unprotected_resources": n})
    if not items:
        return []
    return [Finding(
        id="AZ-SEC-002", area="Azure Security", title="Workloads not covered by Defender for Cloud plans",
        severity="high" if any(i["plan"] == "Defender for Servers" for i in items) else "medium",
        summary=f"{sum(i['unprotected_resources'] for i in items)} resources across {len({i['subscription'] for i in items})} "
                f"subscriptions have no Defender plan (no threat detection, vulnerability assessment or EDR integration).",
        recommendation="Enable Defender for Servers (P1 minimum, P2 for file integrity / vulnerability management) and "
                       "the storage, SQL and Key Vault plans for production; send alerts to the SOC/SIEM.",
        horizon="Now", effort="Low", affected=len(items),
        opportunity="Defender for Cloud deployment / managed SOC", items=items,
    )]


def exposed_management_ports(ctx: Context) -> list[Finding]:
    rules = [r for r in _az(ctx, "nsg_open_rules") if r.get("in_use")]
    if not rules:
        return []
    services = Counter(s for r in rules for s in r["services"])
    return [Finding(
        id="AZ-SEC-003", area="Azure Security", title="Management ports open to the internet",
        severity="critical" if services.get("RDP") or services.get("SSH") else "high",
        summary=f"{len(rules)} NSG rules allow inbound " + ", ".join(f"{s} ({n})" for s, n in services.items())
                + " from any source. These are among the most attacked services on the internet.",
        recommendation="Remove the rules; use Azure Bastion or just-in-time VM access (Defender for Servers) for admin "
                       "access, and Private Endpoints for databases.",
        horizon="Now", effort="Low", affected=len(rules), opportunity="Azure network security hardening",
        items=[{"nsg": r["nsg"], "rule": r["rule"], "services": ", ".join(r["services"]),
                "ports": ", ".join(map(str, r["ports"])), "resource_group": r.get("resourceGroup"),
                "subscription": _sub(ctx, r.get("subscriptionId"))} for r in rules],
    )]


def storage_hygiene(ctx: Context) -> list[Finding]:
    items = []
    for s in _az(ctx, "storage_accounts"):
        issues = []
        if s.get("publicBlob") is True:
            issues.append("anonymous blob access allowed")
        if s.get("httpsOnly") is False:
            issues.append("HTTP allowed")
        if (s.get("minTls") or "TLS1_2") in ("TLS1_0", "TLS1_1"):
            issues.append(f"minimum {s['minTls']}")
        if issues:
            items.append({"storage_account": s["name"], "issues": "; ".join(issues),
                          "public_network": s.get("publicNetwork") or "Enabled", "resource_group": s.get("resourceGroup"),
                          "subscription": _sub(ctx, s.get("subscriptionId"))})
    if not items:
        return []
    return [Finding(
        id="AZ-SEC-004", area="Azure Security", title=f"{len(items)} storage accounts with insecure settings",
        severity="high" if any("anonymous" in i["issues"] for i in items) else "medium",
        summary="Storage accounts allow anonymous blob access, unencrypted HTTP or legacy TLS - a common source of "
                "data leaks.",
        recommendation="Disable anonymous blob access and shared-key auth where possible, enforce HTTPS + TLS 1.2, and "
                       "enforce it with Azure Policy.",
        horizon="Now", effort="Low", affected=len(items), opportunity="Azure security posture uplift", items=items,
    )]


# -- resilience / lifecycle ---------------------------------------------------------

def vm_backup(ctx: Context) -> list[Finding]:
    if not ctx.azure_ok("backup"):
        return []
    protected = {b["vmId"] for b in _az(ctx, "backup_items") if (b.get("protectionState") or "").lower() != "protectionstopped"}
    vms = [v for v in _az(ctx, "vms") if v["id"].lower() not in protected and (v.get("priority") or "").lower() != "spot"]
    if not vms:
        return []
    total = len(_az(ctx, "vms"))
    return [Finding(
        id="AZ-RES-001", area="Azure Resilience", title=f"{len(vms)} of {total} VMs have no Azure Backup",
        severity="high" if len(vms) > total * 0.25 else "medium",
        summary="No Recovery Services vault protects these VMs (third-party backup may exist - confirm). Without "
                "backup there is no recovery from ransomware, deletion or corruption.",
        recommendation="Confirm the backup tool of record; otherwise enable Azure Backup with an immutable, "
                       "soft-delete-protected vault and define RPO/RTO per workload. Consider Azure Site Recovery for "
                       "tier-1 systems.",
        horizon="Now", effort="Medium", affected=len(vms), opportunity="Backup & DR / BCDR service",
        items=[{"vm": v["name"], "power_state": (v.get("powerState") or "").replace("PowerState/", ""),
                "resource_group": v.get("resourceGroup"), "subscription": _sub(ctx, v.get("subscriptionId"))} for v in vms],
    )]


def end_of_life_os(ctx: Context) -> list[Finding]:
    today = ctx.now.date()
    items = []
    for v in _az(ctx, "vms"):
        m = ac.match_eol(v.get("osType"), v.get("osName"), v.get("osVersion"), v.get("imageOffer"), v.get("imageSku"))
        if not m:
            continue
        label, eol, note = m
        days = (eol - today).days
        if days > ac.APPROACHING_DAYS:
            continue
        items.append({"vm": v["name"], "os": label, "end_of_support": eol.isoformat(),
                      "status": "End of support" if days < 0 else f"Ends in {days} days", "note": note,
                      "resource_group": v.get("resourceGroup"), "subscription": _sub(ctx, v.get("subscriptionId"))})
    if not items:
        return []
    eol_n = sum(1 for i in items if i["status"] == "End of support")
    oses = Counter(i["os"] for i in items)
    return [Finding(
        id="AZ-LC-001", area="Azure Lifecycle", title=f"{len(items)} VMs on end-of-life or soon-unsupported OS",
        severity="high" if eol_n else "medium",
        summary=f"{eol_n} VMs run an OS with no security updates and {len(items) - eol_n} reach end of support within "
                f"12 months: " + ", ".join(f"{o} ({n})" for o, n in oses.most_common()) + ".",
        recommendation="Plan in-place upgrades or rebuilds (or app modernisation to PaaS); buy ESUs / vendor extended "
                       "support only as a bridge.",
        horizon="Next", effort="High", affected=len(items), opportunity="Server modernisation / migration programme",
        items=sorted(items, key=lambda i: i["end_of_support"]),
    )]


def retired_services(ctx: Context) -> list[Finding]:
    items = []
    label, date_, action = ac.RETIREMENTS["basic_public_ip"]
    items += [{"item": label, "name": ip["name"], "retired": date_, "action": action,
               "subscription": _sub(ctx, ip.get("subscriptionId"))}
              for ip in _az(ctx, "public_ips") if (ip.get("sku") or "").lower() == "basic"]
    label, date_, action = ac.RETIREMENTS["basic_load_balancer"]
    items += [{"item": label, "name": lb["name"], "retired": date_, "action": action,
               "subscription": _sub(ctx, lb.get("subscriptionId"))}
              for lb in _az(ctx, "load_balancers") if (lb.get("sku") or "").lower() == "basic"]
    label, date_, action = ac.RETIREMENTS["unmanaged_disks"]
    items += [{"item": label, "name": v["name"], "retired": date_, "action": action,
               "subscription": _sub(ctx, v.get("subscriptionId"))} for v in _az(ctx, "vms") if v.get("unmanagedDisk")]
    label, date_, action = ac.RETIREMENTS["classic"]
    items += [{"item": label, "name": f"{r['count_']} x {r['type']}", "retired": date_, "action": action,
               "subscription": _sub(ctx, r.get("subscriptionId"))}
              for r in _az(ctx, "resource_summary") if r["type"].startswith("microsoft.classic")]
    if not items:
        return []
    kinds = Counter(i["item"] for i in items)
    return [Finding(
        id="AZ-LC-002", area="Azure Lifecycle", title="Resources on retired Azure services",
        severity="high",
        summary="Microsoft has retired: " + ", ".join(f"{k} ({n})" for k, n in kinds.items())
                + ". These are unsupported and can stop working or be force-migrated.",
        recommendation="Upgrade to the supported equivalents now (Standard SKU IPs/load balancers, managed disks, "
                       "ARM resources) - usually a short, low-risk project.",
        horizon="Now", effort="Medium", affected=len(items), opportunity="Azure remediation project", items=items,
    )]


# -- AI --------------------------------------------------------------------------------

def azure_ai_governance(ctx: Context) -> list[Finding]:
    svcs = _az(ctx, "ai_services")
    if not svcs:
        return []
    out = []
    risky = []
    for s in svcs:
        issues = []
        if (s.get("publicNetwork") or "enabled").lower() == "enabled":
            issues.append("public network access")
        if s["type"] == "microsoft.cognitiveservices/accounts" and not s.get("localAuthDisabled"):
            issues.append("API key auth enabled")
        if issues:
            risky.append({"service": s["name"], "kind": s.get("kind") or s["type"].split("/")[-1],
                          "issues": ", ".join(issues), "subscription": _sub(ctx, s.get("subscriptionId"))})
    if risky:
        out.append(Finding(
            id="AZ-AI-001", area="Azure AI", title=f"{len(risky)} Azure AI services exposed or using API keys",
            severity="medium",
            summary="AI services reachable from the internet and/or accepting shared API keys - keys get embedded in "
                    "apps and scripts and are hard to rotate or attribute.",
            recommendation="Disable key auth in favour of Entra ID (managed identities), use Private Endpoints, enable "
                           "Defender for AI services and put AI usage behind an API gateway for quota and logging.",
            horizon="Next", effort="Medium", affected=len(risky), opportunity="AI platform governance / landing zone",
            items=risky,
        ))
    deployments = [(s, d) for s in svcs for d in s.get("deployments", [])]
    models = Counter(f"{d.get('model')} {d.get('version') or ''}".strip() for _, d in deployments)
    kinds = Counter(s.get("kind") or s["type"].split("/")[-1] for s in svcs)
    out.append(Finding(
        id="AZ-AI-002", area="Azure AI", title=f"Azure AI footprint: {len(svcs)} services, {len(deployments)} model deployments",
        severity="info",
        summary="AI services in use: " + ", ".join(f"{k} ({n})" for k, n in kinds.most_common())
                + (". Models deployed: " + ", ".join(f"{m} ({n})" for m, n in models.most_common(8)) if models else "")
                + ".",
        recommendation="Understand which business use cases these serve; consolidate onto a governed AI landing zone "
                       "(AI Foundry hubs, central gateway, cost allocation per team) as usage grows.",
        horizon="Later", effort="Medium", affected=len(svcs), opportunity="AI strategy & platform engagement",
        items=[{"service": s["name"], "kind": s.get("kind"), "deployment": d.get("name"), "model": d.get("model"),
                "version": d.get("version"), "sku": d.get("sku"), "capacity": d.get("capacity"),
                "subscription": _sub(ctx, s.get("subscriptionId"))} for s, d in deployments]
              or [{"service": s["name"], "kind": s.get("kind"), "subscription": _sub(ctx, s.get("subscriptionId"))} for s in svcs],
    ))
    return out


# -- spend summary helper (used by reports, not a finding) -------------------------------

def spend_summary(azure: dict) -> dict | None:
    rows = azure.get("cost") or []
    if not rows:
        return None
    months = sorted({r["month"] for r in rows if r["month"]})
    by_month = {m: round(sum(r["cost"] for r in rows if r["month"] == m), 2) for m in months}
    by_service = Counter()
    by_sub = Counter()
    for r in rows:
        by_service[r["service"]] += r["cost"]
        by_sub[r["subscriptionId"]] += r["cost"]
    total = sum(by_month.values())
    return {
        "currency": next((r["currency"] for r in rows if r.get("currency")), None),
        "months": by_month,
        "monthly_average": round(total / max(len(months), 1), 2),
        "total": round(total, 2),
        "top_services": [(s, round(c, 2)) for s, c in by_service.most_common(10)],
        "by_subscription": [(s, round(c, 2)) for s, c in by_sub.most_common()],
    }


RULES = [advisor_waste, advisor_commitments, orphaned_resources, stopped_vms, hybrid_benefit, defender_score,
         defender_plans, exposed_management_ports, storage_hygiene, vm_backup, end_of_life_os, retired_services,
         azure_ai_governance]
