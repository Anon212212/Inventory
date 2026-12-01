"""Client-facing EOIN PowerPoint, structured as Environment, Objectives, Issues and Next steps.

Never includes internal qualification data (budget, competition, stakeholder stance) - see qualification.py.

Built with python-pptx using native shapes, tables and charts so everything stays editable. Pass a
company .pptx/.potx template to inherit its master, fonts and branding (the 'Blank' layout is used).
Speaker notes carry the detail so slides stay light.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from .. import catalog, checklist, industries, providers
from ..qualification import LETTERS
from ..findings import SEVERITIES, Finding
from ..roadmap import HORIZON_LABELS, Roadmap
from ..rules.azure import spend_summary
from ..rules.util import money

SEV_RGB = {"critical": "C00000", "high": "E46C0A", "medium": "F2C200", "low": "5B9BD5", "info": "A6A6A6"}
GREEN, AMBER, GOLD, GREY, DARK, LIGHT = "2E8B57", "E46C0A", "BF9000", "A6A6A6", "262626", "F2F2F2"

# Findings chart groups the detailed areas into themes a client recognises.
THEMES = {
    "Licensing": "Licensing & cost", "Azure Cost": "Licensing & cost",
    "Security": "Identity & access", "Identity": "Identity & access", "Applications": "Identity & access",
    "Collaboration": "Collaboration & email", "Email": "Collaboration & email",
    "Devices": "Devices", "Detection & response": "Detection & response",
    "Azure Security": "Infrastructure & network", "Azure Resilience": "Infrastructure & network",
    "Azure Lifecycle": "Infrastructure & network", "Network": "Infrastructure & network",
    "AI": "AI", "Azure AI": "AI", "Client priorities": "Your priorities", "Providers": "Providers",
}


def _rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_.lstrip("#").upper())


def _short(text: Any, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


class Deck:
    def __init__(self, customer: str, company: str | None, brand: str, template: Path | None):
        self.prs = Presentation(str(template)) if template else Presentation()
        if template:
            self._clear_slides()
        else:
            self.prs.slide_width, self.prs.slide_height = Inches(13.333), Inches(7.5)
        self.W, self.H = self.prs.slide_width, self.prs.slide_height
        self.customer, self.company, self.brand = customer, company, brand.lstrip("#")
        self.layout = next((l for l in self.prs.slide_layouts if l.name.lower() == "blank"),
                           self.prs.slide_layouts[min(6, len(self.prs.slide_layouts) - 1)])
        self.n = 0

    def _clear_slides(self) -> None:
        ids = self.prs.slides._sldIdLst  # noqa: SLF001 - python-pptx has no public delete
        for sld in list(ids):
            self.prs.part.drop_rel(sld.rId)
            ids.remove(sld)

    # geometry helpers (inches relative to a 13.333 x 7.5 canvas, scaled to the real slide size)
    def x(self, inches: float) -> Emu:
        return Emu(int(self.W * inches / 13.333))

    def y(self, inches: float) -> Emu:
        return Emu(int(self.H * inches / 7.5))

    # -- primitives ----------------------------------------------------------------------
    def slide(self, title: str, subtitle: str | None = None, notes: str | None = None):
        s = self.prs.slides.add_slide(self.layout)
        for ph in list(s.placeholders):
            ph._element.getparent().remove(ph._element)  # noqa: SLF001
        self.n += 1
        self.text(s, 0.5, 0.3, 12.3, 0.7, title, 28, bold=True, color=self.brand)
        bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, self.x(0.5), self.y(1.0), self.x(1.2), self.y(0.06))
        self._fill(bar, self.brand)
        if subtitle:
            self.text(s, 0.5, 1.1, 12.3, 0.45, subtitle, 14, color="595959")
        footer = f"{self.customer}  ·  EOIN review" + (f"  ·  {self.company}" if self.company else "")
        self.text(s, 0.5, 7.05, 10, 0.3, footer, 9, color="7F7F7F")
        self.text(s, 12.2, 7.05, 0.7, 0.3, str(self.n), 9, color="7F7F7F", align=PP_ALIGN.RIGHT)
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def _fill(self, shape, hex_: str, line: bool = False) -> None:
        shape.fill.solid()
        shape.fill.fore_color.rgb = _rgb(hex_)
        if not line:
            shape.line.fill.background()

    def text(self, s, x, y, w, h, text, size=14, bold=False, color=DARK, align=None, italic=False,
             anchor=MSO_ANCHOR.TOP):
        tb = s.shapes.add_textbox(self.x(x), self.y(y), self.x(w), self.y(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = text
        r.font.size, r.font.bold, r.font.italic = Pt(size), bold, italic
        r.font.color.rgb = _rgb(color)
        if align:
            p.alignment = align
        return tb

    def bullets(self, s, x, y, w, h, items: list[str], size=14, color=DARK, empty="", bullet="•"):
        tb = s.shapes.add_textbox(self.x(x), self.y(y), self.x(w), self.y(h))
        tf = tb.text_frame
        tf.word_wrap = True
        items = items or ([empty] if empty else [])
        for i, item in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            r = p.add_run()
            is_placeholder = item == empty and empty
            r.text = item if is_placeholder else f"{bullet} {item}"
            r.font.size = Pt(size)
            r.font.italic = bool(is_placeholder)
            r.font.color.rgb = _rgb("7F7F7F" if is_placeholder else color)
            p.space_after = Pt(6)
        return tb

    def box(self, s, x, y, w, h, fill=LIGHT, title=None, title_fill=None, title_size=14):
        shape = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, self.x(x), self.y(y), self.x(w), self.y(h))
        self._fill(shape, fill)
        if title:
            band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, self.x(x), self.y(y), self.x(w), self.y(0.5))
            self._fill(band, title_fill or self.brand)
            tf = band.text_frame
            tf.margin_left = Inches(0.15)
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            r = tf.paragraphs[0].add_run()
            r.text = title
            r.font.size, r.font.bold = Pt(title_size), True
            r.font.color.rgb = _rgb("FFFFFF")
        return shape

    def kpi(self, s, x, y, w, h, value: str, label: str, color: str | None = None):
        self.box(s, x, y, w, h, fill=LIGHT)
        self.text(s, x, y + 0.15, w, h * 0.55, value, 28, bold=True, color=color or self.brand, align=PP_ALIGN.CENTER)
        self.text(s, x + 0.1, y + h * 0.58, w - 0.2, h * 0.4, label, 11, color="595959", align=PP_ALIGN.CENTER)

    def table(self, s, x, y, w, headers: list[str], rows: list[list[Any]], widths: list[float], size=11,
              row_h=0.36, sev_col: int | None = None):
        rows = rows or [["—"] + [""] * (len(headers) - 1)]
        shape = s.shapes.add_table(len(rows) + 1, len(headers), self.x(x), self.y(y), self.x(w),
                                   self.y(row_h * (len(rows) + 1)))
        t = shape.table
        for i, wd in enumerate(widths):
            t.columns[i].width = self.x(wd)
        for c, h in enumerate(headers):
            cell = t.cell(0, c)
            cell.text = h
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(self.brand)
            para = cell.text_frame.paragraphs[0]
            para.runs[0].font.size, para.runs[0].font.bold = Pt(size), True
            para.runs[0].font.color.rgb = _rgb("FFFFFF")
        for r, row in enumerate(rows, 1):
            for c, val in enumerate(row):
                cell = t.cell(r, c)
                cell.text = "" if val is None else str(val)
                cell.fill.solid()
                cell.fill.fore_color.rgb = _rgb("FFFFFF" if r % 2 else LIGHT)
                run = cell.text_frame.paragraphs[0].runs
                if run:
                    run[0].font.size = Pt(size)
                    run[0].font.color.rgb = _rgb(DARK)
                if sev_col is not None and c == sev_col and str(val).lower() in SEV_RGB:
                    cell.fill.fore_color.rgb = _rgb(SEV_RGB[str(val).lower()])
                    if run:
                        run[0].font.color.rgb = _rgb("FFFFFF")
                        run[0].font.bold = True
        return shape

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.prs.save(str(path))
        return path


# -- slide builders -------------------------------------------------------------------------

def build_deck(path: Path, customer: str, currency: str, snaps: dict[str, dict], findings: list[Finding],
               discovery: dict | None = None, meta: dict | None = None, company: str | None = None,
               brand: str = "1F3864", template: Path | None = None) -> Path:
    discovery, meta = discovery or {}, meta or {}
    d = Deck(customer, company, brand, template)
    rm = Roadmap(findings)
    m365, azure = snaps.get("m365"), snaps.get("azure")
    actionable = [f for f in findings if f.area != "Data gaps"]

    _title(d, customer, company)
    _agenda(d)

    _divider(d, "E", ["Your environment at a glance", "Providers, connectivity and DNS"])
    _at_a_glance(d, m365, azure, currency, rm)
    _providers(d, discovery, m365, azure)

    _divider(d, "O", ["Your objectives and priorities", "Industry context"])
    _objectives(d, discovery)
    _industry(d, discovery, meta)

    issue_items = ["What we heard", "Key findings and top risks", "Savings opportunities"]
    issue_items += (["Security hardening scorecard"] if m365 else []) + ["AI readiness", "Issue log"]
    _divider(d, "I", issue_items)
    _what_we_heard(d, discovery)
    if actionable:
        _findings_overview(d, rm, currency)
        _top_risks(d, actionable)
    _savings(d, findings, currency, rm)
    if m365:
        _scorecard(d, findings, m365)
    _ai(d, findings)
    _issue_log(d, discovery, findings)

    _divider(d, "N", ["Roadmap: now, next, later", "How we can help", "Agreed next steps and timeline"])
    _roadmap(d, rm)
    _next_steps(d, rm, currency)
    _agreed_actions(d, discovery)
    _appendix(d, snaps, findings, discovery)
    return d.save(path)


def _title(d: Deck, customer: str, company: str | None) -> None:
    s = d.prs.slides.add_slide(d.layout)
    for ph in list(s.placeholders):
        ph._element.getparent().remove(ph._element)  # noqa: SLF001
    d.n += 1
    band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, d.y(2.2), d.W, d.y(2.6))
    d._fill(band, d.brand)
    d.text(s, 0.8, 2.45, 11.5, 1.0, customer, 40, bold=True, color="FFFFFF")
    d.text(s, 0.8, 3.45, 11.5, 0.6, "EOIN review: Environment · Objectives · Issues · Next steps", 22, color="FFFFFF")
    d.text(s, 0.8, 4.05, 11.5, 0.5, date.today().strftime("%d %B %Y"), 14, color="D9D9D9")
    if company:
        d.text(s, 0.8, 5.4, 11.5, 0.5, f"Prepared by {company}", 16, color="595959")
    d.text(s, 0.8, 6.7, 11.5, 0.4, "Confidential - prepared for " + customer, 10, color="7F7F7F")


LETTER_RGB = {"E": "2E75B6", "O": "2E8B57", "I": "E46C0A", "N": "7030A0"}


def _agenda(d: Deck) -> None:
    s = d.slide("Agenda", "EOIN: four questions that structure this review")
    for i, (k, (name, question)) in enumerate(LETTERS.items()):
        x = 0.5 + i * 3.13
        tile = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, d.x(x), d.y(1.8), d.x(2.93), d.y(4.6))
        d._fill(tile, LIGHT)
        band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, d.x(x), d.y(1.8), d.x(2.93), d.y(1.9))
        d._fill(band, LETTER_RGB[k])
        d.text(s, x, 1.85, 2.93, 1.3, k, 66, bold=True, color="FFFFFF", align=PP_ALIGN.CENTER)
        d.text(s, x, 3.1, 2.93, 0.5, name, 20, bold=True, color="FFFFFF", align=PP_ALIGN.CENTER)
        d.text(s, x + 0.2, 3.95, 2.53, 2.3, question, 15, color=DARK, align=PP_ALIGN.CENTER)


def _divider(d: Deck, letter: str, items: list[str]) -> None:
    name, question = LETTERS[letter]
    s = d.prs.slides.add_slide(d.layout)
    for ph in list(s.placeholders):
        ph._element.getparent().remove(ph._element)  # noqa: SLF001
    d.n += 1
    band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, d.x(4.6), d.H)
    d._fill(band, LETTER_RGB[letter])
    d.text(s, 0, 1.6, 4.6, 2.6, letter, 160, bold=True, color="FFFFFF", align=PP_ALIGN.CENTER)
    d.text(s, 0, 4.5, 4.6, 0.7, name, 30, bold=True, color="FFFFFF", align=PP_ALIGN.CENTER)
    d.text(s, 5.3, 1.6, 7.5, 1.2, question, 28, bold=True, color=LETTER_RGB[letter])
    d.bullets(s, 5.3, 3.1, 7.5, 3.5, items, 18, color="404040")
    d.text(s, 12.2, 7.05, 0.7, 0.3, str(d.n), 9, color="7F7F7F", align=PP_ALIGN.RIGHT)


def _what_we_heard(d: Deck, disc: dict) -> None:
    good = [_short(f"{w['description']}" + (f" ({w['area']})" if w.get("area") else ""), 110)
            for w in disc.get("working_well", [])][:7]
    bad = [_short(f"{c['description']}" + (f" ({c['area']})" if c.get("area") else ""), 110)
           for c in sorted(disc.get("challenges", []),
                           key=lambda c: ["high", "medium", "low", ""].index((c.get("impact") or "").lower())
                           if (c.get("impact") or "").lower() in ("high", "medium", "low") else 3)][:7]
    s = d.slide("What we heard", "Your view of IT today - in your words",
                notes="Play back what the client told us before presenting findings. Confirm nothing is missing.")
    d.box(s, 0.5, 1.7, 6.0, 5.1, title="What's working well", title_fill=GREEN)
    d.bullets(s, 0.7, 2.35, 5.6, 4.4, good, 14, empty="[Capture in the discovery workshop: what do you value about IT today?]")
    d.box(s, 6.83, 1.7, 6.0, 5.1, title="Challenges", title_fill=AMBER)
    d.bullets(s, 7.03, 2.35, 5.6, 4.4, bad, 14, empty="[Capture in the discovery workshop: what frustrates you or holds the business back?]")


def _industry(d: Deck, disc: dict, meta: dict) -> None:
    ind = disc.get("industry") or {}
    label, points = industries.resolve(ind.get("label") or meta.get("industry"))
    selected = [p["point"] + (f" - {p['comment']}" if p.get("comment") else "") for p in ind.get("selected_points", [])]
    told = [v for k, v in sorted((ind.get("answers") or {}).items()) if v]
    s = d.slide(f"Industry context: {label}", "Pressures we see across the sector, and what you told us",
                notes="Industry talking points are prompts to validate with the client - adjust to their situation.")
    d.box(s, 0.5, 1.7, 6.6, 5.1, title="Across the industry")
    d.bullets(s, 0.7, 2.35, 6.2, 4.4, [_short(p, 140) for p in (selected or points)][:7], 13)
    d.box(s, 7.4, 1.7, 5.43, 5.1, title="What you told us")
    d.bullets(s, 7.6, 2.35, 5.03, 4.4, [_short(t, 160) for t in told][:6], 13,
              empty="[Ask: What are the biggest challenges facing your industry right now? What is changing?]")


def _objectives(d: Deck, disc: dict) -> None:
    a = disc.get("answers", {})
    s = d.slide("Your objectives and priorities", "The outcomes this roadmap is designed to deliver")
    quads = [("The outcome you want", a.get("O-01")), ("Priorities for the next 12-24 months", a.get("O-02")),
             ("Why now", a.get("O-03")), ("How we'll measure success", a.get("O-04"))]
    for i, (title, body) in enumerate(quads):
        col, row = i % 2, i // 2
        x, y = 0.5 + col * 6.33, 1.6 + row * 2.65
        d.box(s, x, y, 6.0, 2.45, title=title, title_fill=LETTER_RGB["O"])
        if body:
            d.text(s, x + 0.2, y + 0.65, 5.6, 1.7, _short(body, 330), 14)
        else:
            d.text(s, x + 0.2, y + 0.65, 5.6, 1.7, "[Capture in the workshop]", 13, italic=True, color="7F7F7F")
    notes = [f"{label}: {a[q]}" for label, q in (("If nothing changes", "O-05"), ("Growth plans", "O-06"),
                                                 ("AI ambitions", "O-07"), ("Success for this review", "O-08")) if a.get(q)]
    if notes:
        s.notes_slide.notes_text_frame.text = "\n".join(notes)


def _agreed_actions(d: Deck, disc: dict) -> None:
    """Client-safe next steps: agreed actions and key dates only (no budget, competition or stance)."""
    acts = disc.get("actions", [])
    timeline = (disc.get("answers") or {}).get("N-03")
    s = d.slide("Agreed next steps", "What happens next, who owns it and by when")
    if acts:
        rows = [[_short(x.get("action"), 80), x.get("owner") or "", x.get("due_date") or "", x.get("status") or "Open"]
                for x in acts[:8]]
        d.table(s, 0.5, 1.6, 8.3, ["Action", "Owner", "Due", "Status"], rows, [4.8, 1.5, 1.1, 0.9], 12, 0.45)
    else:
        d.text(s, 0.5, 1.7, 8.3, 0.6, "[Agree the next actions, owners and dates with the client]", 14, italic=True,
               color="7F7F7F")
    d.box(s, 9.1, 1.6, 3.73, 4.0, title="Key dates", title_fill=LETTER_RGB["N"])
    d.text(s, 9.3, 2.25, 3.33, 3.2, _short(timeline, 300) if timeline else "[Renewals, audits, insurance, board dates]",
           13, italic=not timeline, color=DARK if timeline else "7F7F7F")


def _at_a_glance(d: Deck, m365, azure, currency: str, rm: Roadmap) -> None:
    s = d.slide("Your environment at a glance", "What the automated discovery found")
    tiles: list[tuple[str, str, str | None]] = []
    if m365:
        users = m365.get("users", [])
        members = [u for u in users if u["user_type"] == "Member"]
        tiles += [(f"{sum(1 for u in members if u['enabled'])}", "Active M365 accounts", None),
                  (f"{sum(1 for u in members if u.get('sku_ids'))}", "Licensed users", None),
                  (f"{sum(1 for u in users if u['user_type'] == 'Guest')}", "Guest accounts", None)]
        ss = (m365.get("security") or {}).get("secure_score")
        if ss and ss.get("max"):
            pct = 100 * float(ss["current"]) / float(ss["max"])
            tiles.append((f"{pct:.0f}%", "Microsoft Secure Score", SEV_RGB["high"] if pct < 50 else None))
    if azure:
        tiles += [(str(len(azure.get("subscriptions", []))), "Azure subscriptions", None),
                  (str(len(azure.get("vms", []))), "Azure virtual machines", None)]
        spend = spend_summary(azure)
        if spend:
            tiles.append((money(spend["monthly_average"], spend["currency"] or currency), "Azure spend / month", None))
        scores = [x for x in azure.get("defender_scores", []) if x.get("max")]
        if scores:
            pct = 100 * sum(x["current"] for x in scores) / sum(x["max"] for x in scores)
            tiles.append((f"{pct:.0f}%", "Defender for Cloud score", SEV_RGB["high"] if pct < 50 else None))
    tiles.append((money(rm.annual_saving, currency), "Indicative savings / year", GREEN))
    for i, (value, label, color) in enumerate(tiles[:10]):
        col, row = i % 5, i // 5
        d.kpi(s, 0.5 + col * 2.5, 1.7 + row * 1.85, 2.3, 1.6, value, label, color)
    y = 1.7 + (min(len(tiles), 10) + 4) // 5 * 1.85 + 0.1
    lines = []
    if m365:
        caps = catalog.capabilities(m365)
        lines.append("Identity: " + ("synchronised from on-prem Active Directory"
                                     if (m365.get("tenant") or {}).get("directory_sync") else "cloud-only"))
        if caps:
            lines.append("Security licensing: " + ", ".join(catalog.capability_name(k) for k in sorted(caps)))
    if lines:
        d.bullets(s, 0.5, y, 12.3, 7.0 - y, lines, 13)


def _providers(d: Deck, disc: dict, m365, azure) -> None:
    provs = [p for p in disc.get("providers", []) if p.get("provider")]
    sites = disc.get("sites", [])
    det = providers.detected_from_snapshot(m365)["domains"]
    s = d.slide("Providers, connectivity and DNS", "Who delivers what today",
                notes="Detected values come from public DNS; confirm with the client.")
    rows = [[_short(p["service"], 38), _short(p.get("provider"), 24), p.get("contract_end") or "",
             p.get("satisfaction") or ""] for p in provs][:9]
    d.text(s, 0.5, 1.6, 6.5, 0.4, "Providers", 16, bold=True, color=d.brand)
    if rows:
        d.table(s, 0.5, 2.05, 6.4, ["Service", "Provider", "Contract end", "Rating"], rows, [2.6, 1.9, 1.2, 0.7], 10, 0.32)
    else:
        d.text(s, 0.5, 2.05, 6.4, 0.6, "[Capture providers, contract dates and satisfaction in the workshop]", 12,
               italic=True, color="7F7F7F")
    d.text(s, 7.2, 1.6, 5.6, 0.4, "Sites & firewalls", 16, bold=True, color=d.brand)
    if sites:
        srows = [[_short(x["site"], 16), _short(x.get("isp"), 14), "Yes" if x.get("backup_link") else "No",
                  _short(" ".join(v for v in (x.get("firewall_vendor"), x.get("firewall_model")) if v), 20),
                  x.get("firewall_support_expiry") or ""] for x in sites][:6]
        d.table(s, 7.2, 2.05, 5.6, ["Site", "ISP", "Backup", "Firewall", "Support to"], srows,
                [1.2, 1.1, 0.7, 1.5, 1.1], 10, 0.32)
    else:
        d.text(s, 7.2, 2.05, 5.6, 0.6, "[Capture ISP, bandwidth, backup link and firewall per site]", 12,
               italic=True, color="7F7F7F")
    a = disc.get("answers", {})
    dns_lines = []
    hosts = sorted({x["dns_host"] for x in det if x["dns_host"]})
    filters = sorted({x["mail_filter"] for x in det if x["mail_filter"]})
    senders = sorted({z for x in det for z in x["senders"]})
    dns_lines.append("DNS hosted at: " + (a.get("DNS-01") or ", ".join(hosts) or "unknown"))
    if a.get("DNS-02"):
        dns_lines.append("Registrar: " + a["DNS-02"])
    dns_lines.append("Email filtering: " + (a.get("DNS-04") or ", ".join(filters) or "unknown"))
    if senders:
        dns_lines.append("Services sending mail as you: " + ", ".join(senders))
    if azure:
        dns_lines.append(f"Cloud: Azure ({len(azure.get('subscriptions', []))} subscriptions)")
    d.box(s, 7.2, 4.55, 5.63, 2.3, title="DNS, email & cloud")
    d.bullets(s, 7.35, 5.15, 5.35, 1.7, [_short(x, 110) for x in dns_lines], 11)


def _findings_overview(d: Deck, rm: Roadmap, currency: str) -> None:
    real = [f for f in rm.findings if f.area != "Data gaps"]
    themes = list(dict.fromkeys(THEMES.get(f.area, f.area) for f in sorted(real, key=lambda f: list(THEMES).index(f.area)
                                                                          if f.area in THEMES else 99)))
    s = d.slide("Key findings", f"{len(real)} findings across {len(themes)} themes",
                notes="Themes: " + "; ".join(f"{t}: " + ", ".join(sorted({f.area for f in real
                                                                           if THEMES.get(f.area, f.area) == t}))
                                             for t in themes))
    data = CategoryChartData()
    data.categories = themes
    for sev in SEVERITIES[:4]:
        data.add_series(sev.capitalize(), [sum(1 for f in real if THEMES.get(f.area, f.area) == t and f.severity == sev)
                                           for t in themes])
    gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, d.x(0.5), d.y(1.6), d.x(8.2), d.y(5.3), data)
    chart = gf.chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(11)
    chart.category_axis.tick_labels.font.size = Pt(11)
    chart.category_axis.reverse_order = True
    chart.value_axis.tick_labels.font.size = Pt(10)
    chart.value_axis.has_major_gridlines = False
    for series, sev in zip(chart.series, SEVERITIES[:4]):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = _rgb(SEV_RGB[sev])
    counts = rm.by_severity()
    d.kpi(s, 9.1, 1.7, 3.7, 1.5, str(counts["critical"]), "Critical issues", SEV_RGB["critical"])
    d.kpi(s, 9.1, 3.4, 3.7, 1.5, str(counts["high"]), "High-risk issues", SEV_RGB["high"])
    d.kpi(s, 9.1, 5.1, 3.7, 1.5, money(rm.monthly_saving, currency), "Indicative savings / month", GREEN)


def _top_risks(d: Deck, actionable: list[Finding]) -> None:
    risks = [f for f in actionable if f.severity in ("critical", "high") and f.area != "Client priorities"]
    if not risks:
        return
    risks.sort(key=lambda f: SEVERITIES.index(f.severity))
    s = d.slide("Top risks", "The issues we would address first",
                notes="\n\n".join(f"{f.id} {f.title}: {f.summary}" for f in risks[:8]))
    rows = [[f.severity, _short(f.title, 70), f.area, _short(f.recommendation, 105)] for f in risks[:7]]
    d.table(s, 0.5, 1.55, 12.33, ["Severity", "Finding", "Area", "What we recommend"], rows,
            [1.1, 4.1, 1.7, 5.43], 11, 0.62, sev_col=0)
    if len(risks) > 7:
        d.text(s, 0.5, 6.72, 12, 0.3, f"+ {len(risks) - 7} more critical/high findings in the detailed report", 11,
               italic=True, color="7F7F7F")


def _savings(d: Deck, findings: list[Finding], currency: str, rm: Roadmap) -> None:
    cost = sorted([f for f in findings if f.monthly_saving], key=lambda f: -(f.monthly_saving or 0))
    if not cost:
        return
    s = d.slide("Savings opportunities", "Indicative - based on list prices and Azure Advisor; to be validated",
                notes="Savings may overlap between findings and depend on contract terms (renewal dates, CSP/EA).")
    rows = [[_short(f.title, 70), f.area, money(f.monthly_saving, currency), money(f.annual_saving, currency)]
            for f in cost[:9]]
    d.table(s, 0.5, 1.7, 8.6, ["Opportunity", "Area", "Per month", "Per year"], rows, [4.6, 1.6, 1.2, 1.2], 11, 0.45)
    d.kpi(s, 9.5, 1.7, 3.3, 1.8, money(rm.monthly_saving, currency), "Per month", GREEN)
    d.kpi(s, 9.5, 3.7, 3.3, 1.8, money(rm.annual_saving, currency), "Per year", GREEN)


def _scorecard(d: Deck, findings: list[Finding], m365: dict) -> None:
    rows = checklist.evaluate(findings, m365.get("sections", {}))
    s = d.slide("Security hardening scorecard", "20 first-pass checks across identity, access, collaboration, data "
                                                "and response",
                notes=checklist.SOURCE + "\n\n" + "\n".join(f"{r['number']}. {r['check']}: {r['status']} {r['findings']}"
                                                            for r in rows))
    for i, r in enumerate(rows):
        col, row = i % 5, i // 5
        x, y = 0.5 + col * 2.5, 1.55 + row * 1.22
        if r["status"] == "Issues found":
            fill = {"critical": SEV_RGB["critical"], "high": SEV_RGB["high"], "medium": GOLD}.get(
                r["worst_severity"], SEV_RGB["low"])
        elif r["status"] == "No issues found" or r["status"].startswith("Delivered"):
            fill = GREEN
        else:
            fill = GREY
        tile = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, d.x(x), d.y(y), d.x(2.3), d.y(1.1))
        d._fill(tile, fill)
        tf = tile.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.08)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        run = p.add_run()
        run.text = f"{r['number']}. {_short(r['check'], 58)}"
        run.font.size, run.font.bold = Pt(10), True
        run.font.color.rgb = _rgb("FFFFFF")
        p2 = tf.add_paragraph()
        run2 = p2.add_run()
        run2.text = r["status"] if r["status"] != "Partially automated - manual review" else "Partly automated"
        run2.font.size = Pt(9)
        run2.font.color.rgb = _rgb("FFFFFF")
    legend = [("Critical", SEV_RGB["critical"]), ("High", SEV_RGB["high"]), ("Medium", GOLD), ("Low", SEV_RGB["low"]),
              ("No issues", GREEN), ("Manual / not assessed", GREY)]
    for i, (label, colour) in enumerate(legend):
        sw = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, d.x(0.5 + i * 2.05), d.y(6.55), d.x(0.2), d.y(0.18))
        d._fill(sw, colour)
        d.text(s, 0.75 + i * 2.05, 6.47, 1.8, 0.3, label, 10, color="595959")


def _ai(d: Deck, findings: list[Finding]) -> None:
    ai = [f for f in findings if f.area in ("AI", "Azure AI")]
    if not ai:
        return
    s = d.slide("AI readiness", "Adoption, governance and shadow AI",
                notes="\n\n".join(f"{f.id} {f.title}: {f.summary}" for f in ai))
    for i, f in enumerate(ai[:6]):
        col, row = i % 2, i // 2
        x, y = 0.5 + col * 6.33, 1.6 + row * 1.75
        d.box(s, x, y, 6.0, 1.6)
        chip = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, d.x(x), d.y(y), d.x(0.12), d.y(1.6))
        d._fill(chip, SEV_RGB[f.severity])
        d.text(s, x + 0.25, y + 0.1, 5.6, 0.5, _short(f.title, 70), 14, bold=True)
        d.text(s, x + 0.25, y + 0.6, 5.6, 0.95, _short(f.recommendation, 190), 11, color="404040")


def _issue_log(d: Deck, disc: dict, findings: list[Finding]) -> None:
    issues = [i for i in disc.get("issues", [])]
    by_title = {f.title: f for f in findings if f.area == "Client priorities"}
    s = d.slide("Issue log", "Issues you raised, and where they sit in the roadmap",
                notes="Each open issue from the workshop is carried into the roadmap as a client priority.")
    if not issues:
        d.text(s, 0.5, 1.8, 12, 0.8, "[No issues logged yet - capture them in the questionnaire's Issue log tab]", 14,
               italic=True, color="7F7F7F")
        return
    rows = []
    for i in issues[:10]:
        f = by_title.get((i.get("issue") or "")[:120])
        rows.append([i.get("id"), _short(i.get("issue"), 70), i.get("area") or "", i.get("impact") or "",
                     HORIZON_LABELS[f.horizon].split(" (")[0] if f else (i.get("status") or ""),
                     i.get("owner") or "", i.get("status") or "Open"])
    d.table(s, 0.5, 1.6, 12.33, ["#", "Issue", "Area", "Impact", "Roadmap", "Owner", "Status"], rows,
            [0.5, 5.1, 2.0, 1.0, 1.2, 1.4, 1.13], 11, 0.45)


def _roadmap(d: Deck, rm: Roadmap) -> None:
    s = d.slide("Roadmap", "Prioritised by risk, value and effort",
                notes="\n".join(f"{h}: " + "; ".join(f.title for f in fs) for h, fs in rm.phases.items()))
    colours = {"Now": SEV_RGB["critical"], "Next": AMBER, "Later": SEV_RGB["low"]}
    for i, (h, fs) in enumerate(rm.phases.items()):
        x = 0.5 + i * 4.18
        d.box(s, x, 1.6, 3.98, 5.3, title=HORIZON_LABELS[h], title_fill=colours[h])
        items = [_short(f.title, 62) for f in fs[:9]]
        if len(fs) > 9:
            items.append(f"+ {len(fs) - 9} more")
        d.bullets(s, x + 0.15, 2.2, 3.7, 4.6, items, 11, empty="—")


def _next_steps(d: Deck, rm: Roadmap, currency: str) -> None:
    ops = rm.opportunities()
    if not ops:
        return
    s = d.slide("Recommended next steps", "How we can help")
    rows = [[_short(o["opportunity"], 55), o["horizon"], o["top_severity"], len(o["findings"]),
             money(o["monthly_saving"], currency) if o["monthly_saving"] else ""] for o in ops[:10]]
    d.table(s, 0.5, 1.6, 12.33, ["Engagement", "When", "Priority", "Findings", "Saving / month"], rows,
            [6.0, 1.4, 1.6, 1.3, 2.03], 12, 0.45, sev_col=2)


def _appendix(d: Deck, snaps: dict, findings: list[Finding], disc: dict) -> None:
    gaps = next((f for f in findings if f.area == "Data gaps"), None)
    s = d.slide("Appendix: approach and data sources")
    sources = []
    if snaps.get("m365"):
        sources.append(f"Microsoft 365 / Entra ID via Microsoft Graph (read-only), {snaps['m365'].get('collected_at', '')[:10]}")
    if snaps.get("azure"):
        sources.append(f"Azure via Resource Graph, Advisor, Defender for Cloud, Cost Management (Reader), "
                       f"{snaps['azure'].get('collected_at', '')[:10]}")
    if disc:
        sources.append(f"Discovery workshop questionnaire ({disc.get('source_file', 'questionnaire.xlsx')})")
    sources.append("Public DNS lookups for SPF, DKIM, DMARC, MX and name servers")
    sources.append("Savings are indicative (list prices / Azure Advisor) and may overlap; validate before contracting")
    d.text(s, 0.5, 1.5, 6, 0.4, "Sources", 16, bold=True, color=d.brand)
    d.bullets(s, 0.5, 1.95, 6.0, 4.8, sources, 12)
    d.text(s, 6.9, 1.5, 6, 0.4, "Not assessed (data gaps)", 16, bold=True, color=d.brand)
    gap_items = [f"{g.get('source', '')}: {g['data']}" for g in (gaps.items if gaps else [])][:12]
    d.bullets(s, 6.9, 1.95, 5.9, 4.8, [_short(g, 90) for g in gap_items], 11, empty="None - all sources collected")
