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


# --- Hardening reference data -------------------------------------------------

# Built-in Entra roles that give substantial control of the tenant (template IDs).
PRIVILEGED_ROLES: dict[str, str] = {
    "62e90394-69f5-4237-9190-012177145e10": "Global Administrator",
    "e8611ab8-c189-46e8-94e1-60213ab1f814": "Privileged Role Administrator",
    "7be44c8a-adaf-4e2a-84d6-ab2649e08a13": "Privileged Authentication Administrator",
    "b1be1c3e-b65d-4f19-8427-f6fa0d97feb9": "Conditional Access Administrator",
    "9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3": "Application Administrator",
    "158c047a-c907-4556-b7ef-446551a6b5f7": "Cloud Application Administrator",
    "29232cdf-9323-42fd-ade2-1d097af3e4de": "Exchange Administrator",
    "f28a1f50-f6e7-4571-818b-6a12f2af6b6c": "SharePoint Administrator",
    "3a2c62db-5318-420d-8d74-23affee5d9d5": "Intune Administrator",
    "194ae4cb-b126-40b2-bd5b-6091b380977d": "Security Administrator",
    "fe930be7-5e62-47db-91af-98c3a49a38b1": "User Administrator",
    "c4e39bd9-1100-46d3-8c65-fb160da0071f": "Authentication Administrator",
    "729827e3-9c14-49f7-bb1b-9608f156bbb8": "Helpdesk Administrator",
    "8ac3fc64-6eca-42ea-9e69-59f4c7b60eb2": "Hybrid Identity Administrator",
}

# methodsRegistered values (userRegistrationDetails) that are phishing-resistant.
PHISHING_RESISTANT_METHODS = frozenset({
    "fido2SecurityKey", "windowsHelloForBusiness", "passKeyDeviceBound", "passKeyDeviceBoundAuthenticator",
    "passKeyDeviceBoundWindowsHello", "passKeySynced", "macOsSecureEnclaveKey", "x509Certificate",
    "x509CertificateMultiFactor", "x509CertificateSingleFactor", "platformCredential",
})
TELEPHONY_METHODS = frozenset({"mobilePhone", "alternateMobilePhone", "officePhone"})
WEAK_ONLY_METHODS = TELEPHONY_METHODS | {"email"}

SMS_VOICE_RETIREMENT_USERS = "2027-02-01"
SMS_VOICE_RETIREMENT_ADMINS = "2027-07-01"

LEGACY_CLIENT_APPS = (
    "Authenticated SMTP", "AutoDiscover", "Exchange ActiveSync", "Exchange Online PowerShell",
    "Exchange Web Services", "IMAP4", "MAPI Over HTTP", "Offline Address Book", "Other clients",
    "Outlook Anywhere (RPC over HTTP)", "POP3", "Reporting Web Services", "Universal Outlook",
)

GRAPH_APP_ID = "00000003-0000-0000-c000-000000000000"
EXCHANGE_APP_ID = "00000002-0000-0ff1-ce00-000000000000"

# Application (unattended) permissions that amount to tenant-wide data or control access.
HIGH_RISK_APP_PERMISSIONS = frozenset({
    "Mail.Read", "Mail.ReadWrite", "Mail.Send", "MailboxSettings.ReadWrite", "full_access_as_app",
    "Files.Read.All", "Files.ReadWrite.All", "Sites.Read.All", "Sites.ReadWrite.All", "Sites.FullControl.All",
    "Sites.Manage.All", "Directory.ReadWrite.All", "User.ReadWrite.All", "Group.ReadWrite.All",
    "GroupMember.ReadWrite.All", "RoleManagement.ReadWrite.Directory", "AppRoleAssignment.ReadWrite.All",
    "Application.ReadWrite.All", "Application.ReadWrite.OwnedBy", "Policy.ReadWrite.ConditionalAccess",
    "UserAuthenticationMethod.ReadWrite.All", "Chat.Read.All", "Chat.ReadWrite.All", "ChannelMessage.Read.All",
    "Calendars.ReadWrite", "Contacts.ReadWrite", "Notes.ReadWrite.All", "DeviceManagementConfiguration.ReadWrite.All",
    "DeviceManagementManagedDevices.PrivilegedOperations.All", "Domain.ReadWrite.All", "Organization.ReadWrite.All",
})

GUEST_ROLE = {
    "a0b1b346-4d3e-4e8b-98f8-753987be4970": "Same access as members",
    "10dae51f-b6af-4016-8d66-8c2a99b929b3": "Limited access (default)",
    "2af84b1e-32c8-42b7-82bc-daa82404023b": "Restricted access",
}

# Capability -> (display name, service plans that grant it).
CAPABILITY_PLANS: dict[str, tuple[str, tuple[str, ...]]] = {
    "entra_p1": ("Microsoft Entra ID P1", ("AAD_PREMIUM", "AAD_PREMIUM_P2")),
    "entra_p2": ("Microsoft Entra ID P2", ("AAD_PREMIUM_P2",)),
    "intune": ("Microsoft Intune", ("INTUNE_A", "INTUNE_EDU")),
    "mdo_p1": ("Defender for Office 365 P1", ("ATP_ENTERPRISE", "THREAT_INTELLIGENCE")),
    "mdo_p2": ("Defender for Office 365 P2", ("THREAT_INTELLIGENCE",)),
    "mde": ("Defender for Endpoint", ("WINDEFATP", "MDE_LITE", "DEFENDER_ENDPOINT_P1")),
    "mdca": ("Defender for Cloud Apps", ("ADALLOM_S_STANDALONE", "ADALLOM_S_O365")),
    "mdi": ("Defender for Identity", ("ATA",)),
    "audit_premium": ("Purview Audit (Premium)", ("M365_ADVANCED_AUDITING",)),
    "purview_ip": ("Purview Information Protection", ("MIP_S_CLP1", "MIP_S_CLP2")),
    "id_governance": ("Entra ID Governance", ("ENTRA_IDENTITY_GOVERNANCE", "Entra_Identity_Governance")),
}

# Fallback when a snapshot has no service-plan detail: SKU -> capabilities it includes.
SKU_CAPABILITIES: dict[str, frozenset[str]] = {
    "SPE_E5": frozenset({"entra_p1", "entra_p2", "intune", "mdo_p1", "mdo_p2", "mde", "mdca", "mdi", "audit_premium", "purview_ip"}),
    "SPE_E3": frozenset({"entra_p1", "intune", "mde", "purview_ip"}),
    "SPB": frozenset({"entra_p1", "intune", "mdo_p1", "mde", "purview_ip"}),
    "ENTERPRISEPREMIUM": frozenset({"mdo_p1", "mdo_p2", "mdca", "audit_premium", "purview_ip"}),
    "ENTERPRISEPACK": frozenset({"purview_ip"}),
    "EMS": frozenset({"entra_p1", "intune", "purview_ip"}),
    "EMSPREMIUM": frozenset({"entra_p1", "entra_p2", "intune", "mdca", "mdi", "purview_ip"}),
    "AAD_PREMIUM": frozenset({"entra_p1"}),
    "AAD_PREMIUM_P2": frozenset({"entra_p1", "entra_p2"}),
    "INTUNE_A": frozenset({"intune"}),
    "ATP_ENTERPRISE": frozenset({"mdo_p1"}),
    "THREAT_INTELLIGENCE": frozenset({"mdo_p1", "mdo_p2"}),
    "SPE_F1": frozenset({"entra_p1", "intune"}),
}


def capabilities(snapshot: dict) -> dict[str, int]:
    """Security capabilities the tenant is licensed for -> number of seats (largest SKU granting it)."""
    caps: dict[str, int] = {}
    for s in snapshot.get("skus", []):
        if s.get("capability_status") not in (None, "Enabled", "Warning") or not s.get("enabled"):
            continue
        plans = s.get("service_plans")
        granted = ({k for k, (_, names) in CAPABILITY_PLANS.items() if set(names) & set(plans)}
                   if plans is not None else SKU_CAPABILITIES.get(s["part_number"], frozenset()))
        for k in granted:
            caps[k] = max(caps.get(k, 0), int(s["enabled"]))
    return caps


def capability_name(key: str) -> str:
    return CAPABILITY_PLANS.get(key, (key,))[0]
