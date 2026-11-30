"""Reference data: Microsoft licence SKUs, indicative prices, overlaps and AI app signatures.

Prices are indicative monthly list prices (USD, annual commitment) used only to size
savings conversations. Override them per customer with `prices.json` in the
engagement folder (see engagement.py) - customers rarely pay list.
"""

from __future__ import annotations

import re

SKU_NAMES: dict[str, str] = {
    "STANDARDPACK": "Office 365 E1",
    "ENTERPRISEPACK": "Office 365 E3",
    "ENTERPRISEPREMIUM": "Office 365 E5",
    "SPE_E3": "Microsoft 365 E3",
    "SPE_E5": "Microsoft 365 E5",
    "SPE_F1": "Microsoft 365 F3",
    "M365_F1": "Microsoft 365 F1",
    "SPB": "Microsoft 365 Business Premium",
    "O365_BUSINESS_ESSENTIALS": "Microsoft 365 Business Basic",
    "O365_BUSINESS_PREMIUM": "Microsoft 365 Business Standard",
    "O365_BUSINESS": "Microsoft 365 Apps for Business",
    "OFFICESUBSCRIPTION": "Microsoft 365 Apps for Enterprise",
    "EMS": "Enterprise Mobility + Security E3",
    "EMSPREMIUM": "Enterprise Mobility + Security E5",
    "AAD_PREMIUM": "Microsoft Entra ID P1",
    "AAD_PREMIUM_P2": "Microsoft Entra ID P2",
    "INTUNE_A": "Microsoft Intune Plan 1",
    "EXCHANGESTANDARD": "Exchange Online (Plan 1)",
    "EXCHANGEENTERPRISE": "Exchange Online (Plan 2)",
    "ATP_ENTERPRISE": "Defender for Office 365 (Plan 1)",
    "THREAT_INTELLIGENCE": "Defender for Office 365 (Plan 2)",
    "MCOEV": "Teams Phone Standard",
    "VISIOCLIENT": "Visio Plan 2",
    "PROJECTPROFESSIONAL": "Project Plan 3",
    "POWER_BI_PRO": "Power BI Pro",
    "POWER_BI_STANDARD": "Power BI (free)",
    "FLOW_FREE": "Power Automate Free",
    "POWERAPPS_VIRAL": "Power Apps Plan 2 Trial",
    "Microsoft_365_Copilot": "Microsoft 365 Copilot",
    "Microsoft_Teams_Exploratory_Dept": "Teams Exploratory",
    "TEAMS_EXPLORATORY": "Teams Exploratory",
    "WINDOWS_STORE": "Windows Store for Business",
    "STREAM": "Microsoft Stream",
}

LIST_PRICES_USD: dict[str, float] = {
    "STANDARDPACK": 10.0,
    "ENTERPRISEPACK": 23.0,
    "ENTERPRISEPREMIUM": 38.0,
    "SPE_E3": 36.0,
    "SPE_E5": 57.0,
    "SPE_F1": 8.0,
    "M365_F1": 2.25,
    "SPB": 22.0,
    "O365_BUSINESS_ESSENTIALS": 6.0,
    "O365_BUSINESS_PREMIUM": 12.5,
    "O365_BUSINESS": 8.25,
    "OFFICESUBSCRIPTION": 12.0,
    "EMS": 10.6,
    "EMSPREMIUM": 16.4,
    "AAD_PREMIUM": 6.0,
    "AAD_PREMIUM_P2": 9.0,
    "INTUNE_A": 8.0,
    "EXCHANGESTANDARD": 4.0,
    "EXCHANGEENTERPRISE": 8.0,
    "ATP_ENTERPRISE": 2.0,
    "THREAT_INTELLIGENCE": 5.0,
    "MCOEV": 10.0,
    "VISIOCLIENT": 15.0,
    "PROJECTPROFESSIONAL": 30.0,
    "POWER_BI_PRO": 14.0,
    "Microsoft_365_Copilot": 30.0,
}

_FREE_MARKERS = ("FREE", "VIRAL", "TRIAL", "EXPLORATORY", "_DEV", "DEVELOPER", "WINDOWS_STORE", "STREAM", "POWER_BI_STANDARD")

# Core productivity suites - a user should normally hold exactly one.
BASE_SUITES: frozenset[str] = frozenset({
    "STANDARDPACK", "ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5",
    "SPE_F1", "M365_F1", "SPB", "O365_BUSINESS_ESSENTIALS", "O365_BUSINESS_PREMIUM",
})

_MAILBOX_SUITES = frozenset({
    "STANDARDPACK", "ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5",
    "SPB", "O365_BUSINESS_ESSENTIALS", "O365_BUSINESS_PREMIUM",
})

# Add-on SKU -> SKUs that already include it. Holding both = paying twice.
ADDON_COVERED_BY: dict[str, frozenset[str]] = {
    "EMS": frozenset({"SPE_E3", "SPE_E5", "SPB", "EMSPREMIUM"}),
    "EMSPREMIUM": frozenset({"SPE_E5"}),
    "AAD_PREMIUM": frozenset({"SPE_E3", "SPE_E5", "SPB", "EMS", "EMSPREMIUM", "AAD_PREMIUM_P2"}),
    "AAD_PREMIUM_P2": frozenset({"SPE_E5", "EMSPREMIUM"}),
    "INTUNE_A": frozenset({"SPE_E3", "SPE_E5", "SPB", "SPE_F1", "EMS", "EMSPREMIUM"}),
    "EXCHANGESTANDARD": _MAILBOX_SUITES,
    "EXCHANGEENTERPRISE": frozenset({"ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5"}),
    "OFFICESUBSCRIPTION": frozenset({"ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5"}),
    "O365_BUSINESS": frozenset({"O365_BUSINESS_PREMIUM", "SPB", "ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5"}),
    "ATP_ENTERPRISE": frozenset({"SPB", "ENTERPRISEPREMIUM", "SPE_E5", "THREAT_INTELLIGENCE"}),
    "THREAT_INTELLIGENCE": frozenset({"ENTERPRISEPREMIUM", "SPE_E5"}),
    "POWER_BI_PRO": frozenset({"ENTERPRISEPREMIUM", "SPE_E5"}),
    "MCOEV": frozenset({"ENTERPRISEPREMIUM", "SPE_E5"}),
}

# Suites that make a user eligible to add Microsoft 365 Copilot.
COPILOT_ELIGIBLE: frozenset[str] = frozenset({
    "STANDARDPACK", "ENTERPRISEPACK", "ENTERPRISEPREMIUM", "SPE_E3", "SPE_E5",
    "SPE_F1", "M365_F1", "SPB", "O365_BUSINESS_ESSENTIALS", "O365_BUSINESS_PREMIUM",
    "O365_BUSINESS", "OFFICESUBSCRIPTION",
})

GLOBAL_ADMIN_ROLE_TEMPLATE = "62e90394-69f5-4237-9190-012177145e10"

# Tenants that own Microsoft first-party apps - excluded from shadow-AI matching.
MICROSOFT_OWNER_TENANTS = frozenset({
    "f8cdef31-a31e-4b4a-93e4-5f571e91255a",
    "72f988bf-86f1-41af-91ab-2d7cd011db47",
})

# Third-party AI services commonly connected to Entra ID via user consent.
AI_APP_KEYWORDS: tuple[str, ...] = (
    "openai", "chatgpt", "anthropic", "claude", "perplexity", "gemini", "deepseek",
    "mistral", "cohere", "hugging face", "otter", "otter.ai", "fireflies", "read ai",
    "read.ai", "tldv", "fathom", "krisp", "grammarly", "jasper", "copy.ai", "glean",
    "synthesia", "descript", "midjourney", "character.ai", "poe", "gamma", "beautiful.ai",
    "notta", "airgram", "supernormal", "meetgeek", "avoma", "gong", "chorus",
)
_AI_RE = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(k) for k in AI_APP_KEYWORDS) + r")(?![a-z0-9])", re.I)


def sku_name(part_number: str) -> str:
    return SKU_NAMES.get(part_number, part_number)


def is_free_sku(part_number: str) -> bool:
    upper = part_number.upper()
    return any(m in upper for m in _FREE_MARKERS)


def is_copilot_sku(part_number: str) -> bool:
    p = part_number.upper()
    return "365_COPILOT" in p or p == "M365_COPILOT"


def match_ai_app(display_name: str) -> str | None:
    """Return the matched AI keyword if this app name looks like a third-party AI service."""
    m = _AI_RE.search(display_name or "")
    return m.group(1).lower() if m else None
