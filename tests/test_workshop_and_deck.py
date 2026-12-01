from datetime import datetime, timezone

from openpyxl import load_workbook
from pptx import Presentation

from eoin import pipeline, providers, questionnaire
from eoin.demo import build_azure_snapshot, build_discovery, build_snapshot
from eoin.engagement import Engagement
from eoin.rules import Context, run_rules

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_provider_detection():
    assert providers.dns_host(["ns1.blacknight.com", "ns2.blacknight.com"]) == "Blacknight"
    assert providers.dns_host(["kate.ns.cloudflare.com"]) == "Cloudflare"
    assert providers.dns_host(["ns1.someisp.ie"]) == "someisp.ie"
    assert providers.mail_filter(["eu-smtp-inbound-1.mimecast.com"]) == "Mimecast"
    assert providers.mail_senders("v=spf1 include:spf.protection.outlook.com include:sendgrid.net "
                                  "include:_spf.salesforce.com -all") == ["Microsoft 365", "SendGrid", "Salesforce"]


def test_questionnaire_prefill_and_roundtrip(tmp_path):
    snaps = {"m365": build_snapshot(), "azure": build_azure_snapshot()}
    path = questionnaire.build(tmp_path / "q.xlsx", "Acme", snaps, {"industry": "legal"})
    wb = load_workbook(path)
    assert ["Start here", "E - Environment", "E - What works", "E - Providers", "E - Sites & network",
            "E - DNS & domains", "O - Objectives", "I - Issues", "I - Challenges", "I - Industry", "I - Issue log",
            "N - Next steps", "N - Stakeholders", "N - Actions"] == wb.sheetnames
    dns = {r[0].value: r[3].value for r in wb["E - DNS & domains"].iter_rows(min_row=2)}
    assert "Blacknight" in dns["DNS-01"] and "SendGrid" in dns["DNS-05"]
    assert any("Client confidentiality" in str(c.value) for c in wb["I - Industry"]["A"])  # legal talking points seeded

    # simulate the workshop
    wb["E - Environment"]["C2"] = "Legal & professional services"
    wb["O - Objectives"]["C3"] = "Grow corporate clients"
    wb["E - What works"].append(["Microsoft 365", "Teams works well", "COO"])
    ch = wb["I - Challenges"]
    ch["A2"], ch["B2"], ch["C2"] = "Network & connectivity", "Cork outages", "High"
    wb["N - Next steps"]["C2"] = "Managing partner"
    sh = wb["N - Stakeholders"]
    sh["A2"], sh["C2"], sh["E2"] = "Jane", "Decision maker", "Champion"
    ac = wb["N - Actions"]
    ac["A2"], ac["B2"], ac["C2"] = "Send proposal", "Us", datetime(2026, 12, 20)
    pv = wb["E - Providers"]
    pv["B2"], pv["D2"], pv["F2"] = "Acme MSP", datetime(2027, 2, 1), "2"
    st = wb["E - Sites & network"]
    st["C2"], st["G2"], st["H2"], st["J2"] = "Eir", "SonicWall", "TZ400", datetime(2026, 6, 1)
    il = wb["I - Issue log"]
    il["B2"], il["D2"], il["E2"], il["F2"] = "VPN is slow", "High", "Medium", "Fee earners"
    il["B3"], il["I3"] = "Old closed issue", "Closed"
    ind = wb["I - Industry"]
    row = next(r for r in ind.iter_rows() if r[0].value and str(r[0].value).startswith("Business email compromise"))
    row[1].value, row[2].value = "Y", "Happened in 2025"
    wb.save(path)

    disc = questionnaire.load(path)
    assert disc["answers"]["E-01"] == "Legal & professional services" and disc["answers"]["O-02"] == "Grow corporate clients"
    assert disc["answers"]["N-01"] == "Managing partner" and disc["stakeholders"][0]["influence"] == "Decision maker"
    assert disc["actions"] == [{"action": "Send proposal", "owner": "Us", "due_date": "2026-12-20", "status": None}]
    assert disc["working_well"][0]["description"] == "Teams works well"
    assert disc["challenges"][0]["impact"] == "High"
    assert len(disc["providers"]) == 1  # untouched prefilled rows (detected hint only) are not imported
    msp = next(p for p in disc["providers"] if p["provider"] == "Acme MSP")
    assert msp["contract_end"] == "2027-02-01" and msp["satisfaction"] == "2"
    assert disc["sites"][0]["firewall_support_expiry"] == "2026-06-01" and disc["sites"][0]["site"] == "Head office"
    assert [i["issue"] for i in disc["issues"]] == ["VPN is slow", "Old closed issue"]
    assert disc["industry"]["selected_points"][0]["comment"] == "Happened in 2025"

    findings = {f.id: f for f in run_rules(Context({}, {}, "USD", NOW, discovery=disc))}
    assert findings["CLI-001"].title == "VPN is slow" and findings["CLI-001"].severity == "high"
    assert findings["CLI-001"].horizon == "Next" and "CLI-002" not in findings  # closed issue skipped
    assert findings["NET-001"].severity == "high"  # firewall support expired
    assert findings["NET-002"].affected == 1      # no backup link
    assert findings["PRV-001"].items[0]["provider"] == "Acme MSP" and findings["PRV-002"].affected == 1


def test_untouched_prefilled_rows_are_ignored(tmp_path):
    path = questionnaire.build(tmp_path / "q.xlsx", "Acme", {}, {})
    disc = questionnaire.load(path)
    assert disc["providers"] == [] and disc["sites"] == [] and disc["issues"] == []
    assert run_rules(Context({}, {}, "USD", NOW, discovery=disc)) == []


def _slide_titles(path):
    prs = Presentation(str(path))
    titles = []
    for s in prs.slides:
        texts = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        titles.append(texts[0] if texts else "")
    return prs, titles


def test_full_deck(tmp_path):
    eng = Engagement.create("Acme Law", root=tmp_path, industry="legal")
    eng.write_json("m365.json", build_snapshot())
    eng.write_json("azure.json", build_azure_snapshot())
    eng.write_json("discovery.json", build_discovery())
    pipeline.analyze(eng)
    xlsx, md, pptx = pipeline.report(eng, company="My Co")
    prs, titles = _slide_titles(pptx)
    for expected in ("Agenda", "What we heard", "Industry context: Legal & professional services",
                     "Your objectives and priorities", "Agreed next steps",
                     "Your environment at a glance", "Providers, connectivity and DNS", "Key findings", "Top risks",
                     "Savings opportunities", "Security hardening scorecard", "AI readiness", "Issue log", "Roadmap",
                     "Recommended next steps", "Appendix: approach and data sources"):
        assert expected in titles, expected
    charts = [sh for s in prs.slides for sh in s.shapes if sh.has_chart]
    assert charts, "findings chart should be a native, editable chart"
    issue_slide = prs.slides[titles.index("Issue log")]
    table_text = " ".join(c.text for sh in issue_slide.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
    assert "Cork office internet outages" in table_text
    assert "Client issue log" in load_workbook(xlsx).sheetnames


def test_deck_with_only_questionnaire_and_template(tmp_path):
    tpl = tmp_path / "template.pptx"
    p = Presentation()
    p.slides.add_slide(p.slide_layouts[0])  # template sample slide must be removed
    p.save(str(tpl))
    eng = Engagement.create("Small Co", root=tmp_path)
    eng.write_json("discovery.json", build_discovery())
    pipeline.analyze(eng)
    _, _, pptx = pipeline.report(eng, template=tpl)
    prs, titles = _slide_titles(pptx)
    assert titles[0] == "Small Co" and "What we heard" in titles and "Security hardening scorecard" not in titles
    assert prs.slide_width == p.slide_width  # template size kept


def test_deck_without_discovery_shows_prompts(tmp_path):
    eng = Engagement.create("NoWorkshop", root=tmp_path)
    eng.write_json("m365.json", build_snapshot())
    pipeline.analyze(eng)
    _, _, pptx = pipeline.report(eng)
    prs, titles = _slide_titles(pptx)
    heard = prs.slides[titles.index("What we heard")]
    assert any("Capture in the discovery workshop" in sh.text_frame.text for sh in heard.shapes if sh.has_text_frame)


def test_qualification_scorecard_and_internal_brief(tmp_path):
    from eoin import qualification
    empty = qualification.evaluate({}, {}, [])
    assert empty.score() == 0 and all(c.ask for c in empty.checks)
    eng = Engagement.create("Q Co", root=tmp_path)
    eng.write_json("m365.json", build_snapshot())
    eng.write_json("azure.json", build_azure_snapshot())
    eng.write_json("discovery.json", build_discovery())
    pipeline.analyze(eng)
    _, _, pptx = pipeline.report(eng)
    sc = qualification.Scorecard(**{"checks": [qualification.Check(**c) for k in "EOIN"
                                               for c in eng.read_json("qualification.json")["letters"][k]["checks"]]})
    assert sc.score("E") == 100 and 50 <= sc.score("N") < 100
    asks = [c.ask for c in sc.checks if not c.met]
    assert any("measure success" in a for a in asks) and any("bought" in a for a in asks)
    brief = (eng.reports_dir / "INTERNAL-q-co-qualification.md").read_text()
    assert "INTERNAL" in brief and "EUR 120-150k" in brief and "Still to ask" in brief
    # budget / competition must never leak into the client deck
    prs = Presentation(str(pptx))
    text = " ".join(sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame)
    text += " ".join(c.text for sl in prs.slides for sh in sl.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
    notes = " ".join(sl.notes_slide.notes_text_frame.text for sl in prs.slides if sl.has_notes_slide)
    for secret in ("120-150k", "other local partner", "Champion", "Sceptical"):
        assert secret not in text and secret not in notes
