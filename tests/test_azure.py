from datetime import date, datetime, timezone

from estate import azure_catalog as ac
from estate.collectors.azure import AzureCollector
from estate.demo import build_azure_snapshot
from estate.engagement import Engagement
from estate.graph import ApiError
from estate import pipeline
from estate.rules import Context, run_rules

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
SUB = "00000000-0000-0000-0000-000000000001"


def run(azure):
    return {f.id: f for f in run_rules(Context({}, {}, "USD", NOW, azure=azure))}


def base(**over):
    snap = {"subscriptions": [{"id": SUB, "name": "Prod", "state": "Enabled"}], "sections": {}}
    snap.update(over)
    return snap


def vm(name, **kw):
    v = {"id": f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/{name}",
         "name": name, "subscriptionId": SUB, "resourceGroup": "rg", "osType": "Linux", "osName": "", "osVersion": "",
         "imageOffer": "", "imageSku": "", "imagePublisher": "", "powerState": "PowerState/running", "licenseType": "",
         "unmanagedDisk": False, "priority": ""}
    v.update(kw)
    return v


def test_eol_matching():
    assert ac.match_eol("Windows", "Windows Server 2012 R2 Datacenter", "6.3.9600")[0].startswith("Windows Server 2012")
    assert ac.match_eol("Windows", None, None, "WindowsServer", "2016-Datacenter")[0] == "Windows Server 2016"
    assert ac.match_eol("Windows", "Windows Server 2019 Datacenter", "10.0.17763") is None
    assert ac.match_eol("Linux", "centos", "7.9.2009")[0] == "CentOS 7"
    assert ac.match_eol("Linux", "ubuntu", "22.04", "0001-com-ubuntu-server-jammy", "22_04-lts-gen2") is None
    assert ac.match_eol("Linux", None, None, "0001-com-ubuntu-server-focal", "20_04-lts")[0] == "Ubuntu 20.04"
    assert ac.match_eol("Linux", "rhel", "8.7") is None


def test_ports_exposed():
    assert ac.ports_exposed(["3389"]) == [3389]
    assert ac.ports_exposed(["20-25"]) == [22]
    assert 22 in ac.ports_exposed(["*"])
    assert ac.ports_exposed(["443", "80"]) == []


def test_eol_and_hybrid_benefit_and_stopped():
    f = run(base(vms=[
        vm("old", osType="Windows", osName="Windows Server 2012 R2 Datacenter"),
        vm("soon", osType="Windows", osName="Windows Server 2016 Datacenter", licenseType="Windows_Server"),
        vm("new", osType="Windows", osName="Windows Server 2022", powerState="PowerState/stopped"),
        vm("avd", osType="Windows", imagePublisher="MicrosoftWindowsDesktop"),
    ]))
    lc = f["AZ-LC-001"]
    assert {i["vm"]: i["status"] for i in lc.items}["old"] == "End of support"
    assert {i["vm"] for i in lc.items} == {"old", "soon"} and lc.severity == "high"
    assert {i["vm"] for i in f["AZ-COST-006"].items} == {"old", "new"}
    assert f["AZ-COST-004"].affected == 1


def test_advisor_split_and_no_double_count():
    disk_id = f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.Compute/disks/d1"
    adv = [
        {"category": "Cost", "problem": "Right-size VM", "solution": "Resize", "annualSavings": 1200, "resourceId": "x",
         "impactedValue": "vm1", "subscriptionId": SUB},
        {"category": "Cost", "problem": "Delete unattached disk", "solution": "Delete", "annualSavings": 600,
         "resourceId": disk_id, "impactedValue": "d1", "subscriptionId": SUB},
        {"category": "Cost", "problem": "Buy reserved instances", "solution": "Buy", "annualSavings": 2400,
         "impactedValue": "D4s", "subscriptionId": SUB},
        {"category": "Cost", "problem": "Buy a compute savings plan", "solution": "Buy", "annualSavings": 1200,
         "impactedValue": "compute", "subscriptionId": SUB},
        {"category": "Security", "problem": "MFA", "solution": "Enable"},
    ]
    disks = [{"id": disk_id, "name": "d1", "sku": "Premium_LRS", "sizeGb": 100, "subscriptionId": SUB},
             {"id": disk_id + "x", "name": "d2", "sku": "Standard_LRS", "sizeGb": 100, "subscriptionId": SUB}]
    f = run(base(advisor=adv, unattached_disks=disks))
    assert f["AZ-COST-001"].monthly_saving == 150
    assert f["AZ-COST-002"].monthly_saving == 200  # max(RI, SP), not the sum
    assert [i["name"] for i in f["AZ-COST-003"].items] == ["d2"]  # d1 already priced by Advisor


def test_security_rules():
    f = run(base(
        sections={"defender_plans": {"status": "ok"}, "backup": {"status": "ok"}},
        nsg_open_rules=[{"nsg": "n", "rule": "rdp", "ports": [3389], "services": ["RDP"], "in_use": True, "subscriptionId": SUB},
                        {"nsg": "n2", "rule": "ssh", "ports": [22], "services": ["SSH"], "in_use": False, "subscriptionId": SUB}],
        storage_accounts=[{"name": "s1", "publicBlob": True, "httpsOnly": True, "minTls": "TLS1_2", "subscriptionId": SUB},
                          {"name": "s2", "publicBlob": None, "httpsOnly": True, "minTls": "TLS1_2", "subscriptionId": SUB}],
        resource_summary=[{"type": "microsoft.compute/virtualmachines", "subscriptionId": SUB, "count_": 2, "location": "x"}],
        defender_plans=[{"subscriptionId": SUB, "plan": "VirtualMachines", "tier": "Free"}],
        vms=[vm("a"), vm("b")],
        backup_items=[{"vmId": vm("a")["id"].lower(), "protectionState": "Protected"}],
    ))
    assert f["AZ-SEC-003"].severity == "critical" and f["AZ-SEC-003"].affected == 1
    assert [i["storage_account"] for i in f["AZ-SEC-004"].items] == ["s1"]
    assert f["AZ-SEC-002"].items[0]["plan"] == "Defender for Servers"
    assert [i["vm"] for i in f["AZ-RES-001"].items] == ["b"]


def test_backup_rule_needs_data():
    assert "AZ-RES-001" not in run(base(vms=[vm("a")], sections={"backup": {"status": "unavailable"}}))


def test_ai_governance():
    f = run(base(ai_services=[{"name": "oai", "type": "microsoft.cognitiveservices/accounts", "kind": "openai",
                               "publicNetwork": "Enabled", "localAuthDisabled": False, "subscriptionId": SUB,
                               "deployments": [{"name": "g", "model": "gpt-4o", "version": "1"}]}]))
    assert "API key auth" in f["AZ-AI-001"].items[0]["issues"]
    assert "gpt-4o" in f["AZ-AI-002"].summary


def test_demo_covers_every_azure_rule_area():
    ids = set(run(build_azure_snapshot()))
    assert {"AZ-COST-001", "AZ-COST-002", "AZ-COST-003", "AZ-COST-006", "AZ-SEC-001", "AZ-SEC-002", "AZ-SEC-003",
            "AZ-SEC-004", "AZ-RES-001", "AZ-LC-001", "AZ-LC-002", "AZ-AI-001", "AZ-AI-002"} <= ids


class FakeArm:
    def __init__(self, fail_cost=False):
        self.fail_cost = fail_cost
        self.queries = []

    def get_all(self, path, api_version, params=None):
        if path == "/subscriptions":
            return [{"subscriptionId": SUB, "displayName": "Prod", "state": "Enabled",
                     "subscriptionPolicies": {"quotaId": "EnterpriseAgreement_2014-09-01"}},
                    {"subscriptionId": "dead", "displayName": "Old", "state": "Disabled"}]
        if path.endswith("/pricings"):
            return [{"name": "VirtualMachines", "properties": {"pricingTier": "Free"}}]
        if path.endswith("/deployments"):
            return [{"name": "gpt", "properties": {"model": {"name": "gpt-4o", "version": "x"}}, "sku": {"name": "S", "capacity": 10}}]
        raise ApiError(404, "NotFound", path, path)

    def resource_graph(self, query, subs):
        assert subs == [SUB]  # disabled subscription excluded
        self.queries.append(query)
        if "securityRules" in query:
            return [{"nsg": "n", "id": "i", "rule": "r", "source": "Internet", "sources": [], "port": "3389", "ports": [],
                     "attachedNics": 1},
                    {"nsg": "n", "id": "i", "rule": "web", "source": "*", "sources": [], "port": "443", "ports": []},
                    {"nsg": "n", "id": "i", "rule": "vpn", "source": "10.0.0.0/8", "sources": [], "port": "22", "ports": []}]
        if "AdvisorResources" in query:
            raise ApiError(403, "AuthorizationFailed", "no", "rg")
        if "cognitiveservices" in query:
            return [{"id": "/x/oai", "name": "oai", "type": "microsoft.cognitiveservices/accounts", "kind": "openai"}]
        return []

    def post(self, path, api_version, body):
        if self.fail_cost:
            raise ApiError(401, "Unauthorized", "CSP", path)
        assert body["timePeriod"]["from"].startswith("2026-09-01") and body["timePeriod"]["to"].startswith("2026-12-01")
        return {"properties": {"columns": [{"name": "Cost"}, {"name": "BillingMonth"}, {"name": "ServiceName"},
                                           {"name": "Currency"}],
                               "rows": [[100.5, "2026-10-01T00:00:00", "Storage", "EUR"]]}}


def test_azure_collector():
    snap = AzureCollector(FakeArm(), log=lambda m: None, today=date(2026, 12, 1)).collect()
    assert [s["id"] for s in snap["subscriptions"] if s["state"] == "Enabled"] == [SUB]
    assert len(snap["nsg_open_rules"]) == 1 and snap["nsg_open_rules"][0]["services"] == ["RDP"]
    assert snap["sections"]["advisor"]["status"] == "unavailable"
    assert snap["ai_services"][0]["deployments"][0]["model"] == "gpt-4o"
    assert snap["cost"] == [{"subscriptionId": SUB, "month": "2026-10", "service": "Storage", "cost": 100.5, "currency": "EUR"}]


def test_azure_collector_cost_gap(tmp_path):
    snap = AzureCollector(FakeArm(fail_cost=True), log=lambda m: None, today=date(2026, 12, 1)).collect()
    assert snap["sections"]["cost"]["status"] == "unavailable"
    eng = Engagement.create("Az only", root=tmp_path)
    eng.write_json("azure.json", snap)
    findings = {f.id: f for f in pipeline.analyze(eng)}
    gaps = findings["GAP-001"].items
    assert {"Azure"} == {g["source"] for g in gaps}
    xlsx, md, pptx = pipeline.report(eng)  # Azure-only engagement must still report
    assert xlsx.exists() and "Azure" in md.read_text()
