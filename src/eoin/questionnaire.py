"""EOIN qualification questionnaire: an Excel workbook filled in with the client during the workshop,
organised as E (Environment), O (Objectives), I (Issues) and N (Next steps).

`build()` creates it, prefilled with anything the tool already detected (DNS host, mail filter, senders,
Azure, Microsoft licensing). `load()` reads it back into a dict saved as `discovery.json`, which feeds the
rules (client issues -> roadmap, firewall/ISP/renewal red flags) and the PowerPoint.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from . import catalog, industries, providers

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True)
DETECTED_FONT = Font(color="7F7F7F", italic=True)
WRAP = Alignment(wrap_text=True, vertical="top")

QA_HEADERS = ["ID", "Question", "Answer", "Detected / prompt"]

# E - Environment: what infrastructure / cloud setup do they have today?
ENVIRONMENT = [
    ("E-01", "Industry / sector", "Pick from the list or type your own"),
    ("E-02", "Number of staff (and expected growth)", ""),
    ("E-03", "Sites / offices and how people work (office, hybrid, field)", ""),
    ("E-04", "Key business systems (ERP, CRM, finance, practice/case management...) and where they run", ""),
    ("E-05", "How IT is delivered today (internal team, MSP, hybrid) and size of the IT team", ""),
    ("E-06", "On-prem servers: how many, what hypervisor (VMware, Hyper-V), age, where hosted", ""),
    ("E-07", "Cloud platforms in use (Azure, AWS, Google, key SaaS) and what runs there", ""),
    ("E-08", "End-user devices: Windows / Mac / mobile, managed or not, typical age, standard build?", ""),
    ("E-09", "Telephony and contact centre (on-prem PBX, Teams Phone, other)", ""),
]

DNS = [
    ("DNS-01", "Where are your public DNS records hosted?", ""),
    ("DNS-02", "Who is your domain registrar, and when do the domains renew?", ""),
    ("DNS-03", "Who can change DNS records today (internal, MSP, web agency)? Is the login protected with MFA?", ""),
    ("DNS-04", "Email filtering / gateway in front of Microsoft 365", ""),
    ("DNS-05", "Other systems that send email as your domain (CRM, marketing, ticketing, finance, web forms)", ""),
    ("DNS-06", "Website hosting - where, and who manages it?", ""),
]

# O - Objectives: what business outcome are they trying to achieve?
OBJECTIVES = [
    ("O-01", "What business outcome are you trying to achieve?", ""),
    ("O-02", "Business priorities for the next 12-24 months", ""),
    ("O-03", "Why now - what is driving this (renewal, incident, audit, growth, insurance, new leadership)?", ""),
    ("O-04", "How will you measure success?", ""),
    ("O-05", "What happens if nothing changes?", ""),
    ("O-06", "Growth plans: new sites, acquisitions, headcount, new services", ""),
    ("O-07", "Ambitions for AI and data (Copilot, automation, reporting)", ""),
    ("O-08", "What would a successful outcome from this review look like?", ""),
]

# I - Issues: technical bottlenecks and compliance risks
ISSUES_QA = [
    ("I-01", "Technical bottlenecks: what is slow, unreliable or blocking the business?", ""),
    ("I-02", "Regulatory or compliance obligations (GDPR, NIS2, DORA, PCI DSS, ISO 27001, Cyber Essentials...)", ""),
    ("I-03", "Known compliance gaps, audit findings or client security questionnaire pain", ""),
    ("I-04", "Any security incidents or near misses in the last 24 months? What happened?", ""),
    ("I-05", "Cyber insurance: insurer, renewal date, and controls they require", ""),
    ("I-06", "Antivirus / EDR product on laptops and servers", ""),
    ("I-07", "Backup solution(s) - what is backed up (incl. M365), and when was a restore last tested?", ""),
    ("I-08", "Disaster recovery / business continuity plan - does one exist, when was it last tested?", ""),
    ("I-09", "Who watches security alerts out of hours (internal, MSP, SOC/MDR, nobody)?", ""),
    ("I-10", "Security awareness training and phishing simulation", ""),
    ("I-11", "Remote access method (VPN, RDS/Citrix, Zero Trust, direct cloud)", ""),
    ("I-12", "Password manager in use?", ""),
    ("I-13", "Use of AI tools today (Copilot, ChatGPT, others) - sanctioned or not? Any AI policy?", ""),
]

INDUSTRY_QA = [
    ("IND-01", "What are the biggest challenges facing your industry right now?", ""),
    ("IND-02", "Regulatory or customer requirements that are changing", ""),
    ("IND-03", "What are competitors or peers doing with technology / AI?", ""),
]

# N - Next steps: decision makers and timeline (INTERNAL - qualification; budget/competition never go in the client deck)
NEXT_STEPS = [
    ("N-01", "Who makes the final decision (economic buyer) and who approves technically?", ""),
    ("N-02", "Who else influences or is affected (finance, operations, partners, end users)?", ""),
    ("N-03", "Target timeline and key dates (go-live, contract renewals, insurance renewal, audits, board meetings)", ""),
    ("N-04", "Budget: is it allocated? Approximate range? Capex or opex?", ""),
    ("N-05", "Financial year end / budget cycle and how spend gets approved", ""),
    ("N-06", "Procurement process (direct award, tender, framework, legal / security review)", ""),
    ("N-07", "Other options being considered (incumbent, other partners, doing nothing)", ""),
    ("N-08", "Agreed next step - what, who and by when?", ""),
]

STAKEHOLDER_HEADERS = ["Name", "Role", "Influence (Decision maker/Approver/Influencer/User)", "What they care about",
                       "Stance (Champion/Supportive/Neutral/Sceptical)", "Notes"]
ACTION_HEADERS = ["Action", "Owner", "Due date", "Status"]

PROVIDER_SERVICES = [
    "IT support / managed service provider", "Microsoft licensing partner (CSP / EA)", "Internet (ISP) - main site",
    "Firewall / network support", "Telephony / Teams Phone", "Mobile phones", "Backup & disaster recovery",
    "Security monitoring (SOC / MDR)", "Antivirus / EDR", "Email filtering", "DNS hosting", "Domain registrar",
    "Website hosting", "Printing / MFDs", "Line-of-business apps (ERP / CRM / finance)", "Cloud hosting (Azure / AWS / other)",
]
PROVIDER_HEADERS = ["Service", "Provider", "Contact", "Contract end", "Annual cost", "Satisfaction (1-5)", "Notes", "Detected"]
SITE_HEADERS = ["Site", "Users", "ISP", "Connection type", "Bandwidth", "Backup link (ISP)", "Firewall vendor",
                "Firewall model", "Firmware version", "Firewall support expiry", "Firewall managed by", "Wi-Fi", "Notes"]
LIST_HEADERS = ["Area", "Description", "Raised by"]
CHALLENGE_HEADERS = ["Area", "Description", "Impact (High/Medium/Low)", "Raised by"]
ISSUE_HEADERS = ["#", "Issue", "Area", "Impact (High/Medium/Low)", "Priority (High/Medium/Low)", "Raised by",
                 "Date raised", "Owner", "Status", "Notes"]
INDUSTRY_HEADERS = ["Talking point", "Relevant? (Y/N)", "Client comments"]
AREAS = ["End-user / devices", "Microsoft 365", "Identity & security", "Network & connectivity", "Servers & cloud",
         "Backup & DR", "Applications", "Telephony", "Support / service", "Cost & licensing", "AI & data", "Other"]


def _style_header(ws, widths: list[int]) -> None:
    for cell in ws[1]:
        cell.fill, cell.font, cell.alignment = HEADER_FILL, HEADER_FONT, WRAP
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    ws.freeze_panes = "A2"


def _qa_sheet(wb: Workbook, title: str, questions: list[tuple[str, str, str]], detected: dict[str, str]) -> None:
    ws = wb.create_sheet(title)
    ws.append(QA_HEADERS)
    for qid, question, hint in questions:
        ws.append([qid, question, None, detected.get(qid) or hint or None])
    _style_header(ws, [9, 60, 60, 50])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = WRAP
        row[3].font = DETECTED_FONT
        ws.row_dimensions[row[0].row].height = 32


def _table_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list[Any]], widths: list[int],
                 blank_rows: int = 10) -> Any:
    ws = wb.create_sheet(title)
    ws.append(headers)
    for r in rows:
        ws.append(r)
    for _ in range(blank_rows):
        ws.append([None] * len(headers))
    _style_header(ws, widths)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = WRAP
    return ws


def _dropdown(ws, col: str, options: list[str], rows: int = 200) -> None:
    dv = DataValidation(type="list", formula1='"' + ",".join(options) + '"', allow_blank=True)
    dv.error, dv.showErrorMessage = "Pick from the list or leave blank", False
    ws.add_data_validation(dv)
    dv.add(f"{col}2:{col}{rows}")


def detected_answers(snaps: dict[str, dict], meta: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Prefill hints: (question id -> text, provider service -> text)."""
    q: dict[str, str] = {}
    prov: dict[str, str] = {}
    m365, azure = snaps.get("m365"), snaps.get("azure")
    det = providers.detected_from_snapshot(m365)["domains"]
    if det:
        hosts = sorted({d["dns_host"] for d in det if d["dns_host"]})
        filters = sorted({d["mail_filter"] for d in det if d["mail_filter"]})
        senders = sorted({s for d in det for s in d["senders"]} - {"Microsoft 365"})
        if hosts:
            q["DNS-01"] = prov["DNS hosting"] = "Detected from NS records: " + "; ".join(
                f"{d['domain']}: {d['dns_host']}" for d in det if d["dns_host"])
        if filters:
            q["DNS-04"] = prov["Email filtering"] = "Detected from MX records: " + ", ".join(filters)
        if senders:
            q["DNS-05"] = "Detected in SPF: " + ", ".join(senders) + " - confirm, and list any others"
    if meta.get("industry"):
        q["E-01"] = f"Recorded as: {meta['industry']}"
    if m365:
        caps = catalog.capabilities(m365)
        intune = ((m365.get("hardening") or {}).get("intune_devices"))
        if intune:
            q["E-08"] = f"Detected: {len(intune)} Intune-managed devices"
        elif caps.get("intune"):
            q["E-08"] = "Intune is licensed but no managed devices were found"
        members = [u for u in m365.get("users", []) if u["user_type"] == "Member" and u["enabled"]]
        q["E-02"] = f"Detected: {len(members)} enabled Microsoft 365 accounts"
        if (m365.get("tenant") or {}).get("directory_sync"):
            q["E-06"] = "Accounts sync from on-prem Active Directory - who manages the AD servers?"
    if azure:
        subs = azure.get("subscriptions", [])
        offers = sorted({(s.get("offer") or "").split("_")[0] for s in subs if s.get("offer")})
        q["E-07"] = f"Detected: Azure with {len(subs)} subscriptions, {len(azure.get('vms', []))} VMs"
        prov["Cloud hosting (Azure / AWS / other)"] = f"Azure detected: {len(subs)} subscriptions" + (
            f" ({', '.join(offers)})" if offers else "")
        if any("CSP" in (s.get("offer") or "").upper() for s in subs):
            prov["Microsoft licensing partner (CSP / EA)"] = "Azure via CSP detected - who is the partner?"
    return q, prov


def build(path: Path, customer: str, snaps: dict[str, dict], meta: dict) -> Path:
    q_det, prov_det = detected_answers(snaps, meta)
    wb = Workbook()
    ws = wb.active
    ws.title = "Start here"
    intro = [
        [f"EOIN client qualification - {customer}"],
        ["Environment  ·  Objectives  ·  Issues  ·  Next steps"],
        [],
        ["How to use this workbook"],
        ["1. Work through the E, O, I and N tabs with the client; type in the Answer column or the table rows."],
        ["2. Grey italic text is what EOIN detected automatically - confirm or correct it."],
        ["3. 'I - Issue log' items become roadmap items. 'N' tabs are internal qualification (budget, decision makers,"
         " competition) and never appear in the client presentation."],
        ["4. Save, then run:  eoin import-questionnaire \"" + customer + "\",  eoin qualify \"" + customer
         + "\"  and  eoin report \"" + customer + "\""],
        [],
        ["E - Environment: what infrastructure and cloud setup do they have today?"],
        ["      E - Environment, E - What works, E - Providers, E - Sites & network, E - DNS & domains"],
        ["O - Objectives: what business outcome are they trying to achieve?"],
        ["      O - Objectives"],
        ["I - Issues: what technical bottlenecks or compliance risks exist?"],
        ["      I - Issues, I - Challenges, I - Industry, I - Issue log"],
        ["N - Next steps: who are the decision makers and what is the timeline?"],
        ["      N - Next steps, N - Stakeholders, N - Actions   (internal)"],
    ]
    for r in intro:
        ws.append(r)
    ws["A1"].font = Font(size=16, bold=True)
    ws["A2"].font = Font(size=12, italic=True, color="595959")
    for cell in ("A4", "A10", "A12", "A14", "A16"):
        ws[cell].font = Font(bold=True)
    ws.column_dimensions["A"].width = 120

    # E - Environment
    _qa_sheet(wb, "E - Environment", ENVIRONMENT, q_det)
    labels = [v["label"] for v in industries.INDUSTRIES.values()] + ["Other"]
    dv = DataValidation(type="list", formula1='"' + ",".join(labels) + '"', allow_blank=True, showErrorMessage=False)
    wb["E - Environment"].add_data_validation(dv)
    dv.add("C2")
    wl = _table_sheet(wb, "E - What works", LIST_HEADERS, [], [26, 80, 20], blank_rows=15)
    _dropdown(wl, "A", AREAS)
    pv = _table_sheet(wb, "E - Providers", PROVIDER_HEADERS,
                      [[s, None, None, None, None, None, None, prov_det.get(s)] for s in PROVIDER_SERVICES],
                      [36, 24, 22, 14, 12, 12, 30, 44], blank_rows=6)
    _dropdown(pv, "F", ["1", "2", "3", "4", "5"])
    for row in pv.iter_rows(min_row=2):
        row[7].font = DETECTED_FONT
        row[3].number_format = "yyyy-mm-dd"
    st = _table_sheet(wb, "E - Sites & network", SITE_HEADERS, [["Head office"] + [None] * (len(SITE_HEADERS) - 1)],
                      [18, 8, 18, 16, 12, 18, 16, 16, 14, 14, 18, 14, 30], blank_rows=8)
    for row in st.iter_rows(min_row=2):
        row[9].number_format = "yyyy-mm-dd"
    _qa_sheet(wb, "E - DNS & domains", DNS, q_det)

    # O - Objectives
    _qa_sheet(wb, "O - Objectives", OBJECTIVES, q_det)

    # I - Issues
    _qa_sheet(wb, "I - Issues", ISSUES_QA, q_det)
    ch = _table_sheet(wb, "I - Challenges", CHALLENGE_HEADERS, [], [26, 80, 16, 20], blank_rows=15)
    _dropdown(ch, "A", AREAS)
    _dropdown(ch, "C", ["High", "Medium", "Low"])
    label, points = industries.resolve(meta.get("industry"))
    ind = wb.create_sheet("I - Industry")
    ind.append(QA_HEADERS)
    for qid, question, hint in INDUSTRY_QA:
        ind.append([qid, question, None, hint or None])
    ind.append([])
    ind.append([f"Talking points - {label}"])
    ind.append(INDUSTRY_HEADERS)
    hdr_row = ind.max_row
    for p in points:
        ind.append([p, None, None])
    _style_header(ind, [70, 50, 60, 40])
    for cell in ind[hdr_row]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
    ind.cell(row=hdr_row - 1, column=1).font = Font(bold=True)
    dv = DataValidation(type="list", formula1='"Y,N"', allow_blank=True, showErrorMessage=False)
    ind.add_data_validation(dv)
    dv.add(f"B{hdr_row + 1}:B{hdr_row + len(points) + 20}")
    for row in ind.iter_rows(min_row=2):
        for c in row:
            c.alignment = WRAP
    il = _table_sheet(wb, "I - Issue log", ISSUE_HEADERS, [], [5, 60, 24, 14, 14, 18, 12, 18, 12, 40], blank_rows=25)
    _dropdown(il, "C", AREAS)
    _dropdown(il, "D", ["High", "Medium", "Low"])
    _dropdown(il, "E", ["High", "Medium", "Low"])
    _dropdown(il, "I", ["Open", "In progress", "Closed"])
    for row in il.iter_rows(min_row=2):
        row[6].number_format = "yyyy-mm-dd"

    # N - Next steps (internal)
    _qa_sheet(wb, "N - Next steps", NEXT_STEPS, q_det)
    sh = _table_sheet(wb, "N - Stakeholders", STAKEHOLDER_HEADERS, [], [22, 24, 22, 40, 20, 30], blank_rows=12)
    _dropdown(sh, "C", ["Decision maker", "Approver", "Influencer", "User"])
    _dropdown(sh, "E", ["Champion", "Supportive", "Neutral", "Sceptical"])
    ac = _table_sheet(wb, "N - Actions", ACTION_HEADERS, [], [60, 22, 14, 14], blank_rows=12)
    _dropdown(ac, "D", ["Open", "Done"])
    for row in ac.iter_rows(min_row=2):
        row[2].number_format = "yyyy-mm-dd"
    for title in wb.sheetnames:
        letter = title[:1]
        wb[title].sheet_properties.tabColor = {"E": "2E75B6", "O": "2E8B57", "I": "E46C0A", "N": "7030A0"}.get(letter)

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


# -- import ------------------------------------------------------------------------------

def _val(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _rows(ws, headers: list[str], header_row: int = 1) -> list[dict[str, Any]]:
    out = []
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        rec = {h: _val(row[i]) if i < len(row) else None for i, h in enumerate(headers)}
        out.append(rec)
    return out


def _key(header: str) -> str:
    return header.split(" (")[0].lower().replace(" ", "_").replace("#", "id").replace("-", "_")


def load(path: Path) -> dict[str, Any]:
    wb = load_workbook(path, data_only=True)
    answers: dict[str, Any] = {}
    questions: dict[str, str] = {}
    for title in ("E - Environment", "E - DNS & domains", "O - Objectives", "I - Issues", "N - Next steps"):
        if title in wb.sheetnames:
            for r in _rows(wb[title], QA_HEADERS):
                if r["ID"]:
                    questions[r["ID"]] = r["Question"]
                    answers[r["ID"]] = r["Answer"]

    def table(title: str, headers: list[str], required: str, skip_prefilled: str | None = None) -> list[dict]:
        if title not in wb.sheetnames:
            return []
        recs = []
        for r in _rows(wb[title], headers):
            if not r.get(required):
                continue
            rec = {_key(h): r[h] for h in headers}
            if skip_prefilled and not any(rec[k] for k in rec if k not in (skip_prefilled, "detected")):
                continue  # untouched prefilled row
            recs.append(rec)
        return recs

    discovery: dict[str, Any] = {
        "imported_at": datetime.now().isoformat(timespec="seconds"),
        "source_file": path.name,
        "answers": answers,
        "questions": questions,
        "working_well": table("E - What works", LIST_HEADERS, "Description"),
        "challenges": table("I - Challenges", CHALLENGE_HEADERS, "Description"),
        "providers": table("E - Providers", PROVIDER_HEADERS, "Service", skip_prefilled="service"),
        "sites": table("E - Sites & network", SITE_HEADERS, "Site", skip_prefilled="site"),
        "issues": table("I - Issue log", ISSUE_HEADERS, "Issue"),
        "stakeholders": table("N - Stakeholders", STAKEHOLDER_HEADERS, "Name"),
        "actions": table("N - Actions", ACTION_HEADERS, "Action"),
        "industry": {"label": answers.get("E-01"), "selected_points": [], "answers": {}},
    }
    if "I - Industry" in wb.sheetnames:
        ws = wb["I - Industry"]
        rows = list(ws.iter_rows(values_only=True))
        for r in rows[1:]:
            if r and isinstance(r[0], str) and r[0].startswith("IND-"):
                discovery["industry"]["answers"][r[0]] = _val(r[2])
                questions[r[0]] = r[1]
        try:
            start = next(i for i, r in enumerate(rows) if r and r[0] == INDUSTRY_HEADERS[0]) + 1
        except StopIteration:
            start = len(rows)
        for r in rows[start:]:
            if r and r[0] and str(r[1] or "").strip().upper().startswith("Y"):
                discovery["industry"]["selected_points"].append({"point": r[0], "comment": _val(r[2])})
    for i, issue in enumerate(discovery["issues"], 1):
        issue["id"] = issue.get("id") or i
    return discovery
