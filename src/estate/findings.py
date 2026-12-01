"""Finding model shared by all rule packs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SEVERITIES = ("critical", "high", "medium", "low", "info")
HORIZONS = ("Now", "Next", "Later")  # 0-30 days, 30-90 days, 90+ days


@dataclass
class Finding:
    id: str
    area: str                      # Licensing | Security | AI | Data gaps
    title: str
    severity: str
    summary: str
    recommendation: str
    horizon: str = "Now"
    effort: str = "Low"            # Low | Medium | High
    affected: int = 0
    monthly_saving: float | None = None
    opportunity: str | None = None  # service / product this leads to (for the presales roadmap)
    requires: str | None = None     # licence capability the remediation depends on (see catalog.CAPABILITY_PLANS)
    items: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        assert self.severity in SEVERITIES, self.severity
        assert self.horizon in HORIZONS, self.horizon

    @property
    def annual_saving(self) -> float | None:
        return None if self.monthly_saving is None else round(self.monthly_saving * 12, 2)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["annual_saving"] = self.annual_saving
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Finding":
        d = {k: v for k, v in d.items() if k != "annual_saving"}
        return cls(**d)


def sort_key(f: Finding) -> tuple:
    return (HORIZONS.index(f.horizon), SEVERITIES.index(f.severity), -(f.monthly_saving or 0))
