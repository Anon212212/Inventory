"""Discovery questionnaire: an Excel workbook filled in with the client during the workshop.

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

from . import industries, providers

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(color="FFFFFF", bold=True)
DETECTED_FONT = Font(color="7F7F7F", italic=True)
WRAP = Alignment(wrap_text=True, vertical="top")

QA_HEADERS = ["ID", "Question", "Answer", "Detected / prompt"]

BUSINESS = [
    ("BC-01", "Industry / sector", "Pick from the list or type your own"),
    ("BC-02", "Number of staff (and expected growth)", ""),
    ("BC-03", "Sites / offices and where people work (office, hybrid, field)", ""),
    ("BC-04", "Key business systems (ERP, CRM, finance, practice/case management...)", ""),
    ("BC-05", "Regulatory or compliance obligations (GDPR, NIS2, DORA, PCI DSS, ISO 27001, Cyber Essentials...)", ""),
    ("BC-06", "Business priorities for the next 12-24 months", ""),
    ("BC-07", "How is IT delivered today (internal team, MSP, hybrid)? Size of IT team", ""),
    ("BC-08", "Financial year end / budget cycle and who signs off IT spend", ""),
    ("BC-09", "Key stakeholders and decision makers", ""),
    ("BC-10", "What would a successful outcome from this review look like?", ""),
]

DNS = [
    ("DNS-01", "Where are your public DNS records hosted?", ""),
    ("DNS-02", "Who is your domain registrar, and when do the domains renew?", ""),
    ("DNS-03", "Who can change DNS records today (internal, MSP, web agency)? Is the login protected with MFA?", ""),
    ("DNS-04", "Email filtering / gateway in front of Microsoft 365", ""),
    ("DNS-05", "Other systems that send email as your domain (CRM, marketing, ticketing, finance, web forms)", ""),
    ("DNS-06", "Website hosting - where, and who manages it?", ""),
]

SECURITY = [
    ("SQ-01", "Any security incidents or near misses in the last 24 months? What happened?", ""),
    ("SQ-02", "Cyber insurance: insurer, renewal date, and controls they require", ""),
    ("SQ-03", "Antivirus / EDR product on laptops and servers", ""),
    ("SQ-04", "Backup solution(s) - what is backed up (incl. M365), and when was a restore last tested?", ""),
    ("SQ-05", "Disaster recovery / business continuity plan - does one exist, when was it last tested?", ""),
    ("SQ-06", "Who watches security alerts out of hours (internal, MSP, SOC/MDR, nobody)?", ""),
    ("SQ-07", "Security awareness training and phishing simulation", ""),
    ("SQ-08", "Remote access method (VPN, RDS/Citrix, Zero Trust, direct cloud)", ""),
    ("SQ-09", "Password manager in use?", ""),
    ("SQ-10", "Use of AI tools today (Copilot, ChatGPT, others) - sanctioned or not? Any AI policy?", ""),
]

INDUSTRY_QA = [
    ("IND-01", "What are the biggest challenges facing your industry right now?", ""),
    ("IND-02", "Regulatory or customer requirements that are changing", ""),
    ("IND-03", "What are competitors or peers doing with technology / AI?", ""),
]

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
        q["BC-01"] = f"Recorded as: {meta['industry']}"
    if m365:
        members = [u for u in m365.get("users", []) if u["user_type"] == "Member" and u["enabled"]]
        q["BC-02"] = f"Detected: {len(members)} enabled Microsoft 365 accounts"
        if (m365.get("tenant") or {}).get("directory_sync"):
            q["BC-07"] = "Accounts sync from on-prem Active Directory - who manages the AD servers?"
    if azure:
        subs = azure.get("subscriptions", [])
        offers = sorted({(s.get("offer") or "").split("_")[0] for s in subs if s.get("offer")})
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
        [f"Discovery workshop - {customer}"],
        [],
        ["How to use this workbook"],
        ["1. Work through the tabs with the client; type answers in the Answer column or the table rows."],
        ["2. Grey italic text is what the discovery tool detected automatically - confirm or correct it."],
        ["3. 'Challenges' captures broad pain points; 'Issue log' captures specific issues to fix (these become roadmap items)."],
        ["4. Save, then run:  estate import-questionnaire \"" + customer + "\"  and  estate report \"" + customer + "\""],
        [],
        ["Tabs"],
        ["Business context - who they are, priorities, compliance"],
        ["Working well - what they like about IT today (keep it, build on it)"],
        ["Challenges - what frustrates them or holds the business back"],
        ["Providers - every third party, contract dates and satisfaction"],
        ["Sites & network - ISP, bandwidth, backup links and firewalls per site"],
        ["DNS & domains - where DNS lives, who controls it, who sends mail as them"],
        ["Security & resilience - incidents, insurance, backup, DR, monitoring, AI use"],
        ["Industry - sector challenges (tick the relevant talking points)"],
        ["Issue log - specific issues raised, with impact and priority"],
    ]
    for r in intro:
        ws.append(r)
    ws["A1"].font = Font(size=16, bold=True)
    ws["A3"].font = ws["A9"].font = Font(bold=True)
    ws.column_dimensions["A"].width = 120

    _qa_sheet(wb, "Business context", BUSINESS, q_det)
    bc = wb["Business context"]
    labels = [v["label"] for v in industries.INDUSTRIES.values()] + ["Other"]
    dv = DataValidation(type="list", formula1='"' + ",".join(labels) + '"', allow_blank=True, showErrorMessage=False)
    bc.add_data_validation(dv)
    dv.add("C2")

    wl = _table_sheet(wb, "Working well", LIST_HEADERS, [], [26, 80, 20], blank_rows=15)
    _dropdown(wl, "A", AREAS)
    ch = _table_sheet(wb, "Challenges", CHALLENGE_HEADERS, [], [26, 80, 16, 20], blank_rows=15)
    _dropdown(ch, "A", AREAS)
    _dropdown(ch, "C", ["High", "Medium", "Low"])

    pv = _table_sheet(wb, "Providers", PROVIDER_HEADERS,
                      [[s, None, None, None, None, None, None, prov_det.get(s)] for s in PROVIDER_SERVICES],
                      [36, 24, 22, 14, 12, 12, 30, 44], blank_rows=6)
    _dropdown(pv, "F", ["1", "2", "3", "4", "5"])
    for row in pv.iter_rows(min_row=2):
        row[7].font = DETECTED_FONT
        row[3].number_format = "yyyy-mm-dd"

    st = _table_sheet(wb, "Sites & network", SITE_HEADERS, [["Head office"] + [None] * (len(SITE_HEADERS) - 1)],
                      [18, 8, 18, 16, 12, 18, 16, 16, 14, 14, 18, 14, 30], blank_rows=8)
    for row in st.iter_rows(min_row=2):
        row[9].number_format = "yyyy-mm-dd"

    _qa_sheet(wb, "DNS & domains", DNS, q_det)
    _qa_sheet(wb, "Security & resilience", SECURITY, q_det)

    label, points = industries.resolve(meta.get("industry"))
    ind = wb.create_sheet("Industry")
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

    il = _table_sheet(wb, "Issue log", ISSUE_HEADERS, [], [5, 60, 24, 14, 14, 18, 12, 18, 12, 40], blank_rows=25)
    _dropdown(il, "C", AREAS)
    _dropdown(il, "D", ["High", "Medium", "Low"])
    _dropdown(il, "E", ["High", "Medium", "Low"])
    _dropdown(il, "I", ["Open", "In progress", "Closed"])
    for row in il.iter_rows(min_row=2):
        row[6].number_format = "yyyy-mm-dd"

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
    for title in ("Business context", "DNS & domains", "Security & resilience"):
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
        "working_well": table("Working well", LIST_HEADERS, "Description"),
        "challenges": table("Challenges", CHALLENGE_HEADERS, "Description"),
        "providers": table("Providers", PROVIDER_HEADERS, "Service", skip_prefilled="service"),
        "sites": table("Sites & network", SITE_HEADERS, "Site", skip_prefilled="site"),
        "issues": table("Issue log", ISSUE_HEADERS, "Issue"),
        "industry": {"label": answers.get("BC-01"), "selected_points": [], "answers": {}},
    }
    if "Industry" in wb.sheetnames:
        ws = wb["Industry"]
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
