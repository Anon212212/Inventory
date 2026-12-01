"""Engagement folders: one per customer, holding raw data, snapshots, findings and reports.

Layout:
    engagements/<slug>/
        engagement.json     customer name, currency, created date
        prices.json         optional per-customer price overrides {part_number: monthly}
        raw/m365/*.json     raw Graph responses (for audit / re-analysis)
        m365.json           normalised snapshot used by the rules
        findings.json       output of `eoin analyze`
        reports/            Excel workbook + Markdown summary
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import catalog


def engagements_root() -> Path:
    return Path(os.environ.get("EOIN_HOME") or os.environ.get("ESTATE_HOME") or "engagements").resolve()


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError(f"Cannot make a folder name from {name!r}")
    return slug


@dataclass
class Engagement:
    path: Path

    @classmethod
    def create(cls, customer: str, currency: str = "USD", root: Path | None = None,
               industry: str | None = None) -> "Engagement":
        root = root or engagements_root()
        path = root / slugify(customer)
        if (path / "engagement.json").exists():
            raise FileExistsError(f"Engagement already exists: {path}")
        path.mkdir(parents=True, exist_ok=True)
        eng = cls(path)
        eng.write_json("engagement.json", {
            "customer": customer,
            "currency": currency,
            "industry": industry,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })
        return eng

    @classmethod
    def open(cls, name: str, root: Path | None = None) -> "Engagement":
        candidate = Path(name)
        if (candidate / "engagement.json").exists():
            return cls(candidate.resolve())
        path = (root or engagements_root()) / slugify(name)
        if not (path / "engagement.json").exists():
            raise FileNotFoundError(f"No engagement at {path}. Create it with: eoin new \"{name}\"")
        return cls(path)

    # -- metadata -------------------------------------------------------------
    @property
    def meta(self) -> dict[str, Any]:
        return self.read_json("engagement.json")

    @property
    def customer(self) -> str:
        return self.meta["customer"]

    @property
    def currency(self) -> str:
        return self.meta.get("currency", "USD")

    def update_meta(self, **values: Any) -> dict[str, Any]:
        meta = self.meta
        meta.update({k: v for k, v in values.items() if v is not None})
        self.write_json("engagement.json", meta)
        return meta

    def prices(self) -> dict[str, float]:
        prices = dict(catalog.LIST_PRICES_USD)
        override = self.path / "prices.json"
        if override.exists():
            prices.update({k: float(v) for k, v in json.loads(override.read_text()).items()})
        return prices

    # -- files ------------------------------------------------------------------
    def read_json(self, rel: str) -> Any:
        return json.loads((self.path / rel).read_text(encoding="utf-8"))

    def write_json(self, rel: str, data: Any) -> Path:
        target = self.path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        return target

    def has(self, rel: str) -> bool:
        return (self.path / rel).exists()

    @property
    def reports_dir(self) -> Path:
        d = self.path / "reports"
        d.mkdir(exist_ok=True)
        return d
