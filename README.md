# EOIN

**Environment · Objectives · Issues · Next steps**: a presales discovery and client qualification tool.
It inventories a customer's estate, captures their objectives and issues in a workshop, qualifies the
opportunity and produces a prioritised **Now / Next / Later roadmap**, a client presentation and an internal
qualification brief.

| | Letter | The question | Where the answer comes from |
|---|---|---|---|
| **E** | Environment | What infrastructure / cloud setup do they currently have? | Automated M365 + Azure discovery, DNS lookups, workshop (servers, devices, providers, sites, ISPs, firewalls, DNS) |
| **O** | Objectives | What business outcome are they trying to achieve? | Workshop: outcome, priorities, why now, success measures, cost of inaction |
| **I** | Issues | What technical bottlenecks or compliance risks exist? | Automated findings (licensing, security, hardening, Azure, AI) + workshop challenges, compliance and issue log |
| **N** | Next steps | Who are the decision makers and what is the timeline? | Workshop: decision makers, stakeholders, timeline, budget, procurement, alternatives, agreed actions |

**Covered today:** Microsoft 365 / Entra ID, Azure, and the client workshop. **Coming:** on-prem (AD, vCenter,
network), see [PLAN.md](PLAN.md).

## What it checks

| Area | Checks |
|---|---|
| **Licensing** | Unassigned paid licences · disabled accounts holding licences · licensed users inactive 90+ days or never signed in · duplicate/overlapping licences (e.g. EMS on top of M365 E3) · expiring subscriptions |
| **Security** | Secure Score + top improvement actions · MFA enforced for all users (Security Defaults / Conditional Access) · legacy auth blocked · MFA registration coverage · admins without MFA · Global Admin count · report-only/disabled CA policies |
| **Tenant hardening** | A 20-check first-pass scorecard (identity, privileged access, apps, collaboration, data, incident readiness): every privileged role, standing access vs PIM, break-glass accounts, SMS/voice MFA ahead of Microsoft's Feb 2027 retirement, phishing-resistant admin MFA, Conditional Access design gaps, legacy sign-ins actually happening, high-risk app permissions and secrets, guest hygiene, SPF/DKIM/DMARC (live DNS), SharePoint sharing, Intune/Entra device posture, audit retention, risky users, unowned Defender incidents, paid-for security features not deployed. Checks that need Exchange/Teams/Purview PowerShell are listed with the cmdlets to run |
| **AI** | Copilot licence adoption (idle licences) · Copilot-eligible users & readiness blockers · third-party AI apps connected via Entra ID (ChatGPT, Otter, Fireflies...) and what data they can read · whether users can consent to apps |
| **Azure cost** | Advisor right-size/idle savings · reservation vs savings plan opportunity (not double counted) · orphaned disks, public IPs, empty App Service plans, unused load balancers · VMs stopped but still billing · Azure Hybrid Benefit not applied · 3-month spend by service |
| **Azure security** | Defender for Cloud secure score + top recommendations · workloads with no Defender plan · RDP/SSH/DB ports open to the internet · storage accounts with anonymous access / HTTP / old TLS |
| **Azure resilience & lifecycle** | VMs with no Azure Backup · end-of-life OS (Windows Server 2012/2016, CentOS 7, Ubuntu 18.04/20.04, RHEL 7...) · retired services (Basic IPs/load balancers, unmanaged disks, classic) |
| **Azure AI** | Azure OpenAI / AI Services / AI Foundry / AI Search inventory and model deployments · public network access and API-key auth |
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
eoin demo
```

Builds a synthetic customer (M365 + Azure + workshop answers) under `engagements/demo-customer/` and writes an Excel workbook and Markdown
summary to `engagements/demo-customer/reports/`.

## Run against a real tenant

```bash
eoin new "Customer Name" --currency EUR
eoin m365 collect "Customer Name" --tenant customer.onmicrosoft.com
eoin analyze "Customer Name"
eoin report "Customer Name"
```

`collect` prints a device-code prompt (`https://microsoft.com/devicelogin` + code). The **customer's admin**
signs in on their own device; you never handle their password. A Global Administrator (or Privileged Role
Admin) has to consent the first time; after that a **Global Reader** account is enough to run it.

By default it uses Microsoft's public *Microsoft Graph Command Line Tools* app. If the customer blocks that
app, register your own multi-tenant app with the delegated permissions below and pass `--client-id`.
For unattended runs, use `--app-only --client-id <id>` with the secret in `EOIN_CLIENT_SECRET` (application
permissions, admin consent).

**Permissions (all read-only):** `Organization.Read.All`, `User.Read.All`, `Directory.Read.All`,
`AuditLog.Read.All`, `Reports.Read.All`, `Policy.Read.All`, `SecurityEvents.Read.All`,
`RoleManagement.Read.Directory`, `Application.Read.All`, `SharePointTenantSettings.Read.All`,
`DeviceManagementManagedDevices.Read.All`, `IdentityRiskyUser.Read.All`, `SecurityIncident.Read.All`

The signed-in account needs a matching role for some of these (Global Reader covers nearly all of them, and
the SharePoint settings need Global Reader or SharePoint Admin). PIM and risky-user data need Entra ID P2.
SPF/DKIM/DMARC checks use ordinary DNS lookups from your laptop.

**Notes:**
- Sign-in activity (for inactive users) needs Entra ID P1 in the tenant. Without it, that check is skipped and listed as a data gap.
- If usage reports show hashed names, ask the customer to turn off *Settings → Org settings → Reports → Display concealed user, group and site names* in the M365 admin centre for the duration.
- Copilot usage comes from the Graph **beta** reports endpoint.
- Every roadmap item shows the licence it depends on and whether the customer has it, plus blank Owner / Target date / Status columns to fill in with the customer.

## Run against Azure

```bash
eoin azure collect "Customer Name" --tenant customer.onmicrosoft.com
eoin analyze "Customer Name"
eoin report "Customer Name"
```

Uses a device-code sign-in with the public Azure CLI client. The signed-in account needs **Reader** on the
subscriptions; Reader on the root management group is easiest, since it covers every subscription. Narrow
the scope with `--subscription <id or name>` (repeatable), and change the cost history with `--cost-months 6`.

- Uses Azure Resource Graph, so it's fast even on large estates, plus Advisor, Defender for Cloud and Cost Management. Read-only.
- **CSP customers** usually can't see cost data in their own tenant. That shows up as a data gap; get spend from the partner instead.
- `analyze` and `report` combine whatever has been collected (M365, Azure or both) into one roadmap.
- App-only: `--app-only --client-id <id>` with `EOIN_CLIENT_SECRET` set; the app's service principal needs Reader.

## Qualification (internal)

```bash
eoin qualify "Customer Name"
```

This scores each letter (Qualified ≥80%, Partially qualified ≥50%, otherwise Gaps to close) and prints the
questions still to ask, for example: no decision maker identified, no compelling event, no agreed next action
with an owner and date. It writes `reports/INTERNAL-<customer>-qualification.md` with the stakeholder map,
commercial notes (budget, procurement, alternatives) and agreed actions.

**The N section is internal.** Budget, competition and stakeholder stance never go into the client deck or
its speaker notes; the deck only shows agreed actions and key dates. A test enforces this.

## Client workshop and presentation

The automated discovery tells you what is configured. The workshop tells you what matters to the client.

```bash
eoin config "Customer Name" --industry legal --company "Your Company" --brand 0B5394
eoin questionnaire "Customer Name"          # creates engagements/<customer>/questionnaire.xlsx
# ... fill it in with the client ...
eoin import-questionnaire "Customer Name"
eoin report "Customer Name"                 # workbook + summary + PowerPoint
```

**Questionnaire tabs** (colour-coded by letter):
- **E:** Environment (sector, staff, sites, key systems, IT delivery, servers, cloud, devices, telephony),
  What works, Providers (contract end, satisfaction 1–5), Sites & network (ISP, bandwidth, backup link,
  firewall make/model/firmware/support expiry, who manages it), DNS & domains
- **O:** Objectives (outcome, priorities, why now, success measures, cost of inaction, growth, AI ambitions)
- **I:** Issues (bottlenecks, compliance, incidents, insurance, EDR, backup/restore tests, DR, monitoring,
  remote access, AI use), Challenges, Industry talking points, Issue log
- **N (internal):** Next steps (decision makers, influencers, timeline, budget, approval cycle, procurement,
  alternatives, agreed next step), Stakeholders (influence and stance), Actions (owner and due date)

Grey italic text is prefilled from the discovery for the client to confirm: DNS host from NS records, email
filtering from MX records, third-party senders from SPF, Azure presence and user counts.

**What the answers feed into:**
- Each open issue in the issue log becomes a roadmap item (impact sets the severity, priority sets the phase).
- Expired or expiring firewall support, sites with a single internet connection, contracts renewing within six
  months and providers rated 1–2 become findings.

**The PowerPoint** (`reports/<customer>-presentation-<date>.pptx`) covers:
- Title and an EOIN agenda, with a divider slide for each letter
- **E:** environment at a glance; providers, connectivity and DNS
- **O:** objectives and priorities; industry context
- **I:** what we heard; key findings (native, editable chart); top risks; savings; hardening scorecard;
  AI readiness; issue log
- **N:** roadmap (now / next / later); how we can help; agreed next steps and key dates
- Appendix (sources and data gaps)

Each slide has speaker notes with the detail. Pass `--template your-company.pptx` (or set it with
`eoin config`) to use your own master slides and fonts. Without workshop data, the "what we heard" slides
show prompts to fill in, so the deck also works as a pre-workshop agenda.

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
  raw/azure/*.json     raw Azure responses
  m365.json            normalised M365 snapshot
  azure.json           normalised Azure snapshot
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
