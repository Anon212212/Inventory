"""Excel workbook: the working document presales hands over / iterates on."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .. import catalog, checklist
from ..findings import Finding
from ..roadmap import HORIZON_LABELS, Roadmap
from ..rules.azure import spend_summary

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True)
SEV_FILL = {
    "critical": PatternFill("solid", fgColor="C00000"),
    "high": PatternFill("solid", fgColor="F4B084"),
    "medium": PatternFill("solid", fgColor="FFE699"),
    "low": PatternFill("solid", fgColor="DDEBF7"),
    "info": PatternFill("solid", fgColor="EDEDED"),
}
WRAP = Alignment(wrap_text=True, vertical="top")


def _sheet(wb: Workbook, title: str, headers: list[str], rows: Iterable[list[Any]], widths: dict[str, int] | None = None,
           severity_col: str | None = None, money_cols: Iterable[str] = ()) -> None:
    ws = wb.create_sheet(title[:31])
    ws.append(headers)
    for cell in ws[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
    for r in rows:
        ws.append([", ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v for v in r])
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions
    money_idx = {headers.index(c) + 1 for c in money_cols if c in headers}
    sev_idx = headers.index(severity_col) + 1 if severity_col in headers else None
    for i, h in enumerate(headers, 1):
        width = (widths or {}).get(h)
        if width is None:
            longest = max((len(str(c.value)) for c in ws[get_column_letter(i)][:200] if c.value is not None), default=10)
            width = min(max(12, longest + 2), 60)
        ws.column_dimensions[get_column_letter(i)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = WRAP
            if cell.column in money_idx and isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.00"
        if sev_idx:
            c = row[sev_idx - 1]
            c.fill = SEV_FILL.get(str(c.value), PatternFill())
            if c.value == "critical":
                c.font = Font(color="FFFFFF", bold=True)


def _summary_lines(customer: str, currency: str, snaps: dict[str, dict[str, Any]], rm: Roadmap) -> list[tuple[str, Any]]:
    lines: list[tuple[str, Any]] = [("Estate discovery", customer)]
    m365, azure = snaps.get("m365"), snaps.get("azure")
    if m365:
        tenant = m365.get("tenant") or {}
        users = m365.get("users", [])
        members = [u for u in users if u["user_type"] == "Member"]
        lines += [
            ("", ""), ("MICROSOFT 365", ""),
            ("Tenant", f"{tenant.get('name') or ''} ({tenant.get('default_domain') or tenant.get('id') or ''})"),
            ("Collected", m365.get("collected_at")),
            ("Member accounts", len(members)),
            ("Enabled members", sum(1 for u in members if u["enabled"])),
            ("Licensed members", sum(1 for u in members if u.get("sku_ids"))),
            ("Guest accounts", sum(1 for u in users if u["user_type"] == "Guest")),
        ]
        caps = catalog.capabilities(m365)
        lines.append(("Directory sync from on-prem AD", "Yes" if tenant.get("directory_sync") else "No (cloud-only)"))
        lines.append(("Licensed security capabilities",
                      ", ".join(f"{catalog.capability_name(k)} ({n})" for k, n in sorted(caps.items())) or "None found"))
        ss = (m365.get("security") or {}).get("secure_score")
        if ss and ss.get("max"):
            lines.append(("Microsoft Secure Score", f"{float(ss['current']):.0f} / {float(ss['max']):.0f} "
                                                    f"({100 * float(ss['current']) / float(ss['max']):.0f}%)"))
    if azure:
        res = sum(r.get("count_", 0) for r in azure.get("resource_summary", []))
        lines += [
            ("", ""), ("AZURE", ""),
            ("Collected", azure.get("collected_at")),
            ("Subscriptions", len(azure.get("subscriptions", []))),
            ("Resources", res),
            ("Virtual machines", len(azure.get("vms", []))),
        ]
        spend = spend_summary(azure)
        if spend:
            cur = spend["currency"] or currency
            lines.append((f"Average monthly spend ({cur})", spend["monthly_average"]))
            lines.append(("Top services", ", ".join(f"{s} ({c:,.0f})" for s, c in spend["top_services"][:5])))
        scores = [s for s in azure.get("defender_scores", []) if s.get("max")]
        if scores:
            pct = 100 * sum(s["current"] for s in scores) / sum(s["max"] for s in scores)
            lines.append(("Defender for Cloud secure score", f"{pct:.0f}%"))
    lines += [
        ("", ""), ("FINDINGS", ""),
        (f"Identified monthly saving ({currency}, indicative)", rm.monthly_saving),
        (f"Identified annual saving ({currency}, indicative)", rm.annual_saving),
    ]
    order = ["Licensing", "Security", "Identity", "Applications", "Collaboration", "Email", "Devices",
             "Detection & response", "AI", "Client priorities", "Network", "Providers", "Azure Cost", "Azure Security", "Azure Resilience", "Azure Lifecycle",
             "Azure AI", "Data gaps"]
    for area in sorted({f.area for f in rm.findings}, key=lambda a: order.index(a) if a in order else len(order)):
        sev = rm.by_severity(area)
        lines.append((f"{area} findings", " / ".join(f"{k}: {v}" for k, v in sev.items() if v)))
    lines += [("", ""), ("Note", "Savings use indicative list prices (or Azure Advisor's estimates) unless prices.json "
                                 "overrides them. Validate before quoting to the customer.")]
    return lines


def build_workbook(path: Path, customer: str, currency: str, snaps: dict[str, dict[str, Any]],
                   findings: list[Finding], discovery: dict[str, Any] | None = None) -> Path:
    rm = Roadmap(findings)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    for k, v in _summary_lines(customer, currency, snaps, rm):
        ws.append([k, v])
    ws["A1"].font = Font(size=16, bold=True)
    ws["B1"].font = Font(size=16, bold=True)
    ws.column_dimensions["A"].width = 45
    ws.column_dimensions["B"].width = 80
    for row in ws.iter_rows(min_row=2):
        row[0].font = Font(bold=True, color="1F3864" if row[0].value and row[0].value.isupper() else None)
        row[1].alignment = WRAP
        if isinstance(row[1].value, float):
            row[1].number_format = "#,##0"

    caps = catalog.capabilities(snaps.get("m365") or {})

    def prereq(f: Finding) -> str:
        if not f.requires:
            return ""
        if not snaps.get("m365"):
            return catalog.capability_name(f.requires)
        n = caps.get(f.requires)
        return f"{catalog.capability_name(f.requires)}: " + (f"licensed ({n})" if n else "NOT licensed")

    _sheet(wb, "Roadmap",
           ["Phase", "Recommendation", "Area", "Severity", "Effort", "Affected", f"Monthly saving ({currency})",
            "Licence prerequisite", "Opportunity", "Finding", "Owner", "Target date", "Status"],
           ([HORIZON_LABELS[h], f.recommendation, f.area, f.severity, f.effort, f.affected, f.monthly_saving,
             prereq(f), f.opportunity, f"{f.id}: {f.title}", "", "", "Open"] for h, fs in rm.phases.items() for f in fs),
           widths={"Recommendation": 70, "Finding": 45, "Opportunity": 30, "Licence prerequisite": 32,
                   "Owner": 18, "Target date": 14, "Status": 12},
           severity_col="Severity", money_cols=[f"Monthly saving ({currency})"])

    if snaps.get("m365"):
        rows = checklist.evaluate(findings, snaps["m365"].get("sections", {}))
        _sheet(wb, "Hardening checklist",
               ["#", "Check", "Domain", "Status", "Worst severity", "Findings", "How to check manually"],
               ([r["number"], r["check"], r["domain"], r["status"], r["worst_severity"], r["findings"], r["how_to_check"]]
                for r in rows),
               widths={"Check": 50, "Status": 26, "How to check manually": 80, "Findings": 30},
               severity_col="Worst severity")
        wb["Hardening checklist"].append([])
        wb["Hardening checklist"].append(["", checklist.SOURCE])

    _sheet(wb, "Findings",
           ["ID", "Area", "Severity", "Title", "Summary", "Recommendation", "Phase", "Effort", "Affected",
            f"Monthly saving ({currency})", f"Annual saving ({currency})"],
           ([f.id, f.area, f.severity, f.title, f.summary, f.recommendation, f.horizon, f.effort, f.affected,
             f.monthly_saving, f.annual_saving] for f in findings),
           widths={"Title": 40, "Summary": 60, "Recommendation": 60},
           severity_col="Severity", money_cols=[f"Monthly saving ({currency})", f"Annual saving ({currency})"])

    _sheet(wb, "Opportunities", ["Opportunity", "Earliest phase", "Top severity", "Findings", f"Monthly saving ({currency})"],
           ([o["opportunity"], o["horizon"], o["top_severity"], o["findings"], round(o["monthly_saving"], 2)]
            for o in rm.opportunities()),
           severity_col="Top severity", money_cols=[f"Monthly saving ({currency})"])

    if discovery:
        _discovery_sheets(wb, discovery)
    if snaps.get("m365"):
        _m365_sheets(wb, snaps["m365"])
    if snaps.get("azure"):
        _azure_sheets(wb, snaps["azure"])

    # One detail sheet per finding with item-level data.
    for f in findings:
        if not f.items:
            continue
        headers = list(dict.fromkeys(k for item in f.items for k in item))
        _sheet(wb, f"{f.id} detail", headers, ([item.get(h) for h in headers] for item in f.items),
               money_cols=[h for h in headers if "cost" in h or "price" in h or "saving" in h])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _m365_sheets(wb: Workbook, snapshot: dict[str, Any]) -> None:
    _sheet(wb, "Licences",
           ["Licence", "Part number", "Status", "Purchased", "Assigned", "Unassigned", "Free?"],
           ([s["name"], s["part_number"], s.get("capability_status"), s["enabled"], s["consumed"],
             s["enabled"] - s["consumed"], catalog.is_free_sku(s["part_number"])]
            for s in sorted(snapshot.get("skus", []), key=lambda s: -s["consumed"])))

    sku_by_id = {s["sku_id"]: s["name"] for s in snapshot.get("skus", [])}
    _sheet(wb, "Users",
           ["UPN", "Display name", "Type", "Enabled", "Department", "Licences", "Last sign-in", "Created"],
           ([u["upn"], u["display_name"], u["user_type"], u["enabled"], u.get("department"),
             [sku_by_id.get(s, s) for s in u.get("sku_ids", [])], u.get("last_sign_in"), u.get("created")]
            for u in snapshot.get("users", [])))

    sec = snapshot.get("security") or {}
    if sec.get("ca_policies"):
        _sheet(wb, "Conditional Access",
               ["Policy", "State", "All users", "All apps", "Requires MFA", "Blocks", "Legacy clients", "Excluded users"],
               ([p["name"], p["state"], p["all_users"], p["all_apps"], p["requires_mfa"], p["blocks"],
                 p["legacy_clients"], p["excluded_users"]] for p in sec["ca_policies"]))
    ai_apps = (snapshot.get("ai") or {}).get("ai_apps") or []
    if ai_apps:
        _sheet(wb, "AI apps",
               ["App", "Publisher", "Verified", "Matched", "Users consented", "Admin consented", "Added", "Scopes"],
               ([a["name"], a.get("publisher"), a.get("verified_publisher"), a["matched"], a["consented_users"],
                 a["admin_consented"], a.get("added"), a["scopes"]] for a in ai_apps),
               widths={"Scopes": 60})


def _azure_sheets(wb: Workbook, az: dict[str, Any]) -> None:
    subs = {s["id"].lower(): s.get("name") for s in az.get("subscriptions", [])}
    sub = lambda sid: subs.get((sid or "").lower(), sid)  # noqa: E731

    _sheet(wb, "Az subscriptions", ["Subscription", "ID", "State", "Offer"],
           ([s.get("name"), s["id"], s.get("state"), s.get("offer")] for s in az.get("subscriptions", [])))

    by_type: dict[str, int] = {}
    for r in az.get("resource_summary", []):
        by_type[r["type"]] = by_type.get(r["type"], 0) + r.get("count_", 0)
    _sheet(wb, "Az resource types", ["Resource type", "Count"],
           ([t, n] for t, n in sorted(by_type.items(), key=lambda x: -x[1])))

    _sheet(wb, "Az VMs",
           ["VM", "Subscription", "Resource group", "Location", "Size", "OS type", "OS", "Image", "Power state",
            "Licence type"],
           ([v["name"], sub(v.get("subscriptionId")), v.get("resourceGroup"), v.get("location"), v.get("size"),
             v.get("osType"), " ".join(x for x in (v.get("osName"), v.get("osVersion")) if x),
             " ".join(x for x in (v.get("imageOffer"), v.get("imageSku")) if x),
             (v.get("powerState") or "").replace("PowerState/", ""), v.get("licenseType") or "-"]
            for v in az.get("vms", [])))

    spend = spend_summary(az)
    if spend:
        months = list(spend["months"])
        services: dict[str, dict[str, float]] = {}
        for r in az.get("cost", []):
            services.setdefault(r["service"], {}).setdefault(r["month"], 0.0)
            services[r["service"]][r["month"]] += r["cost"]
        rows = sorted(services.items(), key=lambda kv: -sum(kv[1].values()))
        _sheet(wb, "Az spend", ["Service", *months, "Total"],
               ([svc, *[round(m.get(mo, 0), 2) for mo in months], round(sum(m.values()), 2)] for svc, m in rows),
               money_cols=[*months, "Total"])

    adv = az.get("advisor", [])
    if adv:
        _sheet(wb, "Az Advisor",
               ["Category", "Impact", "Problem", "Solution", "Resource", "Subscription", "Annual saving"],
               ([a.get("category"), a.get("impact"), a.get("problem"), a.get("solution"), a.get("impactedValue"),
                 sub(a.get("subscriptionId")), a.get("annualSavings") or ((a.get("savings") or 0) * 12) or None]
                for a in sorted(adv, key=lambda a: (a.get("category") or "", a.get("impact") or ""))),
               widths={"Problem": 50, "Solution": 50}, money_cols=["Annual saving"])

    ai = az.get("ai_services", [])
    if ai:
        _sheet(wb, "Az AI services",
               ["Service", "Type", "Kind", "Subscription", "Location", "SKU", "Public network", "Key auth disabled",
                "Deployments"],
               ([s["name"], s["type"].split("/")[-1], s.get("kind"), sub(s.get("subscriptionId")), s.get("location"),
                 s.get("sku"), s.get("publicNetwork"), s.get("localAuthDisabled"),
                 [f"{d.get('name')} ({d.get('model')} {d.get('version') or ''})".strip() for d in s.get("deployments", [])]]
                for s in ai))


def _discovery_sheets(wb: Workbook, disc: dict[str, Any]) -> None:
    if disc.get("issues"):
        _sheet(wb, "Client issue log", ["#", "Issue", "Area", "Impact", "Priority", "Raised by", "Date raised", "Owner",
                                        "Status", "Notes"],
               ([i.get("id"), i.get("issue"), i.get("area"), i.get("impact"), i.get("priority"), i.get("raised_by"),
                 i.get("date_raised"), i.get("owner"), i.get("status"), i.get("notes")] for i in disc["issues"]),
               widths={"Issue": 60, "Notes": 40})
    heard = [["Working well", w.get("area"), w.get("description"), w.get("raised_by"), None]
             for w in disc.get("working_well", [])]
    heard += [["Challenge", c.get("area"), c.get("description"), c.get("raised_by"), c.get("impact")]
              for c in disc.get("challenges", [])]
    if heard:
        _sheet(wb, "What we heard", ["Type", "Area", "Description", "Raised by", "Impact"], heard,
               widths={"Description": 80})
    if disc.get("providers"):
        _sheet(wb, "Providers", ["Service", "Provider", "Contact", "Contract end", "Annual cost", "Satisfaction", "Notes"],
               ([p.get("service"), p.get("provider"), p.get("contact"), p.get("contract_end"), p.get("annual_cost"),
                 p.get("satisfaction"), p.get("notes")] for p in disc["providers"]))
    if disc.get("sites"):
        keys = ["site", "users", "isp", "connection_type", "bandwidth", "backup_link", "firewall_vendor", "firewall_model",
                "firmware_version", "firewall_support_expiry", "firewall_managed_by", "wi_fi", "notes"]
        _sheet(wb, "Sites & network", [k.replace("_", " ").capitalize() for k in keys],
               ([x.get(k) for k in keys] for x in disc["sites"]))
