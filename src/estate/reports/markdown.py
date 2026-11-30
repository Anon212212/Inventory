"""Markdown executive summary - quick to read, easy to paste into a proposal or deck."""

from __future__ import annotations

from typing import Any

from ..findings import Finding
from ..roadmap import HORIZON_LABELS, Roadmap
from ..rules.util import money


def build_markdown(customer: str, currency: str, snapshot: dict[str, Any], findings: list[Finding]) -> str:
    rm = Roadmap(findings)
    tenant = snapshot.get("tenant") or {}
    users = snapshot.get("users", [])
    members = [u for u in users if u["user_type"] == "Member"]
    out = [
        f"# Estate discovery - {customer}",
        "",
        f"Tenant: **{tenant.get('name') or '-'}** ({tenant.get('default_domain') or '-'}) · Collected {snapshot.get('collected_at')}",
        "",
        "## Headlines",
        "",
        f"- **{len(members)}** member accounts ({sum(1 for u in members if u['enabled'])} enabled, "
        f"{sum(1 for u in members if u.get('sku_ids'))} licensed), "
        f"**{sum(1 for u in users if u['user_type'] == 'Guest')}** guests",
        f"- Indicative licence savings identified: **{money(rm.monthly_saving, currency)}/month** "
        f"(**{money(rm.annual_saving, currency)}/year**)",
    ]
    ss = (snapshot.get("security") or {}).get("secure_score")
    if ss and ss.get("max"):
        out.append(f"- Microsoft Secure Score: **{100 * float(ss['current']) / float(ss['max']):.0f}%**")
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
    ops = rm.opportunities()
    if ops:
        out += ["## Engagement opportunities", "", "| Opportunity | Phase | Severity | Findings |", "|---|---|---|---|"]
        out += [f"| {o['opportunity']} | {o['horizon']} | {o['top_severity']} | {', '.join(o['findings'])} |" for o in ops]
        out.append("")
    out += ["## Findings", ""]
    for f in findings:
        out += [f"### {f.id} · {f.title}", "", f"*{f.area} · {f.severity} · {f.horizon}*", "", f.summary, "",
                f"**Recommendation:** {f.recommendation}", ""]
    out += ["---", "_Savings use indicative list prices and may overlap between findings; validate before quoting._", ""]
    return "\n".join(out)
