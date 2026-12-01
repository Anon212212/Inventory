"""Group findings into a Now / Next / Later roadmap with headline numbers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .findings import HORIZONS, SEVERITIES, Finding, sort_key

HORIZON_LABELS = {"Now": "Now (0-30 days)", "Next": "Next (30-90 days)", "Later": "Later (90+ days)"}


@dataclass
class Roadmap:
    findings: list[Finding]
    phases: dict[str, list[Finding]] = field(init=False)

    def __post_init__(self) -> None:
        actionable = [f for f in self.findings if f.area != "Data gaps"]
        self.phases = {h: sorted([f for f in actionable if f.horizon == h], key=sort_key) for h in HORIZONS}

    @property
    def monthly_saving(self) -> float:
        return round(sum(f.monthly_saving or 0 for f in self.findings), 2)

    @property
    def annual_saving(self) -> float:
        return round(self.monthly_saving * 12, 2)

    def by_severity(self, area: str | None = None) -> dict[str, int]:
        counts = {s: 0 for s in SEVERITIES}
        for f in self.findings:
            if area is None or f.area == area:
                counts[f.severity] += 1
        return counts

    def opportunities(self) -> list[dict[str, Any]]:
        """Distinct services the findings point to - the 'what we can sell' view."""
        ops: dict[str, dict[str, Any]] = {}
        for f in sorted(self.findings, key=sort_key):
            if not f.opportunity:
                continue
            o = ops.setdefault(f.opportunity, {"opportunity": f.opportunity, "findings": [], "monthly_saving": 0.0,
                                                "top_severity": f.severity, "horizon": f.horizon})
            o["findings"].append(f.id)
            o["monthly_saving"] += f.monthly_saving or 0
            if SEVERITIES.index(f.severity) < SEVERITIES.index(o["top_severity"]):
                o["top_severity"] = f.severity
        return sorted(ops.values(), key=lambda o: (HORIZONS.index(o["horizon"]), SEVERITIES.index(o["top_severity"])))
