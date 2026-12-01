"""Microsoft 365 / Entra ID collector.

Produces a normalised snapshot (dict) consumed by the rules. Each section is collected
independently: if a call fails (missing permission, missing licence) the section is
marked unavailable with the reason, and collection carries on. Those gaps are reported
back to the customer as part of the findings - they are often findings in themselves.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .. import catalog, dnscheck
from ..graph import GraphClient, GraphError

Snapshot = dict[str, Any]
RawSink = Callable[[str, Any], None]

USER_FIELDS = [
    "id", "userPrincipalName", "displayName", "accountEnabled", "userType", "createdDateTime",
    "assignedLicenses", "department", "jobTitle", "country", "usageLocation", "onPremisesSyncEnabled",
]
LEGACY_SIGNIN_DAYS = 7
LEGACY_SIGNIN_MAX_ROWS = 5000


def _latest(*values: str | None) -> str | None:
    vals = [v for v in values if v]
    return max(vals) if vals else None


class M365Collector:
    def __init__(self, graph: GraphClient, raw_sink: RawSink | None = None, log: Callable[[str], None] = print,
                 dns_checker: Callable[[str], dict[str, Any]] | None = None):
        self.g = graph
        self.raw = raw_sink or (lambda name, data: None)
        self.log = log
        self.dns_checker = dns_checker or dnscheck.check_domain
        self.sections: dict[str, dict[str, Any]] = {}
        self._sps: list[dict[str, Any]] | None = None
        self._authz: dict[str, Any] | None = None
        self._domains: list[str] = []
        self._tid: str | None = None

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
        tenant_settings = self._section("consent_policy", self._tenant_settings, {})
        hardening = {
            "privileged_roles": self._section("privileged_roles", self._privileged_roles),
            "pim": self._section("pim", self._pim),
            "auth_methods_policy": self._section("auth_methods_policy", self._auth_methods_policy),
            "legacy_signins": self._section("legacy_signins", self._legacy_signins),
            "app_permissions": self._section("app_permissions", self._app_permissions),
            "app_credentials": self._section("app_credentials", self._app_credentials),
            "tenant_settings": tenant_settings,
            "email_dns": self._dns_section(),
            "sharepoint": self._section("sharepoint", self._sharepoint),
            "intune_devices": self._section("intune_devices", self._intune_devices),
            "entra_devices": self._section("entra_devices", self._entra_devices),
            "risky_users": self._section("risky_users", self._risky_users),
            "incidents": self._section("incidents", self._incidents),
        }
        ai = {
            "copilot_usage": self._section("copilot_usage", self._copilot_usage),
            "user_consent_allowed": tenant_settings.get("user_consent_allowed") if tenant_settings else None,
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
            "hardening": hardening,
            "ai": ai,
        }

    def _tenant(self) -> dict[str, Any]:
        org = self.g.get_all("/organization")
        self.raw("organization", org)
        o = org[0] if org else {}
        self._domains = [d["name"] for d in o.get("verifiedDomains", [])]
        self._tid = o.get("id")
        return {
            "directory_sync": bool(o.get("onPremisesSyncEnabled")),
            "last_sync": o.get("onPremisesLastSyncDateTime"),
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
                "service_plans": sorted({p["servicePlanName"] for p in s.get("servicePlans", [])
                                         if p.get("provisioningStatus") in ("Success", "PendingActivation", None)}),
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
                "synced": bool(u.get("onPremisesSyncEnabled")),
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
            strength = grant.get("authenticationStrength") or {}
            out.append({
                "id": p.get("id"),
                "name": p.get("displayName"),
                "state": p.get("state"),
                "all_users": "All" in (users.get("includeUsers") or []),
                "includes_roles": bool(users.get("includeRoles")),
                "include_roles": users.get("includeRoles") or [],
                "excluded_users": len(users.get("excludeUsers") or []),
                "exclude_user_ids": users.get("excludeUsers") or [],
                "exclude_groups": users.get("excludeGroups") or [],
                "exclude_roles": users.get("excludeRoles") or [],
                "includes_guests": bool(users.get("includeGuestsOrExternalUsers")) or "GuestsOrExternalUsers" in (users.get("includeUsers") or []),
                "all_apps": "All" in (apps.get("includeApplications") or []),
                "requires_mfa": "mfa" in controls or bool(grant.get("authenticationStrength")),
                "blocks": "block" in controls,
                "legacy_clients": any(c in ("exchangeactivesync", "other") for c in client_types),
                "requires_compliant_device": "compliantdevice" in controls or "domainjoineddevice" in controls,
                "auth_strength": strength.get("displayName"),
                "phishing_resistant": "phishing" in (strength.get("displayName") or "").lower()
                                      or "passkey" in (strength.get("displayName") or "").lower(),
                "user_risk": cond.get("userRiskLevels") or [],
                "signin_risk": cond.get("signInRiskLevels") or [],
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
            "default_method": r.get("userPreferredMethodForSecondaryAuthentication"),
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

    def _tenant_settings(self) -> dict[str, Any]:
        data = self.g.get("/policies/authorizationPolicy")
        policy = data["value"][0] if "value" in data else data
        self.raw("authorizationPolicy", policy)
        perms = policy.get("defaultUserRolePermissions") or {}
        assigned = perms.get("permissionGrantPoliciesAssigned") or []
        try:
            admin_consent = self.g.get("/policies/adminConsentRequestPolicy")
            self.raw("adminConsentRequestPolicy", admin_consent)
            workflow = bool(admin_consent.get("isEnabled"))
        except GraphError:
            workflow = None
        return {
            "user_consent_allowed": any(p.startswith("ManagePermissionGrantsForSelf.") for p in assigned),
            "user_consent_policies": assigned,
            "admin_consent_workflow": workflow,
            "users_can_register_apps": perms.get("allowedToCreateApps"),
            "users_can_create_tenants": perms.get("allowedToCreateTenants"),
            "users_can_create_security_groups": perms.get("allowedToCreateSecurityGroups"),
            "allow_invites_from": policy.get("allowInvitesFrom"),
            "guest_role": catalog.GUEST_ROLE.get(policy.get("guestUserRoleId"), policy.get("guestUserRoleId")),
            "email_verified_join": policy.get("allowEmailVerifiedUsersToJoinOrganization"),
        }

    def _service_principals(self) -> list[dict[str, Any]]:
        if self._sps is None:
            self._sps = self.g.get_all("/servicePrincipals", {
                "$select": "id,appId,displayName,appOwnerOrganizationId,publisherName,verifiedPublisher,"
                           "createdDateTime,servicePrincipalType,accountEnabled",
                "$top": "999",
            })
        return self._sps

    def _ai_apps(self) -> list[dict[str, Any]]:
        sps = self._service_principals()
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

    # -- hardening: identity ------------------------------------------------------
    def _privileged_roles(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/roleManagement/directory/roleAssignments", {"$expand": "principal"})
        self.raw("roleAssignments", raw)
        out = []
        for a in raw:
            role = catalog.PRIVILEGED_ROLES.get(a.get("roleDefinitionId"))
            if not role:
                continue
            p = a.get("principal") or {}
            ptype = (p.get("@odata.type") or "").rsplit(".", 1)[-1] or "unknown"
            out.append({
                "role": role, "role_id": a.get("roleDefinitionId"), "scope": a.get("directoryScopeId"),
                "principal_id": a.get("principalId"), "principal_type": ptype,
                "principal": p.get("userPrincipalName") or p.get("displayName") or a.get("principalId"),
                "assignment": "active",
            })
        return out

    def _pim(self) -> dict[str, Any]:
        eligible = self.g.get_all("/roleManagement/directory/roleEligibilitySchedules")
        active = self.g.get_all("/roleManagement/directory/roleAssignmentScheduleInstances")
        self.raw("roleEligibilitySchedules", eligible)
        self.raw("roleAssignmentScheduleInstances", active)
        return {
            "eligible": [{"principal_id": e.get("principalId"), "role_id": e.get("roleDefinitionId"),
                          "role": catalog.PRIVILEGED_ROLES.get(e.get("roleDefinitionId")),
                          "end": (e.get("scheduleInfo") or {}).get("expiration", {}).get("endDateTime")}
                         for e in eligible if e.get("roleDefinitionId") in catalog.PRIVILEGED_ROLES],
            "activated": [{"principal_id": a.get("principalId"), "role_id": a.get("roleDefinitionId")}
                          for a in active if a.get("assignmentType") == "Activated"],
        }

    def _auth_methods_policy(self) -> dict[str, Any]:
        data = self.g.get("/policies/authenticationMethodsPolicy")
        self.raw("authenticationMethodsPolicy", data)
        campaign = ((data.get("registrationEnforcement") or {}).get("authenticationMethodsRegistrationCampaign") or {})
        return {
            "methods": {c.get("id"): c.get("state") for c in data.get("authenticationMethodConfigurations", [])},
            "registration_campaign": campaign.get("state"),
            "migration_state": data.get("policyMigrationState"),
        }

    def _legacy_signins(self) -> list[dict[str, Any]]:
        since = (datetime.now(timezone.utc) - timedelta(days=LEGACY_SIGNIN_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        apps = " or ".join(f"clientAppUsed eq '{a}'" for a in catalog.LEGACY_CLIENT_APPS)
        params = {"$filter": f"createdDateTime ge {since} and ({apps})", "$top": "999",
                  "$select": "userPrincipalName,clientAppUsed,status,createdDateTime,appDisplayName,ipAddress"}
        summary: dict[tuple[str, str], dict[str, Any]] = {}
        for n, row in enumerate(self.g.iter_all("/auditLogs/signIns", params)):
            if n >= LEGACY_SIGNIN_MAX_ROWS:
                break
            key = (row.get("userPrincipalName") or "?", row.get("clientAppUsed") or "?")
            ok = (row.get("status") or {}).get("errorCode") == 0
            s = summary.setdefault(key, {"user": key[0], "client": key[1], "success": 0, "failure": 0,
                                         "last_seen": None, "app": row.get("appDisplayName")})
            s["success" if ok else "failure"] += 1
            s["last_seen"] = max(filter(None, [s["last_seen"], row.get("createdDateTime")]))
        rows = sorted(summary.values(), key=lambda r: (-r["success"], -r["failure"]))
        self.raw("legacySignins", rows)
        return rows

    # -- hardening: applications --------------------------------------------------
    def _app_permissions(self) -> list[dict[str, Any]]:
        sps = {sp["id"]: sp for sp in self._service_principals()}
        out = []
        for resource_app in (catalog.GRAPH_APP_ID, catalog.EXCHANGE_APP_ID):
            try:
                resource = self.g.get(f"/servicePrincipals(appId='{resource_app}')", {"$select": "id,displayName,appRoles"})
            except GraphError as e:
                if e.status == 404:
                    continue
                raise
            roles = {r["id"]: r.get("value") for r in resource.get("appRoles", [])}
            for a in self.g.get_all(f"/servicePrincipals/{resource['id']}/appRoleAssignedTo"):
                client = sps.get(a.get("principalId"), {})
                out.append({
                    "app": a.get("principalDisplayName"), "client_id": a.get("principalId"),
                    "app_id": client.get("appId"), "resource": resource.get("displayName"),
                    "permission": roles.get(a.get("appRoleId"), a.get("appRoleId")),
                    "granted": a.get("createdDateTime"),
                    "first_party": client.get("appOwnerOrganizationId") in catalog.MICROSOFT_OWNER_TENANTS,
                    "own_tenant": bool(self._tid) and client.get("appOwnerOrganizationId") == self._tid,
                    "publisher": (client.get("verifiedPublisher") or {}).get("displayName") or client.get("publisherName"),
                    "enabled": client.get("accountEnabled", True),
                })
        self.raw("appPermissions", out)
        return out

    def _app_credentials(self) -> list[dict[str, Any]]:
        apps = self.g.get_all("/applications", {
            "$select": "id,appId,displayName,createdDateTime,passwordCredentials,keyCredentials", "$top": "999"})
        self.raw("applications", [{k: v for k, v in a.items() if k != "keyCredentials"} for a in apps])
        out = []
        for a in apps:
            for kind, creds in (("secret", a.get("passwordCredentials") or []), ("certificate", a.get("keyCredentials") or [])):
                for c in creds:
                    out.append({"app": a.get("displayName"), "app_id": a.get("appId"), "type": kind,
                                "name": c.get("displayName"), "start": c.get("startDateTime"), "end": c.get("endDateTime")})
        return out

    # -- hardening: collaboration, devices, detection -----------------------------
    def _dns_section(self) -> list[dict[str, Any]] | None:
        domains = [d for d in self._domains if not d.lower().endswith(".onmicrosoft.com")]
        self.log("  - email_dns")
        if not domains:
            self.sections["email_dns"] = {"status": "unavailable", "reason": "No custom domains found"}
            return None
        try:
            results = [self.dns_checker(d) for d in domains]
        except ImportError:
            self.sections["email_dns"] = {"status": "unavailable", "reason": "dnspython not installed"}
            return None
        self.raw("emailDns", results)
        self.sections["email_dns"] = {"status": "ok"}
        return results

    def _sharepoint(self) -> dict[str, Any]:
        data = self.g.get("/admin/sharepoint/settings")
        self.raw("sharepointSettings", data)
        keys = ("sharingCapability", "sharingDomainRestrictionMode", "isResharingByExternalUsersEnabled",
                "isLegacyAuthProtocolsEnabled", "isUnmanagedSyncAppForTenantRestricted",
                "isRequireAcceptingUserToMatchInvitedUserEnabled", "sharingAllowedDomainList", "sharingBlockedDomainList")
        return {k: data.get(k) for k in keys}

    def _intune_devices(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/deviceManagement/managedDevices", {"$select": (
            "id,deviceName,operatingSystem,osVersion,complianceState,isEncrypted,lastSyncDateTime,"
            "managedDeviceOwnerType,userPrincipalName"), "$top": "999"})
        self.raw("managedDevices", raw)
        return [{"name": d.get("deviceName"), "os": d.get("operatingSystem"), "os_version": d.get("osVersion"),
                 "compliance": d.get("complianceState"), "encrypted": d.get("isEncrypted"),
                 "last_sync": d.get("lastSyncDateTime"), "ownership": d.get("managedDeviceOwnerType"),
                 "user": d.get("userPrincipalName")} for d in raw]

    def _entra_devices(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/devices", {"$select": (
            "id,displayName,operatingSystem,approximateLastSignInDateTime,trustType,isCompliant,isManaged,accountEnabled"),
            "$top": "999"})
        self.raw("devices", raw)
        return [{"name": d.get("displayName"), "os": d.get("operatingSystem"),
                 "last_sign_in": d.get("approximateLastSignInDateTime"), "trust": d.get("trustType"),
                 "compliant": d.get("isCompliant"), "managed": d.get("isManaged"), "enabled": d.get("accountEnabled")}
                for d in raw]

    def _risky_users(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/identityProtection/riskyUsers", {"$filter": "riskState eq 'atRisk'"})
        self.raw("riskyUsers", raw)
        return [{"user": r.get("userPrincipalName"), "level": r.get("riskLevel"), "state": r.get("riskState"),
                 "updated": r.get("riskLastUpdatedDateTime")} for r in raw]

    def _incidents(self) -> list[dict[str, Any]]:
        raw = self.g.get_all("/security/incidents", {"$filter": "status eq 'active'", "$top": "50"})
        self.raw("incidents", raw)
        return [{"title": i.get("displayName"), "severity": i.get("severity"), "created": i.get("createdDateTime"),
                 "assigned_to": i.get("assignedTo"), "classification": i.get("classification")} for i in raw]
