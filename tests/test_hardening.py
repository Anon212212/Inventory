from datetime import datetime, timezone

from estate import catalog, checklist, dnscheck
from estate.collectors.m365 import M365Collector
from estate.demo import build_snapshot
from estate.graph import GraphError
from estate.rules import Context, run_rules

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
GA = catalog.GLOBAL_ADMIN_ROLE_TEMPLATE
EXO_ADMIN = "29232cdf-9323-42fd-ade2-1d097af3e4de"


def user(uid, upn, synced=False, skus=(), last="2026-11-28T00:00:00Z", user_type="Member", created="2024-01-01T00:00:00Z"):
    return {"id": uid, "upn": upn, "display_name": upn, "enabled": True, "user_type": user_type, "synced": synced,
            "created": created, "sku_ids": list(skus), "last_sign_in": last}


def role(uid, upn, role_id=GA, ptype="user"):
    return {"role": catalog.PRIVILEGED_ROLES[role_id], "role_id": role_id, "principal_id": uid, "principal": upn,
            "principal_type": ptype, "scope": "/", "assignment": "active"}


def snap(skus=None, users=(), hardening=None, security=None, sections=None):
    return {"skus": skus or [], "users": list(users), "sign_in_data": True, "sections": sections or {},
            "security": security or {}, "hardening": hardening or {}, "ai": {}}


P2_SKU = {"sku_id": "e5", "part_number": "SPE_E5", "name": "E5", "capability_status": "Enabled", "enabled": 10,
          "consumed": 2, "warning": 0, "suspended": 0}


def run(s):
    return {f.id: f for f in run_rules(Context(s, dict(catalog.LIST_PRICES_USD), "USD", NOW))}


def test_capabilities_from_service_plans_and_fallback():
    with_plans = {**P2_SKU, "service_plans": ["AAD_PREMIUM_P2", "INTUNE_A"]}
    assert catalog.capabilities({"skus": [with_plans]}) == {"entra_p1": 10, "entra_p2": 10, "intune": 10}
    assert "mdo_p2" in catalog.capabilities({"skus": [P2_SKU]})  # part-number fallback


def test_privileged_access_findings():
    users = [user("1", "admin@x.com", synced=True, skus=["e5"]), user("2", "bg1@x.onmicrosoft.com"),
             user("3", "bg2@x.onmicrosoft.com")]
    roles = [role("1", "admin@x.com"), role("1", "admin@x.com", EXO_ADMIN), role("2", "bg1@x.onmicrosoft.com"),
             role("3", "bg2@x.onmicrosoft.com"), role("sp", "svc-app", EXO_ADMIN, "servicePrincipal")]
    f = run(snap([P2_SKU], users, {"privileged_roles": roles, "pim": {"eligible": [], "activated": []}}))
    assert f["PRIV-001"].affected == 2
    assert f["PRIV-002"].severity == "high" and "not used" in f["PRIV-002"].title
    assert {i["account"] for i in f["PRIV-002"].items} == {"admin@x.com", "svc-app"}  # break-glass excluded
    assert f["PRIV-003"].items[0]["account"] == "admin@x.com"
    assert f["PRIV-004"].affected == 1
    assert "PRIV-005" not in f  # two healthy break-glass accounts, no CA policies, recent sign-ins


def test_pim_activation_is_not_standing():
    users = [user("1", "a@x.com")]
    h = {"privileged_roles": [role("1", "a@x.com", EXO_ADMIN)],
         "pim": {"eligible": [{"principal_id": "1", "role_id": EXO_ADMIN}], "activated": [{"principal_id": "1", "role_id": EXO_ADMIN}]}}
    assert "PRIV-002" not in run(snap([P2_SKU], users, h))


def test_emergency_access_issues():
    users = [user("2", "bg1@x.onmicrosoft.com", last=None)]
    pol = {"name": "MFA all", "state": "enabled", "all_users": True, "all_apps": True, "requires_mfa": True,
           "blocks": False, "exclude_user_ids": [], "exclude_groups": []}
    f = run(snap([], users, {"privileged_roles": [role("2", "bg1@x.onmicrosoft.com")]}, {"ca_policies": [pol]}))
    checks = [i["check"] for i in f["PRIV-005"].items]
    assert any("two" in c for c in checks) and any("excluded" in c for c in checks) and any("90" in c for c in checks)
    assert run(snap([], [], {"privileged_roles": []}))["PRIV-005"].severity == "high"


def test_sms_dependency_and_admin_phishing_resistance():
    users = [user("1", "a@x.com"), user("2", "u@x.com"), user("3", "ok@x.com")]
    reg = [{"upn": "a@x.com", "is_admin": True, "mfa_registered": True, "methods": ["microsoftAuthenticatorPush"]},
           {"upn": "u@x.com", "is_admin": False, "mfa_registered": True, "methods": ["mobilePhone"]},
           {"upn": "ok@x.com", "is_admin": False, "mfa_registered": True, "methods": ["passKeyDeviceBound"]}]
    f = run(snap([], users, {"auth_methods_policy": {"methods": {"Sms": "enabled", "Fido2": "disabled"}}},
                 {"mfa_registration": reg}))
    assert [i["user"] for i in f["AUTH-001"].items] == ["u@x.com"]
    assert f["AUTH-001"].severity == "high"  # retirement is ~2 months away
    assert [i["admin"] for i in f["AUTH-002"].items] == ["a@x.com"]
    assert "disabled" in f["AUTH-002"].summary


def test_legacy_signins_success_vs_spray():
    ok = run(snap(hardening={"legacy_signins": [{"user": "s@x", "client": "Authenticated SMTP", "success": 3, "failure": 0}]}))
    assert ok["AUTH-003"].severity == "high"
    spray = run(snap(hardening={"legacy_signins": [{"user": "s@x", "client": "IMAP4", "success": 0, "failure": 9}]}))
    assert spray["AUTH-003"].severity == "medium" and spray["AUTH-003"].horizon == "Next"


def test_app_permissions_and_credentials():
    perms = [{"app": "Archiver", "client_id": "c1", "resource": "Office 365 Exchange Online", "permission": "full_access_as_app",
              "first_party": False, "own_tenant": False, "enabled": True},
             {"app": "Teams", "client_id": "c2", "resource": "Microsoft Graph", "permission": "Mail.Read",
              "first_party": True, "enabled": True},
             {"app": "Reader", "client_id": "c3", "resource": "Microsoft Graph", "permission": "User.Read.All",
              "first_party": False, "enabled": True}]
    creds = [{"app": "A", "type": "secret", "name": "s", "start": "2026-01-01T00:00:00Z", "end": "2030-01-01T00:00:00Z"},
             {"app": "B", "type": "secret", "name": "s", "start": "2025-01-01T00:00:00Z", "end": "2026-01-01T00:00:00Z"},
             {"app": "C", "type": "certificate", "name": "c", "start": "2026-01-01T00:00:00Z", "end": "2027-06-01T00:00:00Z"}]
    f = run(snap(hardening={"app_permissions": perms, "app_credentials": creds}))
    assert [i["app"] for i in f["APP-001"].items] == ["Archiver"]
    assert {i["app"]: i["issue"][:7] for i in f["APP-002"].items} == {"A": "Secret ", "B": "Expired"}


def test_guests_and_settings():
    users = [user("g1", "g1#EXT#@x", user_type="Guest", last=None), user("g2", "g2#EXT#@x", user_type="Guest")]
    f = run(snap(users=users, hardening={"tenant_settings": {"allow_invites_from": "everyone",
                                                                 "guest_role": "Same access as members"}}))
    assert [i["guest"] for i in f["GST-001"].items] == ["g1#EXT#@x"]
    assert f["GST-002"].affected == 2


def test_email_dns_rules():
    dns = [{"domain": "a.com", "mx": ["a-com.mail.protection.outlook.com"], "m365_mx": True, "spf": "v=spf1 -all",
            "spf_records": 1, "spf_all": "-all", "dmarc": None, "dmarc_policy": None, "dkim_m365": False},
           {"domain": "parked.com", "mx": [], "spf": None, "spf_records": 0, "dmarc": None, "dmarc_policy": None},
           {"domain": "good.com", "mx": ["x"], "spf": "v=spf1 -all", "spf_records": 1, "spf_all": "-all",
            "dmarc": "v=DMARC1; p=reject; rua=mailto:r@good.com", "dmarc_policy": "reject", "dmarc_pct": 100,
            "dmarc_rua": True, "dkim_m365": False, "m365_mx": False},
           {"domain": "broken.com", "error": "timeout"}]
    f = run(snap(hardening={"email_dns": dns}))["MAIL-001"]
    assert f.severity == "high"
    assert {(i["domain"], i["issue"][:8]) for i in f.items} == {("a.com", "No DMARC"), ("a.com", "DKIM not"),
                                                               ("parked.com", "Parked d")}


class FakeResolver:
    def __init__(self, records):
        self.records = records

    def resolve(self, name, rtype):
        import dns.resolver
        vals = self.records.get((name, rtype))
        if vals is None:
            raise dns.resolver.NXDOMAIN()

        class RR:
            def __init__(self, v):
                self.v = v
                self.strings = [v.encode()]

            def to_text(self):
                return self.v
        return [RR(v) for v in vals]


def test_dnscheck_parsing():
    r = FakeResolver({
        ("x.com", "MX"): ["0 x-com.mail.protection.outlook.com."],
        ("x.com", "TXT"): ["v=spf1 include:spf.protection.outlook.com ~all", "google-site-verification=abc"],
        ("_dmarc.x.com", "TXT"): ["v=DMARC1; p=quarantine; pct=50; rua=mailto:d@x.com"],
        ("selector1._domainkey.x.com", "CNAME"): ["selector1-x-com._domainkey.x.onmicrosoft.com."],
    })
    d = dnscheck.check_domain("x.com", resolver=r)
    assert d["m365_mx"] and d["spf_all"] == "~all" and d["dmarc_policy"] == "quarantine" and d["dmarc_pct"] == 50
    assert d["dkim_m365"] and d["dmarc_rua"]


def test_sharepoint_devices_detection_and_unused_caps():
    h = {"sharepoint": {"sharingCapability": "externalUserAndGuestSharing", "isLegacyAuthProtocolsEnabled": False},
         "intune_devices": [], "pim": {"eligible": [], "activated": []},
         "risky_users": [{"user": "a@x", "level": "high"}],
         "incidents": [{"title": "t", "severity": "high", "assigned_to": None, "created": "2026-11-01T00:00:00Z"},
                       {"title": "n", "severity": "high", "assigned_to": "soc", "created": "2026-11-01T00:00:00Z"}]}
    f = run(snap([P2_SKU], hardening=h, security={"ca_policies": [
        {"name": "p", "state": "enabled", "all_users": True, "all_apps": True, "requires_mfa": True, "blocks": False}]}))
    assert f["SPO-001"].severity == "high"
    assert f["DET-001"].severity == "high" and f["DET-002"].affected == 1
    caps = {i["capability"] for i in f["CAP-001"].items}
    assert caps == {"Entra ID P2 - Privileged Identity Management", "Entra ID P2 - Identity Protection", "Microsoft Intune"}
    assert "AUD-001" not in f  # E5 includes Audit (Premium)


def test_checklist_statuses():
    s = build_snapshot()
    findings = run_rules(Context(s, dict(catalog.LIST_PRICES_USD), "USD", NOW))
    rows = {r["number"]: r for r in checklist.evaluate(findings, s["sections"])}
    assert len(rows) == 20
    assert rows[3]["status"] == "Issues found" and "PRIV-002" in rows[3]["findings"]
    assert rows[11]["status"] == "Manual review" and "Get-HostedOutboundSpamFilterPolicy" in rows[11]["how_to_check"]
    assert rows[20]["status"].startswith("Delivered")
    empty = {r["number"]: r for r in checklist.evaluate([], {})}
    assert empty[12]["status"] == "Not assessed (data gap)"
    assert empty[12]["status"] != empty[15]["status"]


class Graph:
    def __init__(self, routes):
        self.routes = routes

    def _find(self, path):
        for k, v in sorted(self.routes.items(), key=lambda kv: -len(kv[0])):
            if path.startswith(k):
                if isinstance(v, int):
                    raise GraphError(v, "x", "x", path)
                return v
        raise GraphError(404, "NotFound", "x", path)

    def get(self, path, params=None, beta=False):
        return self._find(path)

    def get_all(self, path, params=None, beta=False):
        r = self._find(path)
        return r.get("value", []) if isinstance(r, dict) else r

    def iter_all(self, path, params=None, beta=False):
        yield from self.get_all(path, params)

    def get_report(self, path, beta=False):
        return self.get_all(path)


def test_collector_hardening_sections():
    routes = {
        "/organization": [{"id": "tid", "verifiedDomains": [{"name": "c.com", "isDefault": True},
                                                            {"name": "c.onmicrosoft.com"}], "onPremisesSyncEnabled": True}],
        "/roleManagement/directory/roleAssignments": [
            {"roleDefinitionId": GA, "principalId": "u1", "directoryScopeId": "/",
             "principal": {"@odata.type": "#microsoft.graph.user", "userPrincipalName": "a@c.com"}},
            {"roleDefinitionId": "88d8e3e3-8f55-4a1e-953a-9b9898b8876b", "principalId": "u2",
             "principal": {"@odata.type": "#microsoft.graph.user"}}],  # Directory Readers - not privileged
        "/roleManagement/directory/roleEligibilitySchedules": 400,
        "/policies/authenticationMethodsPolicy": {"authenticationMethodConfigurations": [
            {"id": "Sms", "state": "enabled"}, {"id": "Fido2", "state": "disabled"}]},
        "/auditLogs/signIns": [
            {"userPrincipalName": "p@c.com", "clientAppUsed": "Authenticated SMTP", "status": {"errorCode": 0},
             "createdDateTime": "2026-11-30T00:00:00Z"},
            {"userPrincipalName": "p@c.com", "clientAppUsed": "Authenticated SMTP", "status": {"errorCode": 50126},
             "createdDateTime": "2026-11-29T00:00:00Z"}],
        "/servicePrincipals(appId='00000003": {"id": "graph", "displayName": "Microsoft Graph",
                                                "appRoles": [{"id": "r1", "value": "Mail.Read"}]},
        "/servicePrincipals(appId='00000002": 404,
        "/servicePrincipals/graph/appRoleAssignedTo": [{"principalId": "sp1", "principalDisplayName": "Bot", "appRoleId": "r1"}],
        "/servicePrincipals": [{"id": "sp1", "appId": "a1", "displayName": "Bot", "appOwnerOrganizationId": "tid"}],
        "/policies/authorizationPolicy": {"allowInvitesFrom": "everyone", "defaultUserRolePermissions": {
            "allowedToCreateApps": True, "permissionGrantPoliciesAssigned": []}},
        "/policies/adminConsentRequestPolicy": {"isEnabled": False},
        "/admin/sharepoint/settings": {"sharingCapability": "externalUserAndGuestSharing", "other": 1},
    }
    seen = []
    snap = M365Collector(Graph(routes), log=lambda m: None, dns_checker=lambda d: seen.append(d) or {"domain": d}).collect()
    h = snap["hardening"]
    assert snap["tenant"]["directory_sync"] is True
    assert [r["role"] for r in h["privileged_roles"]] == ["Global Administrator"]
    assert snap["sections"]["pim"]["status"] == "unavailable" and h["pim"] is None
    assert h["auth_methods_policy"]["methods"] == {"Sms": "enabled", "Fido2": "disabled"}
    assert h["legacy_signins"] == [{"user": "p@c.com", "client": "Authenticated SMTP", "success": 1, "failure": 1,
                                    "last_seen": "2026-11-30T00:00:00Z", "app": None}]
    assert h["app_permissions"][0]["permission"] == "Mail.Read" and h["app_permissions"][0]["own_tenant"]
    assert h["tenant_settings"]["admin_consent_workflow"] is False and h["tenant_settings"]["users_can_register_apps"]
    assert snap["ai"]["user_consent_allowed"] is False
    assert seen == ["c.com"]  # onmicrosoft.com domains skipped
    assert h["sharepoint"]["sharingCapability"] == "externalUserAndGuestSharing" and "other" not in h["sharepoint"]
