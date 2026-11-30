"""Microsoft 365 / Entra ID collector.

Produces a normalised snapshot (dict) consumed by the rules. Each section is collected
independently: if a call fails (missing permission, missing licence) the section is
marked unavailable with the reason, and collection carries on. Those gaps are reported
back to the customer as part of the findings - they are often findings in themselves.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from .. import catalog
from ..graph import GraphClient, GraphError

Snapshot = dict[str, Any]
RawSink = Callable[[str, Any], None]

USER_FIELDS = [
    "id", "userPrincipalName", "displayName", "accountEnabled", "userType", "createdDateTime",
    "assignedLicenses", "department", "jobTitle", "country", "usageLocation",
]


def _latest(*values: str | None) -> str | None:
    vals = [v for v in values if v]
    return max(vals) if vals else None


class M365Collector:
    def __init__(self, graph: GraphClient, raw_sink: RawSink | None = None, log: Callable[[str], None] = print):
        self.g = graph
        self.raw = raw_sink or (lambda name, data: None)
        self.log = log
        self.sections: dict[str, dict[str, Any]] = {}

    # -- helpers ----------------------------------------------------------------
    def _section(self, name: str, fn: Callable[[], Any], default: Any = None) -> Any:
        self.log(f"  - {name}")
        try:
            result = fn()
            self.sections[name] = {"status": "ok"}
            return result
        except GraphError as e:
            self.log(f"    ! {e.friendly}")
            self.sections[name] = {"status": "unavailable", "reason": e.friendly, "http_status": e.status}
            return default

    # -- collection -------------------------------------------------------------
    def collect(self) -> Snapshot:
        tenant = self._section("tenant", self._tenant, {})
        skus = self._section("licences", self._skus, [])
        users, sign_in_data = self._section("users", self._users, ([], False))
        if not sign_in_data and self.sections["users"]["status"] == "ok":
            self.sections["sign_in_activity"] = {
                "status": "unavailable",
                "reason": "Sign-in activity not readable (needs Entra ID P1 and AuditLog.Read.All)",
            }
        else:
            self.sections["sign_in_activity"] = {"status": self.sections["users"]["status"]}

        security = {
            "secure_score": self._section("secure_score", self._secure_score),
            "security_defaults": self._section("security_defaults", self._security_defaults),
            "ca_policies": self._section("conditional_access", self._ca_policies),
            "mfa_registration": self._section("mfa_registration", self._mfa_registration),
            "global_admins": self._section("global_admins", self._global_admins),
        }
        ai = {
            "copilot_usage": self._section("copilot_usage", self._copilot_usage),
            "user_consent_allowed": self._section("consent_policy", self._user_consent_allowed),
            "ai_apps": self._section("ai_apps", self._ai_apps, []),
        }
        return {
            "schema": 1,
            "source": "m365",
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tenant": tenant,
            "sections": self.sections,
            "skus": skus,
            "users": users,
            "sign_in_data": sign_in_data,
            "security": security,
            "ai": ai,
        }

    def _tenant(self) -> dict[str, Any]:
        org = self.g.get_all("/organization")
        self.raw("organization", org)
        o = org[0] if org else {}
        return {
            "id": o.get("id"),
            "name": o.get("displayName"),
            "country": o.get("countryLetterCode"),
            "domains": [d["name"] for d in o.get("verifiedDomains", [])],
            "default_domain": next((d["name"] for d in o.get("verifiedDomains", []) if d.get("isDefault")), None),
        }

    def _skus(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/subscribedSkus")
        self.raw("subscribedSkus", raw)
        out = []
        for s in raw:
            units = s.get("prepaidUnits", {})
            out.append({
                "sku_id": s["skuId"],
                "part_number": s["skuPartNumber"],
                "name": catalog.sku_name(s["skuPartNumber"]),
                "applies_to": s.get("appliesTo"),
                "capability_status": s.get("capabilityStatus"),
                "enabled": units.get("enabled", 0),
                "warning": units.get("warning", 0),
                "suspended": units.get("suspended", 0),
                "consumed": s.get("consumedUnits", 0),
            })
        return out

    def _users(self) -> tuple[list[dict[str, Any]], bool]:
        params = {"$select": ",".join(USER_FIELDS + ["signInActivity"]), "$top": "999"}
        try:
            raw = self.g.get_all("/users", params)
            sign_in_data = True
        except GraphError as e:
            if e.status not in (400, 403):
                raise
            self.log("    ! signInActivity not available, collecting users without it")
            raw = self.g.get_all("/users", {"$select": ",".join(USER_FIELDS), "$top": "999"})
            sign_in_data = False
        self.raw("users", raw)
        users = []
        for u in raw:
            sia = u.get("signInActivity") or {}
            users.append({
                "id": u["id"],
                "upn": u.get("userPrincipalName"),
                "display_name": u.get("displayName"),
                "enabled": bool(u.get("accountEnabled")),
                "user_type": u.get("userType") or "Member",
                "created": u.get("createdDateTime"),
                "department": u.get("department"),
                "job_title": u.get("jobTitle"),
                "country": u.get("country") or u.get("usageLocation"),
                "sku_ids": [lic["skuId"] for lic in u.get("assignedLicenses", [])],
                "last_sign_in": _latest(
                    sia.get("lastSignInDateTime"),
                    sia.get("lastNonInteractiveSignInDateTime"),
                    sia.get("lastSuccessfulSignInDateTime"),
                ) if sign_in_data else None,
            })
        return users, sign_in_data

    # -- security ---------------------------------------------------------------
    def _secure_score(self) -> dict[str, Any] | None:
        scores = self.g.get("/security/secureScores", {"$top": "1"}).get("value", [])
        self.raw("secureScores", scores)
        if not scores:
            return None
        s = scores[0]
        try:
            profiles = {p["id"]: p for p in self.g.get_all("/security/secureScoreControlProfiles")}
            self.raw("secureScoreControlProfiles", list(profiles.values()))
        except GraphError:
            profiles = {}
        gaps = []
        for c in s.get("controlScores", []):
            p = profiles.get(c.get("controlName"), {})
            max_score = p.get("maxScore")
            if max_score is None or p.get("deprecated"):
                continue
            gap = float(max_score) - float(c.get("score") or 0)
            if gap > 0:
                gaps.append({
                    "control": c.get("controlName"),
                    "title": p.get("title", c.get("controlName")),
                    "category": c.get("controlCategory") or p.get("controlCategory"),
                    "score": c.get("score"),
                    "max_score": max_score,
                    "gap": round(gap, 2),
                    "user_impact": p.get("userImpact"),
                    "implementation_cost": p.get("implementationCost"),
                })
        gaps.sort(key=lambda x: -x["gap"])
        comparatives = {a.get("basis"): a.get("averageScore") for a in s.get("averageComparativeScores", [])}
        return {
            "current": s.get("currentScore"),
            "max": s.get("maxScore"),
            "date": s.get("createdDateTime"),
            "comparatives": comparatives,
            "top_gaps": gaps[:15],
        }

    def _security_defaults(self) -> bool:
        data = self.g.get("/policies/identitySecurityDefaultsEnforcementPolicy")
        self.raw("securityDefaults", data)
        return bool(data.get("isEnabled"))

    def _ca_policies(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/identity/conditionalAccess/policies")
        self.raw("conditionalAccessPolicies", raw)
        out = []
        for p in raw:
            cond = p.get("conditions") or {}
            users = cond.get("users") or {}
            apps = cond.get("applications") or {}
            grant = p.get("grantControls") or {}
            controls = [c.lower() for c in grant.get("builtInControls") or []]
            client_types = [c.lower() for c in cond.get("clientAppTypes") or []]
            out.append({
                "name": p.get("displayName"),
                "state": p.get("state"),
                "all_users": "All" in (users.get("includeUsers") or []),
                "includes_roles": bool(users.get("includeRoles")),
                "excluded_users": len(users.get("excludeUsers") or []),
                "all_apps": "All" in (apps.get("includeApplications") or []),
                "requires_mfa": "mfa" in controls or bool(grant.get("authenticationStrength")),
                "blocks": "block" in controls,
                "legacy_clients": any(c in ("exchangeactivesync", "other") for c in client_types),
            })
        return out

    def _mfa_registration(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/reports/authenticationMethods/userRegistrationDetails")
        self.raw("userRegistrationDetails", raw)
        return [{
            "upn": r.get("userPrincipalName"),
            "user_type": r.get("userType"),
            "is_admin": bool(r.get("isAdmin")),
            "mfa_registered": bool(r.get("isMfaRegistered")),
            "mfa_capable": bool(r.get("isMfaCapable")),
            "passwordless_capable": bool(r.get("isPasswordlessCapable")),
            "methods": r.get("methodsRegistered") or [],
        } for r in raw]

    def _global_admins(self) -> list[str]:
        raw = self.g.get_all(f"/directoryRoles(roleTemplateId='{catalog.GLOBAL_ADMIN_ROLE_TEMPLATE}')/members")
        self.raw("globalAdmins", raw)
        return [m.get("userPrincipalName") or m.get("displayName") or m.get("id") for m in raw]

    # -- AI ---------------------------------------------------------------------
    def _copilot_usage(self) -> list[dict[str, Any]]:
        rows = self.g.get_report("/reports/getMicrosoft365CopilotUsageUserDetail(period='D30')", beta=True)
        self.raw("copilotUsage", rows)
        out = []
        for r in rows:
            upn = r.get("userPrincipalName") or r.get("User Principal Name")
            last = r.get("lastActivityDate") or r.get("Last Activity Date") or None
            out.append({"upn": upn, "last_activity": last or None})
        return out

    def _user_consent_allowed(self) -> bool:
        data = self.g.get("/policies/authorizationPolicy")
        policy = data["value"][0] if "value" in data else data
        self.raw("authorizationPolicy", policy)
        assigned = (policy.get("defaultUserRolePermissions") or {}).get("permissionGrantPoliciesAssigned") or []
        return any(p.startswith("ManagePermissionGrantsForSelf.") for p in assigned)

    def _ai_apps(self) -> list[dict[str, Any]]:
        sps = self.g.get_all("/servicePrincipals", {
            "$select": "id,appId,displayName,appOwnerOrganizationId,publisherName,verifiedPublisher,createdDateTime,servicePrincipalType",
            "$top": "999",
        })
        matches = []
        for sp in sps:
            if sp.get("appOwnerOrganizationId") in catalog.MICROSOFT_OWNER_TENANTS:
                continue
            keyword = catalog.match_ai_app(sp.get("displayName", ""))
            if not keyword:
                continue
            grants = self.g.get_all("/oauth2PermissionGrants", {"$filter": f"clientId eq '{sp['id']}'"})
            scopes = sorted({s for g in grants for s in (g.get("scope") or "").split() if s})
            matches.append({
                "name": sp.get("displayName"),
                "app_id": sp.get("appId"),
                "publisher": (sp.get("verifiedPublisher") or {}).get("displayName") or sp.get("publisherName"),
                "verified_publisher": bool((sp.get("verifiedPublisher") or {}).get("verifiedPublisherId")),
                "matched": keyword,
                "added": sp.get("createdDateTime"),
                "admin_consented": any(g.get("consentType") == "AllPrincipals" for g in grants),
                "consented_users": len({g.get("principalId") for g in grants if g.get("consentType") == "Principal"}),
                "scopes": scopes,
            })
        self.raw("aiApps", matches)
        return matches
