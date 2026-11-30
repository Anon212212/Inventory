"""Rule packs turn a snapshot into findings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from ..findings import Finding, sort_key


@dataclass
class Context:
    snapshot: dict[str, Any]
    prices: dict[str, float]
    currency: str
    now: datetime
    inactive_days: int = 90

    @property
    def sku_by_id(self) -> dict[str, dict[str, Any]]:
        return {s["sku_id"]: s for s in self.snapshot.get("skus", [])}

    def section_ok(self, name: str) -> bool:
        return self.snapshot.get("sections", {}).get(name, {}).get("status") == "ok"


Rule = Callable[[Context], list[Finding]]


def all_rules() -> list[Rule]:
    from . import ai, gaps, licensing, security
    return [*licensing.RULES, *security.RULES, *ai.RULES, *gaps.RULES]


def run_rules(ctx: Context, rules: list[Rule] | None = None) -> list[Finding]:
    findings: list[Finding] = []
    for rule in rules or all_rules():
        findings.extend(rule(ctx))
    return sorted(findings, key=sort_key)
