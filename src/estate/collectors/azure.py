"""Azure collector: Resource Graph inventory, Advisor, Defender for Cloud, Cost Management, AI services.

Needs only Reader on the subscriptions (Cost Management data is readable by Reader at
subscription scope for EA/MCA/PAYG; CSP customers often cannot see cost - recorded as a data gap).
Every section degrades independently, like the M365 collector.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Callable

from .. import azure_catalog as ac
from ..graph import ApiError, ArmClient

RawSink = Callable[[str, Any], None]

Q_RESOURCE_SUMMARY = """
Resources
| summarize count_=count() by type=tolower(type), location, subscriptionId
"""

Q_VMS = """
Resources
| where type =~ 'microsoft.compute/virtualmachines'
| project id, name, resourceGroup, subscriptionId, location,
    size = tostring(properties.hardwareProfile.vmSize),
    osType = tostring(properties.storageProfile.osDisk.osType),
    osName = tostring(properties.extended.instanceView.osName),
    osVersion = tostring(properties.extended.instanceView.osVersion),
    imagePublisher = tostring(properties.storageProfile.imageReference.publisher),
    imageOffer = tostring(properties.storageProfile.imageReference.offer),
    imageSku = tostring(properties.storageProfile.imageReference.sku),
    powerState = tostring(properties.extended.instanceView.powerState.code),
    licenseType = tostring(properties.licenseType),
    unmanagedDisk = isnotempty(properties.storageProfile.osDisk.vhd),
    priority = tostring(properties.priority),
    tags
"""

Q_UNATTACHED_DISKS = """
Resources
| where type =~ 'microsoft.compute/disks'
| where isempty(managedBy) and tostring(properties.diskState) =~ 'Unattached'
| project id, name, resourceGroup, subscriptionId, location, sku = tostring(sku.name),
    sizeGb = toint(properties.diskSizeGB), created = tostring(properties.timeCreated), tags
"""

Q_PUBLIC_IPS = """
Resources
| where type =~ 'microsoft.network/publicipaddresses'
| project id, name, resourceGroup, subscriptionId, location, sku = tostring(sku.name),
    ip = tostring(properties.ipAddress),
    attached = isnotempty(properties.ipConfiguration) or isnotempty(properties.natGateway)
"""

Q_LOAD_BALANCERS = """
Resources
| where type =~ 'microsoft.network/loadbalancers'
| project id, name, resourceGroup, subscriptionId, location, sku = tostring(sku.name),
    backendPools = array_length(properties.backendAddressPools)
"""

Q_APP_SERVICE_PLANS = """
Resources
| where type =~ 'microsoft.web/serverfarms'
| project id, name, resourceGroup, subscriptionId, location, sku = tostring(sku.name),
    tier = tostring(sku.tier), sites = toint(properties.numberOfSites)
"""

Q_NSG_OPEN_RULES = """
Resources
| where type =~ 'microsoft.network/networksecuritygroups'
| mv-expand rule = properties.securityRules
| where tostring(rule.properties.direction) =~ 'Inbound' and tostring(rule.properties.access) =~ 'Allow'
| project nsg = name, id, resourceGroup, subscriptionId, rule = tostring(rule.name),
    priority = toint(rule.properties.priority),
    source = tostring(rule.properties.sourceAddressPrefix), sources = rule.properties.sourceAddressPrefixes,
    port = tostring(rule.properties.destinationPortRange), ports = rule.properties.destinationPortRanges,
    attachedSubnets = array_length(properties.subnets), attachedNics = array_length(properties.networkInterfaces)
"""

Q_STORAGE = """
Resources
| where type =~ 'microsoft.storage/storageaccounts'
| project id, name, resourceGroup, subscriptionId, location, kind, sku = tostring(sku.name),
    publicBlob = tobool(properties.allowBlobPublicAccess), minTls = tostring(properties.minimumTlsVersion),
    httpsOnly = tobool(properties.supportsHttpsTrafficOnly), publicNetwork = tostring(properties.publicNetworkAccess),
    defaultAction = tostring(properties.networkAcls.defaultAction), sharedKey = tobool(properties.allowSharedKeyAccess)
"""

Q_BACKUP_ITEMS = """
RecoveryServicesResources
| where type =~ 'microsoft.recoveryservices/vaults/backupfabrics/protectioncontainers/protecteditems'
| where tostring(properties.workloadType) =~ 'VM'
| project vmId = tolower(tostring(properties.sourceResourceId)), lastBackup = tostring(properties.lastBackupTime),
    status = tostring(properties.lastBackupStatus), protectionState = tostring(properties.protectionState)
"""

Q_ADVISOR = """
AdvisorResources
| where type =~ 'microsoft.advisor/recommendations'
| project id, subscriptionId, category = tostring(properties.category), impact = tostring(properties.impact),
    problem = tostring(properties.shortDescription.problem), solution = tostring(properties.shortDescription.solution),
    resourceId = tostring(properties.resourceMetadata.resourceId),
    impactedField = tostring(properties.impactedField), impactedValue = tostring(properties.impactedValue),
    recommendationTypeId = tostring(properties.recommendationTypeId),
    savings = todouble(properties.extendedProperties.savingsAmount),
    annualSavings = todouble(properties.extendedProperties.annualSavingsAmount),
    currency = tostring(properties.extendedProperties.savingsCurrency),
    term = tostring(properties.extendedProperties.term)
"""

Q_SECURE_SCORES = """
SecurityResources
| where type =~ 'microsoft.security/securescores' and name =~ 'ascScore'
| project subscriptionId, current = todouble(properties.score.current), max = todouble(properties.score.max),
    percentage = todouble(properties.score.percentage)
"""

Q_UNHEALTHY_ASSESSMENTS = """
SecurityResources
| where type =~ 'microsoft.security/assessments'
| where tostring(properties.status.code) =~ 'Unhealthy'
| summarize resources = count() by recommendation = tostring(properties.displayName),
    severity = tostring(properties.metadata.severity)
| order by resources desc
"""

Q_AI_SERVICES = """
Resources
| where type in~ ('microsoft.cognitiveservices/accounts', 'microsoft.machinelearningservices/workspaces',
                  'microsoft.search/searchservices', 'microsoft.botservice/botservices')
| project id, name, type = tolower(type), kind = tolower(kind), resourceGroup, subscriptionId, location,
    sku = tostring(sku.name), publicNetwork = tostring(properties.publicNetworkAccess),
    localAuthDisabled = tobool(properties.disableLocalAuth), endpoint = tostring(properties.endpoint),
    created = tostring(properties.dateCreated)
"""


def _month_start(d: date, back: int) -> date:
    y, m = d.year, d.month - back
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


class AzureCollector:
    def __init__(self, arm: ArmClient, raw_sink: RawSink | None = None, log: Callable[[str], None] = print,
                 subscriptions: list[str] | None = None, cost_months: int = 3, today: date | None = None):
        self.arm = arm
        self.raw = raw_sink or (lambda name, data: None)
        self.log = log
        self.only_subs = [s.lower() for s in subscriptions or []]
        self.cost_months = cost_months
        self.today = today or datetime.now(timezone.utc).date()
        self.sections: dict[str, dict[str, Any]] = {}
        self.sub_ids: list[str] = []

    def _section(self, name: str, fn: Callable[[], Any], default: Any = None) -> Any:
        self.log(f"  - {name}")
        try:
            result = fn()
            self.sections[name] = {"status": "ok"}
            return result
        except ApiError as e:
            self.log(f"    ! {e.friendly}")
            self.sections[name] = {"status": "unavailable", "reason": e.friendly, "http_status": e.status}
            return default

    def _rg(self, name: str, query: str) -> list[dict[str, Any]]:
        rows = self.arm.resource_graph(query, self.sub_ids)
        self.raw(name, rows)
        return rows

    # -- collection -------------------------------------------------------------
    def collect(self) -> dict[str, Any]:
        subs = self._section("subscriptions", self._subscriptions, [])
        self.sub_ids = [s["id"] for s in subs if s["state"] == "Enabled"]
        if not self.sub_ids:
            self.log("    ! No enabled subscriptions visible to this account")
        q = self._rg_section
        snapshot = {
            "schema": 1,
            "source": "azure",
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "subscriptions": subs,
            "resource_summary": q("resource_summary", Q_RESOURCE_SUMMARY),
            "vms": q("vms", Q_VMS),
            "unattached_disks": q("unattached_disks", Q_UNATTACHED_DISKS),
            "public_ips": q("public_ips", Q_PUBLIC_IPS),
            "load_balancers": q("load_balancers", Q_LOAD_BALANCERS),
            "app_service_plans": q("app_service_plans", Q_APP_SERVICE_PLANS),
            "nsg_open_rules": self._nsg_rules(),
            "storage_accounts": q("storage_accounts", Q_STORAGE),
            "backup_items": q("backup", Q_BACKUP_ITEMS),
            "advisor": q("advisor", Q_ADVISOR),
            "defender_scores": q("defender_score", Q_SECURE_SCORES),
            "defender_assessments": q("defender_assessments", Q_UNHEALTHY_ASSESSMENTS),
            "defender_plans": self._section("defender_plans", self._defender_plans, []),
            "ai_services": self._section("ai_services", self._ai_services, []),
            "cost": self._section("cost", self._cost, []),
        }
        snapshot["sections"] = self.sections
        return snapshot

    def _rg_section(self, name: str, query: str) -> list[dict[str, Any]]:
        if not self.sub_ids:
            self.sections[name] = {"status": "unavailable", "reason": "No subscriptions visible"}
            return []
        return self._section(name, lambda: self._rg(name, query), [])

    def _subscriptions(self) -> list[dict[str, Any]]:
        raw = self.arm.get_all("/subscriptions", "2022-12-01")
        self.raw("subscriptions", raw)
        subs = [{
            "id": s["subscriptionId"],
            "name": s.get("displayName"),
            "state": s.get("state"),
            "tenant_id": s.get("tenantId"),
            "offer": (s.get("subscriptionPolicies") or {}).get("quotaId"),
            "spending_limit": (s.get("subscriptionPolicies") or {}).get("spendingLimit"),
        } for s in raw]
        if self.only_subs:
            subs = [s for s in subs if s["id"].lower() in self.only_subs or (s["name"] or "").lower() in self.only_subs]
        return subs

    def _nsg_rules(self) -> list[dict[str, Any]]:
        rows = self._rg_section("nsg_rules", Q_NSG_OPEN_RULES)
        out = []
        for r in rows:
            sources = [r.get("source") or ""] + list(r.get("sources") or [])
            if not any(s.strip().lower() in ac.OPEN_SOURCES for s in sources if s):
                continue
            exposed = ac.ports_exposed([r.get("port") or ""] + list(r.get("ports") or []))
            if not exposed:
                continue
            out.append({
                "nsg": r["nsg"], "id": r["id"], "resourceGroup": r.get("resourceGroup"),
                "subscriptionId": r.get("subscriptionId"), "rule": r.get("rule"), "priority": r.get("priority"),
                "ports": exposed, "services": sorted({ac.MGMT_PORTS[p] for p in exposed}),
                "in_use": bool(r.get("attachedSubnets") or r.get("attachedNics")),
            })
        return out

    def _defender_plans(self) -> list[dict[str, Any]]:
        out = []
        for sid in self.sub_ids:
            try:
                plans = self.arm.get_all(f"/subscriptions/{sid}/providers/Microsoft.Security/pricings", "2024-01-01")
            except ApiError as e:
                if e.status in (403, 404):
                    continue
                raise
            out.extend({"subscriptionId": sid, "plan": p.get("name"),
                        "tier": (p.get("properties") or {}).get("pricingTier"),
                        "sub_plan": (p.get("properties") or {}).get("subPlan")} for p in plans)
        self.raw("defenderPlans", out)
        return out

    def _ai_services(self) -> list[dict[str, Any]]:
        if not self.sub_ids:
            return []
        rows = self._rg("aiServices", Q_AI_SERVICES)
        for r in rows:
            r["deployments"] = []
            if r["type"] == "microsoft.cognitiveservices/accounts" and r.get("kind") in ac.OPENAI_KINDS:
                try:
                    deps = self.arm.get_all(f"{r['id']}/deployments", "2024-10-01")
                except ApiError:
                    r["deployments_error"] = True
                    continue
                r["deployments"] = [{
                    "name": d.get("name"),
                    "model": ((d.get("properties") or {}).get("model") or {}).get("name"),
                    "version": ((d.get("properties") or {}).get("model") or {}).get("version"),
                    "sku": (d.get("sku") or {}).get("name"),
                    "capacity": (d.get("sku") or {}).get("capacity"),
                } for d in deps]
        self.raw("aiServicesWithDeployments", rows)
        return rows

    def _cost(self) -> list[dict[str, Any]]:
        start = _month_start(self.today, self.cost_months)
        end = _month_start(self.today, 0)
        body = {
            "type": "ActualCost",
            "timeframe": "Custom",
            "timePeriod": {"from": f"{start.isoformat()}T00:00:00Z", "to": f"{end.isoformat()}T00:00:00Z"},
            "dataset": {
                "granularity": "Monthly",
                "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
                "grouping": [{"type": "Dimension", "name": "ServiceName"}],
            },
        }
        rows: list[dict[str, Any]] = []
        failures = []
        for sid in self.sub_ids:
            try:
                page = self.arm.post(f"/subscriptions/{sid}/providers/Microsoft.CostManagement/query", "2023-11-01", body)
            except ApiError as e:
                failures.append(e)
                continue
            while True:
                props = page.get("properties") or {}
                cols = [c["name"].lower() for c in props.get("columns", [])]
                for row in props.get("rows", []):
                    rec = dict(zip(cols, row))
                    month = str(rec.get("billingmonth") or rec.get("usagedate") or "")[:7]
                    if month.isdigit():  # usagedate as 20260901
                        month = f"{month[:4]}-{month[4:6]}"
                    rows.append({"subscriptionId": sid, "month": month, "service": rec.get("servicename") or "Other",
                                 "cost": float(rec.get("cost") or rec.get("pretaxcost") or 0),
                                 "currency": rec.get("currency")})
                if not props.get("nextLink"):
                    break
                page = self.arm.post(props["nextLink"], "2023-11-01", body)
        self.raw("cost", rows)
        if failures and len(failures) == len(self.sub_ids):
            raise failures[0]
        return rows
