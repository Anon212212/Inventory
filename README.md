# Estate Discovery

A presales tool that inventories a customer's estate and turns what it finds into a prioritised
**Now / Next / Later roadmap** with indicative savings and engagement opportunities.

**Today (Phase 1):** Microsoft 365 / Entra ID: licensing, security posture and AI usage.
**Coming:** Azure, on-prem (AD, vCenter, network), see [PLAN.md](PLAN.md).

## What it checks

| Area | Checks |
|---|---|
| **Licensing** | Unassigned paid licences · disabled accounts holding licences · licensed users inactive 90+ days or never signed in · duplicate/overlapping licences (e.g. EMS on top of M365 E3) · expiring subscriptions |
| **Security** | Secure Score + top improvement actions · MFA enforced for all users (Security Defaults / Conditional Access) · legacy auth blocked · MFA registration coverage · admins without MFA · Global Admin count · report-only/disabled CA policies |
| **AI** | Copilot licence adoption (idle licences) · Copilot-eligible users & readiness blockers · third-party AI apps connected via Entra ID (ChatGPT, Otter, Fireflies...) and what data they can read · whether users can consent to apps |
| **Data gaps** | Anything that could not be collected (missing permission/licence) is reported, never silently skipped |

Everything is **read-only**: the tool only issues Graph `GET` requests.

## Install (laptop)

Requires Python 3.10+.

```bash
git clone <this repo> && cd Inventory
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

## Try it without a tenant

```bash
estate demo
```

Builds a synthetic customer under `engagements/demo-customer/` and writes an Excel workbook and Markdown
summary to `engagements/demo-customer/reports/`.

## Run against a real tenant

```bash
estate new "Customer Name" --currency EUR
estate m365 collect "Customer Name" --tenant customer.onmicrosoft.com
estate analyze "Customer Name"
estate report "Customer Name"
```

`collect` prints a device-code prompt (`https://microsoft.com/devicelogin` + code). The **customer's admin**
signs in on their own device; you never handle their password. A Global Administrator (or Privileged Role
Admin) has to consent the first time; after that a **Global Reader** account is enough to run it.

By default it uses Microsoft's public *Microsoft Graph Command Line Tools* app. If the customer blocks that
app, register your own multi-tenant app with the delegated permissions below and pass `--client-id`.
For unattended runs, use `--app-only --client-id <id>` with the secret in `ESTATE_CLIENT_SECRET` (application
permissions, admin consent).

**Permissions (all read-only):** `Organization.Read.All`, `User.Read.All`, `Directory.Read.All`,
`AuditLog.Read.All`, `Reports.Read.All`, `Policy.Read.All`, `SecurityEvents.Read.All`

**Notes:**
- Sign-in activity (for inactive users) needs Entra ID P1 in the tenant. Without it, that check is skipped and listed as a data gap.
- If usage reports show hashed names, ask the customer to turn off *Settings → Org settings → Reports → Display concealed user, group and site names* in the M365 admin centre for the duration.
- Copilot usage comes from the Graph **beta** reports endpoint.

## Customer pricing

Savings use indicative USD list prices (`src/estate/catalog.py`). Drop a `prices.json` into the engagement
folder to use the customer's real prices:

```json
{ "SPE_E3": 33.75, "SPE_E5": 54.75, "Microsoft_365_Copilot": 28.10 }
```

## Engagement folder

```
engagements/<customer>/
  engagement.json      customer, currency
  prices.json          optional price overrides
  raw/m365/*.json      raw Graph responses (audit trail / re-analysis)
  m365.json            normalised snapshot
  findings.json        rule output
  reports/             .xlsx workbook + .md summary
```

`engagements/` is git-ignored. It holds customer data, so handle it under your data-protection policy and
delete it when the engagement ends.

## Development

```bash
pip install -e '.[dev]'
pytest
```

Rules live in `src/estate/rules/` (one module per area). Each rule takes the snapshot and returns `Finding`s,
so adding a check is one function plus a test.
