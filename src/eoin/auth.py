"""Authentication to Microsoft Graph.

Two modes:

* Delegated / device code (default) - a customer admin signs in on their own device
  during the workshop. Uses the public "Microsoft Graph Command Line Tools" client
  unless you pass your own app registration. Nothing is installed in the tenant
  beyond consent to that app. Tokens are kept in memory only.

* App-only (client credentials) - the customer grants admin consent to your
  multi-tenant app registration; the secret is read from EOIN_CLIENT_SECRET.

For Azure the device-code flow uses the public Azure CLI client and asks for Azure
Resource Manager access; the signed-in user needs Reader on the subscriptions (or a
management group above them).
"""

from __future__ import annotations

import os
from typing import Callable

import msal

GRAPH_CLI_CLIENT_ID = "14d82eec-204b-4c2f-b7e8-296a70dab67e"
AZURE_CLI_CLIENT_ID = "04b07795-8ddb-461a-bbee-02f9e1bf7b46"  # public Azure CLI client, supports ARM device code

GRAPH_RESOURCE = "https://graph.microsoft.com"
ARM_RESOURCE = "https://management.azure.com"
ARM_SCOPES = [f"{ARM_RESOURCE}/user_impersonation"]

# Read-only delegated scopes needed by the M365 collector.
DELEGATED_SCOPES = [
    "Organization.Read.All",
    "User.Read.All",
    "Directory.Read.All",
    "AuditLog.Read.All",
    "Reports.Read.All",
    "Policy.Read.All",
    "SecurityEvents.Read.All",
    "RoleManagement.Read.Directory",
    "Application.Read.All",
    "SharePointTenantSettings.Read.All",
    "DeviceManagementManagedDevices.Read.All",
    "IdentityRiskyUser.Read.All",
    "SecurityIncident.Read.All",
]

TokenProvider = Callable[[], str]


class AuthError(RuntimeError):
    pass


def device_code_provider(tenant: str, client_id: str | None = None, echo: Callable[[str], None] = print,
                         scopes: list[str] | None = None) -> TokenProvider:
    """Device-code sign-in. Defaults to Graph read scopes; pass ARM_SCOPES (with the Azure CLI client) for Azure."""
    app = msal.PublicClientApplication(
        client_id or GRAPH_CLI_CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{tenant}",
    )
    scopes = scopes or [f"{GRAPH_RESOURCE}/{s}" for s in DELEGATED_SCOPES]

    def get_token() -> str:
        accounts = app.get_accounts()
        if accounts:
            result = app.acquire_token_silent(scopes, account=accounts[0])
            if result and "access_token" in result:
                return result["access_token"]
        flow = app.initiate_device_flow(scopes=scopes)
        if "user_code" not in flow:
            raise AuthError(f"Could not start device code sign-in: {flow.get('error_description', flow)}")
        echo(flow["message"])
        result = app.acquire_token_by_device_flow(flow)
        if "access_token" not in result:
            raise AuthError(f"Sign-in failed: {result.get('error_description', result.get('error'))}")
        return result["access_token"]

    return get_token


def azure_device_code_provider(tenant: str, client_id: str | None = None,
                               echo: Callable[[str], None] = print) -> TokenProvider:
    return device_code_provider(tenant, client_id or AZURE_CLI_CLIENT_ID, echo, scopes=ARM_SCOPES)


def client_credentials_provider(tenant: str, client_id: str, secret: str | None = None,
                                resource: str = GRAPH_RESOURCE) -> TokenProvider:
    secret = secret or os.environ.get("EOIN_CLIENT_SECRET") or os.environ.get("ESTATE_CLIENT_SECRET")
    if not secret:
        raise AuthError("App-only mode needs a client secret in EOIN_CLIENT_SECRET")
    app = msal.ConfidentialClientApplication(
        client_id,
        authority=f"https://login.microsoftonline.com/{tenant}",
        client_credential=secret,
    )

    def get_token() -> str:
        result = app.acquire_token_for_client(scopes=[f"{resource}/.default"])
        if "access_token" not in result:
            raise AuthError(f"Token request failed: {result.get('error_description', result.get('error'))}")
        return result["access_token"]

    return get_token
