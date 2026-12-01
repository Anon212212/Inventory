"""Azure reference data: end-of-life operating systems, retired services, indicative prices.

All prices are rough USD monthly figures to size a conversation, not quotes. Advisor's
own savings figures are used wherever Advisor provides them.
"""

from __future__ import annotations

import re
from datetime import date

# (label, end-of-support date, family regex, version regex, note)
EOL_OS: list[tuple[str, date, str, str, str]] = [
    ("Windows Server 2008 / 2008 R2", date(2020, 1, 14), r"windows", r"(?<!\d)2008(?!\d)",
     "Azure ESUs ended Jan 2024"),
    ("Windows Server 2012 / 2012 R2", date(2023, 10, 10), r"windows", r"(?<!\d)2012(?!\d)",
     "Free ESUs in Azure ended 13 Oct 2026"),
    ("Windows Server 2016", date(2027, 1, 12), r"windows", r"(?<!\d)2016(?!\d)", "Extended support ends Jan 2027"),
    ("CentOS 7", date(2024, 6, 30), r"centos", r"(?<![\d.])7([._-]\d+)*(?!\d)", "No vendor patches"),
    ("CentOS 8", date(2021, 12, 31), r"centos", r"(?<![\d.])8([._-]\d+)*(?!\d)", "No vendor patches"),
    ("Ubuntu 16.04", date(2021, 4, 30), r"ubuntu", r"16[._]04|xenial", "ESM/Ubuntu Pro only"),
    ("Ubuntu 18.04", date(2023, 5, 31), r"ubuntu", r"18[._]04|bionic", "ESM/Ubuntu Pro only"),
    ("Ubuntu 20.04", date(2025, 5, 31), r"ubuntu", r"20[._]04|focal", "ESM/Ubuntu Pro only"),
    ("RHEL 7", date(2024, 6, 30), r"rhel|red ?hat", r"(?<![\d.])7([._-]\d+)*(?!\d)", "Extended Life Cycle Support only"),
    ("Debian 10", date(2024, 6, 30), r"debian", r"(?<![\d.])10(?!\d)|buster", "LTS ended"),
    ("SLES 12", date(2024, 10, 31), r"sles|suse", r"(?<![\d.])12(?!\d)", "LTSS only"),
]

APPROACHING_DAYS = 365


def match_eol(os_type: str, *parts: str | None) -> tuple[str, date, str] | None:
    text = " ".join([os_type or ""] + [p or "" for p in parts]).lower()
    for label, eol, family, version, note in EOL_OS:
        if re.search(family, text) and re.search(version, text):
            return label, eol, note
    return None


# Services retired by Microsoft that still show up in estates.
RETIREMENTS = {
    "basic_public_ip": ("Basic SKU public IP addresses", "2025-09-30", "Upgrade to Standard SKU public IPs"),
    "basic_load_balancer": ("Basic SKU load balancers", "2025-09-30", "Upgrade to Standard Load Balancer"),
    "unmanaged_disks": ("VMs on unmanaged disks", "2026-03-31", "Migrate to managed disks"),
    "classic": ("Classic (ASM) resources", "2024-08-31", "Migrate to Azure Resource Manager equivalents"),
}

# Indicative managed-disk prices per GB-month (USD).
DISK_GB_MONTH = {
    "premium_lrs": 0.15, "premium_zrs": 0.19, "premiumv2_lrs": 0.08, "ultrassd_lrs": 0.12,
    "standardssd_lrs": 0.075, "standardssd_zrs": 0.09, "standard_lrs": 0.045,
}
PUBLIC_IP_MONTH = 3.65
APP_SERVICE_PLAN_MONTH = {
    "free": 0, "shared": 10, "basic": 55, "standard": 70, "premium": 150, "premiumv2": 150,
    "premiumv3": 125, "premium0v3": 62, "premiummv3": 250, "isolated": 300, "isolatedv2": 300,
}

# Defender for Cloud plan -> resource types it protects (to flag unprotected workloads).
DEFENDER_PLANS = {
    "VirtualMachines": ("Defender for Servers", ["microsoft.compute/virtualmachines", "microsoft.hybridcompute/machines"]),
    "SqlServers": ("Defender for Azure SQL", ["microsoft.sql/servers"]),
    "StorageAccounts": ("Defender for Storage", ["microsoft.storage/storageaccounts"]),
    "KeyVaults": ("Defender for Key Vault", ["microsoft.keyvault/vaults"]),
    "AppServices": ("Defender for App Service", ["microsoft.web/sites"]),
    "Containers": ("Defender for Containers", ["microsoft.containerservice/managedclusters"]),
    "CosmosDbs": ("Defender for Cosmos DB", ["microsoft.documentdb/databaseaccounts"]),
    "OpenSourceRelationalDatabases": ("Defender for open-source databases",
                                      ["microsoft.dbforpostgresql/flexibleservers", "microsoft.dbformysql/flexibleservers"]),
    "AI": ("Defender for AI services", ["microsoft.cognitiveservices/accounts"]),
}

AI_RESOURCE_TYPES = (
    "microsoft.cognitiveservices/accounts",
    "microsoft.machinelearningservices/workspaces",
    "microsoft.search/searchservices",
    "microsoft.botservice/botservices",
)
OPENAI_KINDS = ("openai", "aiservices")

MGMT_PORTS = {22: "SSH", 3389: "RDP", 5985: "WinRM", 5986: "WinRM", 1433: "SQL", 3306: "MySQL", 5432: "PostgreSQL"}
OPEN_SOURCES = {"*", "internet", "0.0.0.0/0", "any", "::/0"}


def ports_exposed(port_specs: list[str]) -> list[int]:
    """Which management ports are covered by NSG port specs like '3389', '*', '20-25'."""
    hits = set()
    for spec in port_specs:
        spec = (spec or "").strip()
        if not spec:
            continue
        if spec == "*":
            return sorted(MGMT_PORTS)
        if "-" in spec:
            try:
                lo, hi = (int(x) for x in spec.split("-", 1))
            except ValueError:
                continue
            hits.update(p for p in MGMT_PORTS if lo <= p <= hi)
        elif spec.isdigit() and int(spec) in MGMT_PORTS:
            hits.add(int(spec))
    return sorted(hits)
