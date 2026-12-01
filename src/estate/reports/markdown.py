"""Markdown executive summary - quick to read, easy to paste into a proposal or deck."""

from __future__ import annotations

from typing import Any

from .. import checklist
from ..findings import Finding
from ..roadmap import HORIZON_LABELS, Roadmap
from ..rules.azure import spend_summary
from ..rules.util import money


def build_markdown(customer: str, currency: str, snaps: dict[str, dict[str, Any]], findings: list[Finding]) -> str:
    rm = Roadmap(findings)
    m365, azure = snaps.get("m365"), snaps.get("azure")
    out = [f"# Estate discovery - {customer}", ""]
    scope = []
    if m365:
        tenant = m365.get("tenant") or {}
        scope.append(f"Microsoft 365 tenant **{tenant.get('name') or '-'}** ({tenant.get('default_domain') or '-'})")
    if azure:
        scope.append(f"Azure: **{len(azure.get('subscriptions', []))}** subscriptions")
    out += ["Scope: " + " · ".join(scope), "", "## Headlines", ""]

    if m365:
        users = m365.get("users", [])
        members = [u for u in users if u["user_type"] == "Member"]
        out.append(f"- **{len(members)}** M365 member accounts ({sum(1 for u in members if u['enabled'])} enabled, "
                   f"{sum(1 for u in members if u.get('sku_ids'))} licensed), "
                   f"**{sum(1 for u in users if u['user_type'] == 'Guest')}** guests")
        ss = (m365.get("security") or {}).get("secure_score")
        if ss and ss.get("max"):
            out.append(f"- Microsoft Secure Score: **{100 * float(ss['current']) / float(ss['max']):.0f}%**")
    if azure:
        res = sum(r.get("count_", 0) for r in azure.get("resource_summary", []))
        out.append(f"- **{res}** Azure resources, **{len(azure.get('vms', []))}** VMs")
        spend = spend_summary(azure)
        if spend:
            out.append(f"- Azure spend: **{money(spend['monthly_average'], spend['currency'] or currency)}/month** average; "
                       "top services " + ", ".join(s for s, _ in spend["top_services"][:3]))
        scores = [s for s in azure.get("defender_scores", []) if s.get("max")]
        if scores:
            pct = 100 * sum(s["current"] for s in scores) / sum(s["max"] for s in scores)
            out.append(f"- Defender for Cloud secure score: **{pct:.0f}%**")
    out.append(f"- Indicative savings identified: **{money(rm.monthly_saving, currency)}/month** "
               f"(**{money(rm.annual_saving, currency)}/year**)")
    crit = [f for f in findings if f.severity == "critical"]
    if crit:
        out.append(f"- **{len(crit)} critical** issues: " + "; ".join(f.title for f in crit))

    out += ["", "## Roadmap", ""]
    for h, fs in rm.phases.items():
        if not fs:
            continue
        out += [f"### {HORIZON_LABELS[h]}", ""]
        for f in fs:
            saving = f" · saves ~{money(f.monthly_saving, currency)}/mo" if f.monthly_saving else ""
            out.append(f"- **[{f.severity.upper()}] {f.title}** ({f.area}, effort {f.effort.lower()}{saving})  ")
            out.append(f"  {f.recommendation}")
        out.append("")
    if m365:
        out += ["## Tenant hardening checklist", "", "| # | Check | Status | Findings |", "|---|---|---|---|"]
        for r in checklist.evaluate(findings, m365.get("sections", {})):
            status = r["status"] + (f" ({r['worst_severity']})" if r["worst_severity"] else "")
            out.append(f"| {r['number']} | {r['check']} | {status} | {r['findings']} |")
        out += ["", f"_{checklist.SOURCE}_", ""]
    ops = rm.opportunities()
    if ops:
        out += ["## Engagement opportunities", "", "| Opportunity | Phase | Severity | Findings |", "|---|---|---|---|"]
        out += [f"| {o['opportunity']} | {o['horizon']} | {o['top_severity']} | {', '.join(o['findings'])} |" for o in ops]
        out.append("")
    out += ["## Findings", ""]
    for f in findings:
        out += [f"### {f.id} · {f.title}", "", f"*{f.area} · {f.severity} · {f.horizon}*", "", f.summary, "",
                f"**Recommendation:** {f.recommendation}", ""]
    out += ["---", "_Savings use indicative list prices or Azure Advisor estimates; validate before quoting._", ""]
    return "\n".join(out)
