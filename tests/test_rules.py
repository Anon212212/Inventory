from datetime import datetime, timezone

from estate import catalog
from estate.demo import build_snapshot
from estate.rules import Context, run_rules

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)


def snap(**over):
    base = {
        "collected_at": "2026-11-30T00:00:00Z",
        "sections": {},
        "skus": [
            {"sku_id": "e3", "part_number": "SPE_E3", "name": "M365 E3", "capability_status": "Enabled",
             "enabled": 10, "warning": 0, "suspended": 0, "consumed": 4},
            {"sku_id": "ems", "part_number": "EMS", "name": "EMS E3", "capability_status": "Enabled",
             "enabled": 2, "warning": 0, "suspended": 0, "consumed": 2},
            {"sku_id": "free", "part_number": "FLOW_FREE", "name": "Flow free", "capability_status": "Enabled",
             "enabled": 10000, "warning": 0, "suspended": 0, "consumed": 3},
        ],
        "users": [],
        "sign_in_data": True,
        "security": {},
        "ai": {},
    }
    base.update(over)
    return base


def user(upn, skus, enabled=True, last="2026-11-25T00:00:00Z", created="2024-01-01T00:00:00Z", user_type="Member"):
    return {"id": upn, "upn": upn, "display_name": upn, "enabled": enabled, "user_type": user_type,
            "created": created, "sku_ids": skus, "last_sign_in": last}


def run(s):
    return {f.id: f for f in run_rules(Context(s, dict(catalog.LIST_PRICES_USD), "USD", NOW))}


def test_unassigned_ignores_free_skus():
    f = run(snap())["LIC-001"]
    assert f.affected == 6
    assert f.monthly_saving == 6 * 36.0


def test_disabled_inactive_never_and_overlap():
    s = snap(users=[
        user("active@x", ["e3"]),
        user("leaver@x", ["e3"], enabled=False),
        user("idle@x", ["e3"], last="2026-06-01T00:00:00Z"),
        user("never@x", ["e3"], last=None),
        user("newbie@x", ["e3"], last=None, created="2026-11-25T00:00:00Z"),
        user("dup@x", ["e3", "ems", "free"]),
    ])
    f = run(s)
    assert [i["user"] for i in f["LIC-002"].items] == ["leaver@x"]
    assert {i["user"] for i in f["LIC-003"].items} == {"idle@x", "never@x"}
    assert f["LIC-004"].items[0]["user"] == "dup@x"
    assert f["LIC-004"].monthly_saving == catalog.LIST_PRICES_USD["EMS"]


def test_inactive_rule_skipped_without_sign_in_data():
    s = snap(sign_in_data=False, users=[user("idle@x", ["e3"], last=None)])
    assert "LIC-003" not in run(s)


def test_mfa_enforced_by_security_defaults_suppresses_findings():
    s = snap(sections={"security_defaults": {"status": "ok"}, "conditional_access": {"status": "ok"}},
             security={"security_defaults": True, "ca_policies": []})
    f = run(s)
    assert "SEC-002" not in f and "SEC-003" not in f
    assert f["SEC-007"].severity == "low"


def test_mfa_not_enforced_when_policy_report_only():
    pol = {"name": "MFA all", "state": "enabledForReportingButNotEnforced", "all_users": True, "all_apps": True,
           "requires_mfa": True, "blocks": False, "legacy_clients": False, "excluded_users": 0, "includes_roles": False}
    s = snap(sections={"conditional_access": {"status": "ok"}, "security_defaults": {"status": "ok"}},
             security={"security_defaults": False, "ca_policies": [pol]})
    f = run(s)
    assert f["SEC-002"].severity == "critical"
    assert "SEC-003" in f


def test_admin_without_mfa_is_critical():
    s = snap(users=[user("admin@x", ["e3"]), user("u@x", ["e3"])],
             security={"mfa_registration": [
                 {"upn": "admin@x", "is_admin": True, "mfa_registered": False, "methods": []},
                 {"upn": "u@x", "is_admin": False, "mfa_registered": True, "methods": ["fido2"]}]})
    f = run(s)
    assert f["SEC-004"].affected == 1
    assert f["SEC-005"].affected == 1


def test_shadow_ai_flags_data_scopes():
    s = snap(ai={"ai_apps": [{"name": "Notetaker", "consented_users": 3, "admin_consented": False,
                              "scopes": ["Mail.Read", "User.Read"], "publisher": None, "verified_publisher": False}],
                 "user_consent_allowed": True})
    f = run(s)
    assert f["AI-003"].severity == "high"
    assert f["AI-004"].severity == "high"


def test_copilot_concealed_usage_becomes_data_gap():
    s = snap(skus=snap()["skus"] + [{"sku_id": "cp", "part_number": "Microsoft_365_Copilot", "name": "Copilot",
                                      "capability_status": "Enabled", "enabled": 1, "warning": 0, "suspended": 0,
                                      "consumed": 1}],
             users=[user("a@x", ["e3", "cp"])],
             ai={"copilot_usage": [{"upn": "0123456789ABCDEF0123456789ABCDEF", "last_activity": None}]})
    f = run(s)
    assert "AI-001" not in f
    assert any("concealed" in i["reason"] for i in f["GAP-001"].items)


def test_ai_app_matching():
    assert catalog.match_ai_app("ChatGPT Enterprise") == "chatgpt"
    assert catalog.match_ai_app("Otter.ai") in ("otter", "otter.ai")
    assert catalog.match_ai_app("Salesforce") is None
    assert catalog.match_ai_app("Poetry Club") is None


def test_demo_snapshot_produces_full_spread():
    f = run(build_snapshot())
    assert {"LIC-001", "LIC-002", "LIC-003", "LIC-004", "SEC-002", "SEC-004", "AI-001", "AI-003"} <= f.keys()
