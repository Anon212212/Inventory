"""Glue: snapshot -> findings -> reports, for one engagement."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .engagement import Engagement
from .findings import Finding
from .reports.excel import build_workbook
from .reports.markdown import build_markdown
from .rules import Context, run_rules
from .rules.util import parse_dt


def analyze(eng: Engagement, inactive_days: int = 90) -> list[Finding]:
    snapshot = eng.read_json("m365.json")
    now = parse_dt(snapshot.get("collected_at")) or datetime.now(timezone.utc)
    ctx = Context(snapshot=snapshot, prices=eng.prices(), currency=eng.currency, now=now, inactive_days=inactive_days)
    findings = run_rules(ctx)
    eng.write_json("findings.json", [f.to_dict() for f in findings])
    return findings


def report(eng: Engagement) -> tuple[Path, Path]:
    snapshot = eng.read_json("m365.json")
    findings = [Finding.from_dict(d) for d in eng.read_json("findings.json")]
    stamp = (snapshot.get("collected_at") or "")[:10] or datetime.now().strftime("%Y-%m-%d")
    base = f"{eng.path.name}-estate-discovery-{stamp}"
    xlsx = build_workbook(eng.reports_dir / f"{base}.xlsx", eng.customer, eng.currency, snapshot, findings)
    md = eng.reports_dir / f"{base}.md"
    md.write_text(build_markdown(eng.customer, eng.currency, snapshot, findings), encoding="utf-8")
    return xlsx, md
