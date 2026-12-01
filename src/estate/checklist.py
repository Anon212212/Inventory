"""First-pass tenant hardening scorecard.

Twenty checks covering identity, privileged access, applications, collaboration, data protection and
incident readiness - structured after ThatLazyAdmin's "Microsoft 365 Tenant Hardening: My First 20 checks
on a New Tenant" (Sept 2026), with the CIS Microsoft 365 Foundations Benchmark v7.0.0 as the baseline.
Each check maps to automated findings and the data sections it relies on; checks that need Exchange,
Teams or Purview PowerShell carry manual guidance instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .findings import SEVERITIES, Finding

SOURCE = ("Structure: ThatLazyAdmin, 'Microsoft 365 Tenant Hardening: My First 20 checks on a New Tenant' "
          "(Sept 2026). Baseline: CIS Microsoft 365 Foundations Benchmark v7.0.0.")


@dataclass(frozen=True)
class Check:
    number: int
    title: str
    domain: str
    findings: tuple[str, ...] = ()
    sections: tuple[str, ...] = ()
    manual: str | None = None


CHECKS: tuple[Check, ...] = (
    Check(1, "Tenant baseline, identity architecture and security licensing", "Identity & privilege",
          ("CAP-001",), ("tenant", "licences", "users")),
    Check(2, "Every privileged role holder identified and justified", "Identity & privilege",
          ("PRIV-001", "PRIV-003", "PRIV-004", "SEC-006"), ("privileged_roles",)),
    Check(3, "No unnecessary standing privilege (PIM)", "Identity & privilege", ("PRIV-002",), ("privileged_roles", "pim")),
    Check(4, "Emergency access accounts in place and tested", "Identity & privilege", ("PRIV-005",),
          ("privileged_roles", "conditional_access")),
    Check(5, "Authentication methods match the risk (SMS/voice, phishing-resistant admins)", "Identity & privilege",
          ("AUTH-001", "AUTH-002", "SEC-004", "SEC-005"), ("mfa_registration", "auth_methods_policy")),
    Check(6, "Conditional Access architecture is coherent", "Access & applications",
          ("SEC-002", "SEC-007", "CA-001"), ("conditional_access",)),
    Check(7, "Legacy authentication blocked and not in use", "Access & applications",
          ("SEC-003", "AUTH-003"), ("conditional_access", "legacy_signins")),
    Check(8, "Security Defaults or an equivalent baseline in force", "Access & applications",
          ("SEC-002",), ("security_defaults", "conditional_access")),
    Check(9, "OAuth applications governed like identities", "Access & applications",
          ("APP-001", "APP-002", "APP-003", "AI-003", "AI-004"), ("app_permissions", "app_credentials", "consent_policy")),
    Check(10, "Guest accounts governed", "Access & applications", ("GST-001", "GST-002"), ("users", "consent_policy")),
    Check(11, "External email forwarding blocked", "Email & collaboration", manual=(
        "Exchange Online PowerShell: Get-HostedOutboundSpamFilterPolicy (AutoForwardingMode = Off), "
        "Get-Mailbox -ResultSize Unlimited | ? {$_.ForwardingSmtpAddress}, Get-TransportRule, Get-InboxRule "
        "for rules forwarding/redirecting externally.")),
    Check(12, "SPF, DKIM and DMARC aligned and enforced", "Email & collaboration", ("MAIL-001",), ("email_dns",)),
    Check(13, "Defender for Office 365 actually configured", "Email & collaboration", (), ("secure_score",), manual=(
        "Exchange Online PowerShell: Get-EOPProtectionPolicyRule / Get-ATPProtectionPolicyRule (Standard/Strict preset "
        "assignment), Get-AntiPhishPolicy (impersonation, priority accounts), Get-SafeLinksPolicy, "
        "Get-SafeAttachmentPolicy. Secure Score improvement actions give partial evidence.")),
    Check(14, "SharePoint and OneDrive sharing set by context", "Email & collaboration", ("SPO-001",), ("sharepoint",)),
    Check(15, "Teams external and guest access deliberate", "Email & collaboration", manual=(
        "Teams PowerShell: Get-CsTenantFederationConfiguration (external access), Get-CsTeamsClientConfiguration "
        "(AllowGuestUser), Get-CsTeamsMeetingPolicy (AllowAnonymousUsersToJoinMeeting, lobby), app permission policies.")),
    Check(16, "Device trust used in access decisions", "Devices, data & response",
          ("DEV-001", "DEV-002", "CA-001"), ("intune_devices", "entra_devices")),
    Check(17, "Audit logging supports an investigation", "Devices, data & response", ("AUD-001",), ("licences",), manual=(
        "Exchange Online PowerShell: Get-AdminAuditLogConfig (UnifiedAuditLogIngestionEnabled = True); review Purview "
        "audit retention policies and who can search the audit log.")),
    Check(18, "Sensitive information protected after access", "Devices, data & response", manual=(
        "Security & Compliance PowerShell: Get-Label / Get-LabelPolicy (published sensitivity labels), "
        "Get-DlpCompliancePolicy (locations, mode = Enable vs TestWithNotifications), Get-RetentionCompliancePolicy.")),
    Check(19, "Detections owned and acted on", "Devices, data & response", ("DET-001", "DET-002"),
          ("risky_users", "incidents")),
    Check(20, "Findings turned into a staged roadmap", "Devices, data & response"),
)


def evaluate(findings: list[Finding], sections: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[str, Finding] = {f.id: f for f in findings}
    rows = []
    for c in CHECKS:
        hits = [by_id[i] for i in c.findings if i in by_id]
        ok = [s for s in c.sections if sections.get(s, {}).get("status") == "ok"]
        if c.number == 20:
            status, worst = "Delivered (this report)", None
        elif hits:
            worst = min((f.severity for f in hits), key=SEVERITIES.index)
            status = "Issues found"
        elif c.manual and not c.findings:
            status, worst = "Manual review", None
        elif c.sections and len(ok) == len(c.sections):
            status, worst = ("No issues found" if not c.manual else "Partially automated - manual review"), None
        elif ok:
            status, worst = "Partially assessed", None
        else:
            status, worst = ("Manual review" if c.manual else "Not assessed (data gap)"), None
        rows.append({
            "number": c.number, "check": c.title, "domain": c.domain, "status": status, "worst_severity": worst,
            "findings": ", ".join(f.id for f in hits), "how_to_check": c.manual or "",
        })
    return rows
