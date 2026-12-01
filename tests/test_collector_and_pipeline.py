from estate import pipeline
from estate.collectors.m365 import M365Collector
from estate.demo import build_snapshot
from estate.engagement import Engagement
from estate.graph import GraphError


class FakeGraph:
    """Answers by path; raises GraphError for paths mapped to an int status."""

    def __init__(self, routes):
        self.routes = routes

    def _lookup(self, path, params=None):
        for key, val in sorted(self.routes.items(), key=lambda kv: -len(kv[0])):
            if path.startswith(key):
                if isinstance(val, int):
                    raise GraphError(val, "Forbidden", "nope", path)
                return val(params) if callable(val) else val
        raise GraphError(404, "NotFound", "no route", path)

    def get(self, path, params=None, beta=False):
        return self._lookup(path, params)

    def get_all(self, path, params=None, beta=False):
        r = self._lookup(path, params)
        return r.get("value", []) if isinstance(r, dict) else r

    def iter_all(self, path, params=None, beta=False):
        yield from self.get_all(path, params)

    def get_report(self, path, beta=False):
        return self.get_all(path)


def users_route(params):
    if "signInActivity" in params["$select"]:
        raise GraphError(403, "Authorization_RequestDenied", "Tenant does not have premium license", "/users")
    return [{"id": "1", "userPrincipalName": "a@x", "displayName": "A", "accountEnabled": True, "userType": "Member",
             "createdDateTime": "2024-01-01T00:00:00Z", "assignedLicenses": [{"skuId": "e3"}]}]


ROUTES = {
    "/organization": [{"id": "t1", "displayName": "Cust", "verifiedDomains": [{"name": "cust.com", "isDefault": True}]}],
    "/subscribedSkus": [{"skuId": "e3", "skuPartNumber": "SPE_E3", "capabilityStatus": "Enabled",
                         "prepaidUnits": {"enabled": 5, "warning": 0, "suspended": 0}, "consumedUnits": 1}],
    "/users": users_route,
    "/security/secureScores": 403,
    "/policies/identitySecurityDefaultsEnforcementPolicy": {"isEnabled": False},
    "/identity/conditionalAccess/policies": [{
        "displayName": "MFA all", "state": "enabled",
        "conditions": {"users": {"includeUsers": ["All"]}, "applications": {"includeApplications": ["All"]},
                       "clientAppTypes": ["all"]},
        "grantControls": {"builtInControls": ["mfa"]}}],
    "/reports/authenticationMethods/userRegistrationDetails": [
        {"userPrincipalName": "a@x", "isAdmin": True, "isMfaRegistered": False, "methodsRegistered": []}],
    "/directoryRoles": [{"userPrincipalName": "a@x"}],
    "/reports/getMicrosoft365CopilotUsageUserDetail": 403,
    "/policies/authorizationPolicy": {"defaultUserRolePermissions": {
        "permissionGrantPoliciesAssigned": ["ManagePermissionGrantsForSelf.microsoft-user-default-legacy"]}},
    "/servicePrincipals(": 404,
    "/servicePrincipals": [
        {"id": "sp1", "appId": "a1", "displayName": "ChatGPT", "appOwnerOrganizationId": "other",
         "verifiedPublisher": {"displayName": "OpenAI", "verifiedPublisherId": "1"}},
        {"id": "sp2", "appId": "a2", "displayName": "Microsoft Copilot Chat",
         "appOwnerOrganizationId": "f8cdef31-a31e-4b4a-93e4-5f571e91255a"},
        {"id": "sp3", "appId": "a3", "displayName": "Salesforce", "appOwnerOrganizationId": "other"},
    ],
    "/oauth2PermissionGrants": [
        {"consentType": "Principal", "principalId": "u1", "scope": "openid Files.Read.All"},
        {"consentType": "Principal", "principalId": "u2", "scope": "openid"}],
}


def test_collector_degrades_gracefully():
    snap = M365Collector(FakeGraph(ROUTES), log=lambda m: None, dns_checker=lambda d: {"domain": d}).collect()
    assert snap["tenant"]["default_domain"] == "cust.com"
    assert snap["sign_in_data"] is False
    assert snap["sections"]["sign_in_activity"]["status"] == "unavailable"
    assert snap["sections"]["secure_score"]["status"] == "unavailable"
    assert snap["security"]["ca_policies"][0]["requires_mfa"] and snap["security"]["ca_policies"][0]["all_users"]
    assert snap["ai"]["user_consent_allowed"] is True
    apps = snap["ai"]["ai_apps"]
    assert [a["name"] for a in apps] == ["ChatGPT"]
    assert apps[0]["consented_users"] == 2 and "Files.Read.All" in apps[0]["scopes"]


def test_pipeline_end_to_end(tmp_path):
    eng = Engagement.create("Acme Ltd", root=tmp_path)
    (eng.path / "prices.json").write_text('{"SPE_E3": 30}')
    eng.write_json("m365.json", build_snapshot())
    findings = pipeline.analyze(eng)
    assert findings and eng.has("findings.json")
    xlsx, md, pptx = pipeline.report(eng)
    assert xlsx.exists() and xlsx.stat().st_size > 5000
    assert "Roadmap" in md.read_text()


def test_collected_snapshot_flows_through_rules(tmp_path):
    eng = Engagement.create("Cust", root=tmp_path)
    eng.write_json("m365.json", M365Collector(FakeGraph(ROUTES), log=lambda m: None, dns_checker=lambda d: {"domain": d}).collect())
    ids = {f.id for f in pipeline.analyze(eng)}
    assert {"LIC-001", "SEC-004", "AI-003", "AI-004", "GAP-001"} <= ids
    assert "SEC-002" not in ids  # CA policy enforces MFA for all
    pipeline.report(eng)
