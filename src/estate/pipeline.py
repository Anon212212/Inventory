"""Glue: snapshots -> findings -> reports, for one engagement."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engagement import Engagement
from .findings import Finding
from .reports.excel import build_workbook
from .reports.markdown import build_markdown
from .rules import Context, run_rules
from .rules.util import parse_dt

SOURCES = ("m365", "azure")


def load_snapshots(eng: Engagement) -> dict[str, dict[str, Any]]:
    snaps = {src: eng.read_json(f"{src}.json") for src in SOURCES if eng.has(f"{src}.json")}
    if not snaps:
        raise FileNotFoundError(f"No collected data in {eng.path}. Run `estate m365 collect` or `estate azure collect`.")
    return snaps


def _collected_at(snaps: dict[str, dict[str, Any]]) -> datetime:
    times = [t for t in (parse_dt(s.get("collected_at")) for s in snaps.values()) if t]
    return max(times) if times else datetime.now(timezone.utc)


def analyze(eng: Engagement, inactive_days: int = 90) -> list[Finding]:
    snaps = load_snapshots(eng)
    ctx = Context(snapshot=snaps.get("m365", {}), azure=snaps.get("azure", {}), prices=eng.prices(),
                  currency=eng.currency, now=_collected_at(snaps), inactive_days=inactive_days)
    findings = run_rules(ctx)
    eng.write_json("findings.json", [f.to_dict() for f in findings])
    return findings


def report(eng: Engagement) -> tuple[Path, Path]:
    snaps = load_snapshots(eng)
    findings = [Finding.from_dict(d) for d in eng.read_json("findings.json")]
    stamp = _collected_at(snaps).strftime("%Y-%m-%d")
    base = f"{eng.path.name}-estate-discovery-{stamp}"
    xlsx = build_workbook(eng.reports_dir / f"{base}.xlsx", eng.customer, eng.currency, snaps, findings)
    md = eng.reports_dir / f"{base}.md"
    md.write_text(build_markdown(eng.customer, eng.currency, snaps, findings), encoding="utf-8")
    return xlsx, md
