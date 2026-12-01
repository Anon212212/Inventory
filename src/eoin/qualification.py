"""EOIN client qualification scorecard - INTERNAL.

Scores how well each letter is understood, from automated discovery plus the workshop questionnaire:
  E - Environment: what infrastructure / cloud setup do they have?
  O - Objectives:  what business outcome are they trying to achieve?
  I - Issues:      what technical bottlenecks or compliance risks exist?
  N - Next steps:  who are the decision makers and what is the timeline?
Each unmet check comes with the question to ask next. Budget, competition and stakeholder stance live here
and never in the client presentation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import providers
from .findings import Finding

LETTERS = {
    "E": ("Environment", "What infrastructure / cloud setup do they currently have?"),
    "O": ("Objectives", "What business outcome are they trying to achieve?"),
    "I": ("Issues", "What technical bottlenecks or compliance risks exist?"),
    "N": ("Next steps", "Who are the decision makers and what is the timeline?"),
}


@dataclass
class Check:
    letter: str
    label: str
    met: bool
    evidence: str = ""
    ask: str = ""


@dataclass
class Scorecard:
    checks: list[Check] = field(default_factory=list)

    def letter(self, key: str) -> list[Check]:
        return [c for c in self.checks if c.letter == key]

    def score(self, key: str | None = None) -> int:
        cs = self.letter(key) if key else self.checks
        return round(100 * sum(c.met for c in cs) / len(cs)) if cs else 0

    @staticmethod
    def status(score: int) -> str:
        return "Qualified" if score >= 80 else "Partially qualified" if score >= 50 else "Gaps to close"

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall": {"score": self.score(), "status": self.status(self.score())},
            "letters": {k: {"name": LETTERS[k][0], "question": LETTERS[k][1], "score": self.score(k),
                            "status": self.status(self.score(k)),
                            "checks": [c.__dict__ for c in self.letter(k)]} for k in LETTERS},
        }


def _a(disc: dict, qid: str) -> str | None:
    return (disc.get("answers") or {}).get(qid) or (disc.get("industry", {}).get("answers") or {}).get(qid)


def evaluate(snaps: dict[str, dict], disc: dict, findings: list[Finding]) -> Scorecard:
    m365, azure = snaps.get("m365"), snaps.get("azure")
    sc = Scorecard()
    add = sc.checks.append

    def qa(letter: str, label: str, qid: str, ask: str) -> None:
        v = _a(disc, qid)
        add(Check(letter, label, bool(v), (v or "")[:160], "" if v else ask))

    # E - Environment
    add(Check("E", "Microsoft 365 assessed automatically", bool(m365),
              f"{len(m365.get('users', []))} accounts collected" if m365 else "",
              "" if m365 else "Run `eoin m365 collect` with a Global Reader account"))
    cloud = _a(disc, "E-07") or ""
    no_azure = "no azure" in cloud.lower() or "none" == cloud.strip().lower()
    add(Check("E", "Cloud platforms understood (Azure assessed or confirmed not used)", bool(azure) or bool(cloud),
              f"{len(azure.get('subscriptions', []))} Azure subscriptions" if azure else cloud[:160],
              "" if azure or cloud else "Which cloud platforms do you use? If Azure, run `eoin azure collect`"))
    qa("E", "On-prem servers and hosting known", "E-06", "How many on-prem servers, what hypervisor, how old, where hosted?")
    qa("E", "Key business systems known", "E-04", "What are the key business systems and where do they run?")
    qa("E", "End-user devices understood", "E-08", "What devices do staff use, are they managed, how old are they?")
    provs = [p for p in disc.get("providers", []) if p.get("provider")]
    add(Check("E", "Providers and contracts captured (3+)", len(provs) >= 3, f"{len(provs)} providers",
              "" if len(provs) >= 3 else "Who provides IT support, licensing, internet, telephony, backup and security?"))
    sites = [s for s in disc.get("sites", []) if s.get("isp") and (s.get("firewall_vendor") or s.get("firewall_model"))]
    add(Check("E", "Sites, ISP and firewalls captured", bool(sites), f"{len(sites)} sites with ISP and firewall",
              "" if sites else "For each site: who is the ISP, is there a backup link, what firewall and who manages it?"))
    det = providers.detected_from_snapshot(m365)["domains"]
    dns = _a(disc, "DNS-01") or ", ".join(sorted({d["dns_host"] for d in det if d["dns_host"]}))
    add(Check("E", "DNS hosting and control known", bool(_a(disc, "DNS-01") and _a(disc, "DNS-03")), dns[:160],
              "" if _a(disc, "DNS-01") and _a(disc, "DNS-03") else
              "Confirm where DNS is hosted and who can change records (is that login protected with MFA?)"))

    # O - Objectives
    qa("O", "Business outcome stated", "O-01", "What business outcome are you trying to achieve?")
    qa("O", "Priorities for the next 12-24 months", "O-02", "What are the business priorities for the next 12-24 months?")
    qa("O", "Compelling event - why now", "O-03", "Why now? What is driving this (renewal, incident, audit, growth)?")
    qa("O", "Success measures agreed", "O-04", "How will you measure success?")
    qa("O", "Cost of doing nothing understood", "O-05", "What happens if nothing changes?")

    # I - Issues
    real = [f for f in findings if f.area not in ("Data gaps", "Client priorities")]
    add(Check("I", "Technical risks assessed automatically", bool(real), f"{len(real)} findings",
              "" if real else "Run the automated discovery (M365 / Azure)"))
    add(Check("I", "Client challenges captured", bool(disc.get("challenges")),
              f"{len(disc.get('challenges', []))} challenges",
              "" if disc.get("challenges") else "What frustrates you about IT or holds the business back?"))
    add(Check("I", "Issue log started", bool(disc.get("issues")), f"{len(disc.get('issues', []))} issues",
              "" if disc.get("issues") else "Which specific issues should we fix first?"))
    qa("I", "Technical bottlenecks identified", "I-01", "What is slow, unreliable or blocking the business?")
    qa("I", "Compliance obligations known", "I-02", "Which regulations or certifications apply (GDPR, NIS2, ISO 27001...)?")
    qa("I", "Incident history known", "I-04", "Any security incidents or near misses in the last 24 months?")

    # N - Next steps
    stake = disc.get("stakeholders", [])
    dm = [s for s in stake if "decision" in (s.get("influence") or "").lower()]
    add(Check("N", "Decision maker identified", bool(dm or _a(disc, "N-01")),
              ", ".join(f"{s['name']} ({s.get('role') or '?'})" for s in dm) or (_a(disc, "N-01") or "")[:160],
              "" if dm or _a(disc, "N-01") else "Who makes the final decision, and who approves technically?"))
    add(Check("N", "Champion identified", any((s.get("stance") or "").lower() == "champion" for s in stake),
              ", ".join(s["name"] for s in stake if (s.get("stance") or "").lower() == "champion"),
              "" if any((s.get("stance") or "").lower() == "champion" for s in stake) else
              "Who inside the client wants this to happen and will sponsor it?"))
    qa("N", "Timeline and key dates", "N-03", "What is the target timeline? Any renewals, audits or board dates?")
    qa("N", "Budget understood", "N-04", "Is budget allocated? Roughly what range, capex or opex?")
    qa("N", "Procurement route known", "N-06", "How will this be bought (direct, tender, framework, security review)?")
    qa("N", "Alternatives known", "N-07", "What other options are you considering, including doing nothing?")
    acts = [a for a in disc.get("actions", []) if a.get("owner") and a.get("due_date")]
    add(Check("N", "Next action agreed with owner and date", bool(acts or _a(disc, "N-08")),
              "; ".join(f"{a['action']} - {a['owner']} by {a['due_date']}" for a in acts)[:200] or (_a(disc, "N-08") or ""),
              "" if acts or _a(disc, "N-08") else "What is the agreed next step, who owns it and by when?"))
    return sc


def to_markdown(customer: str, sc: Scorecard, disc: dict) -> str:
    d = sc.to_dict()
    out = [f"# EOIN qualification - {customer}", "",
           "> **INTERNAL - do not share with the client.** Contains budget, decision-maker and competitive information.", "",
           f"**Overall: {d['overall']['score']}% - {d['overall']['status']}**", "",
           "| | Letter | Question | Score | Status |", "|---|---|---|---|---|"]
    for k, v in d["letters"].items():
        out.append(f"| **{k}** | {v['name']} | {v['question']} | {v['score']}% | {v['status']} |")
    for k, v in d["letters"].items():
        out += ["", f"## {k} - {v['name']}", "", f"*{v['question']}*", ""]
        for c in v["checks"]:
            mark = "x" if c["met"] else " "
            line = f"- [{mark}] **{c['label']}**"
            if c["evidence"]:
                line += f" - {c['evidence']}"
            out.append(line)
        asks = [c["ask"] for c in v["checks"] if c["ask"]]
        if asks:
            out += ["", "**Still to ask:**"] + [f"1. {a}" for a in asks]
    stake = disc.get("stakeholders", [])
    if stake:
        out += ["", "## Stakeholder map", "", "| Name | Role | Influence | Stance | Cares about |", "|---|---|---|---|---|"]
        out += [f"| {s.get('name')} | {s.get('role') or ''} | {s.get('influence') or ''} | {s.get('stance') or ''} | "
                f"{s.get('what_they_care_about') or ''} |" for s in stake]
    ans = disc.get("answers") or {}
    commercial = [("Budget", "N-04"), ("Budget cycle / approval", "N-05"), ("Procurement", "N-06"),
                  ("Alternatives / competition", "N-07"), ("Timeline", "N-03")]
    if any(ans.get(q) for _, q in commercial):
        out += ["", "## Commercial notes", ""] + [f"- **{label}:** {ans[q]}" for label, q in commercial if ans.get(q)]
    acts = disc.get("actions", [])
    if acts:
        out += ["", "## Agreed actions", "", "| Action | Owner | Due | Status |", "|---|---|---|---|"]
        out += [f"| {a.get('action')} | {a.get('owner') or ''} | {a.get('due_date') or ''} | {a.get('status') or 'Open'} |"
                for a in acts]
    return "\n".join(out) + "\n"
