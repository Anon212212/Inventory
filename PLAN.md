# EOIN build plan

Goal: one tool a presales architect runs at a customer to understand the **E**nvironment, **O**bjectives,
**I**ssues and **N**ext steps, qualify the opportunity, and produce a prioritised roadmap tied to engagement
opportunities.

## Architecture

```
Collectors ──► Normalised snapshot ──► Rules ──► Findings ──► Roadmap + reports
(M365, Azure,   (per engagement,        (per      (severity,    (Now/Next/Later,
 AD, vCenter,    JSON, raw kept for      area)     saving,       Excel, Markdown,
 network)        audit)                            opportunity)  later Word/PPT)
```

Design rules:
- **Read-only, always.** No writes to customer systems.
- **Degrade, don't fail.** A missing permission or licence becomes a data-gap finding.
- **Customer data stays local** in a per-engagement folder (git-ignored), easy to hand over or delete.
- **Rules are small pure functions** over the snapshot, so they're easy to add and test.

## Phases

### Phase 0: Foundations ✅
CLI (`estate`), engagement folders, Graph client (paging, throttling), device-code and app-only auth,
findings model, roadmap, Excel + Markdown reports, synthetic demo data, tests.

### Phase 1: Microsoft 365 / Entra ID ✅ (first cut)
- Licensing: unassigned, disabled-but-licensed, inactive/never signed in, overlaps, expiring subs
- Security: Secure Score + top actions, MFA enforcement, legacy auth, MFA registration, admins without MFA,
  Global Admin count, CA hygiene
- AI: Copilot adoption, Copilot-eligible users + readiness, third-party AI apps and their data scopes,
  user consent policy

**Next steps for Phase 1:**
- [ ] Test against a real tenant (dev tenant first) and tune the rules
- [ ] Workload usage (Exchange/Teams/OneDrive/SharePoint active-user reports): "E3 users who only use email → F3/E1"
- [x] Intune device inventory: compliance, encryption, stale devices
- [x] Guest hygiene (inactive guests, invitation settings)
- [x] Tenant hardening scorecard (20 checks): privileged roles, PIM, break-glass, auth methods / SMS retirement,
      CA design, legacy sign-ins, app permissions & credentials, SharePoint sharing, email DNS, devices, audit,
      risky users, incidents, licensed-but-unused capabilities
- [ ] PowerShell evidence pack for the checks Graph can't see: a read-only script the customer (or you) runs that
      exports Exchange (outbound spam auto-forwarding, forwarding mailboxes, inbox rules, MDO preset policies,
      unified audit log), Teams (external/guest/anonymous meeting access) and Purview (labels, DLP) settings to
      JSON, then `estate import` folds it into the checklist
- [ ] Guests with access to sensitive sites / Teams; cross-tenant access settings
- [ ] Copilot readiness depth: SharePoint oversharing ("Everyone except external users"), sensitivity label
      coverage, Purview DLP policies
- [ ] Defender for Cloud Apps discovered cloud apps (browser-based shadow AI), where licensed
- [x] SPF/DKIM/DMARC on verified domains
- [ ] Exchange: mailbox sizes, forwarding rules to external domains (via the PowerShell evidence pack)
- [ ] Load full SKU name list from Microsoft's published CSV

### Phase 2: Azure ✅ (first cut)
`eoin azure collect`: Resource Graph inventory, Advisor, Defender for Cloud (score, recommendations, plans),
Cost Management (spend by service per month), Azure Backup coverage, AI services + model deployments.
- Cost: Advisor waste, reservations vs savings plans (max, not sum), orphaned resources (deduped against Advisor),
  stopped-not-deallocated VMs, deallocated VMs, Hybrid Benefit
- Security: Defender score, missing Defender plans, internet-exposed management ports, storage hygiene
- Resilience/lifecycle: VMs without backup, EOL operating systems, retired services
- AI: exposed / key-auth AI services, AI footprint and models

**Next steps for Phase 2:**
- [ ] Test against a real subscription (start with a dev/test subscription)
- [ ] Azure Policy compliance summary; management group / landing zone structure review
- [ ] Tagging coverage (owner / cost centre / environment) and cost allocation readiness
- [ ] SQL (PaaS + SQL on VMs): public access, Entra-only auth, AHB for SQL, TDE
- [ ] Key Vault hygiene (expiring secrets/certs, purge protection)
- [ ] Networking: hub-spoke detection, VNets without DDoS/firewall, private endpoint coverage
- [ ] Azure OpenAI token usage & cost per deployment (Azure Monitor metrics)
- [ ] VM utilisation from Azure Monitor where Advisor has no data
- [ ] Arc-enabled servers (bridges into on-prem inventory)

### EOIN qualification ✅ (first cut)
- Questionnaire organised into E / O / I / N tabs; N captures decision makers, stakeholders, timeline, budget,
  procurement, alternatives and agreed actions
- `eoin qualify` scorecard with the questions still to ask; internal brief kept out of client outputs
- Deck structured into E / O / I / N sections

### Client workshop & presentation ✅ (first cut)
- Discovery questionnaire (Excel) prefilled from detection; import feeds findings and the deck
- Issue log -> roadmap; firewall support, single ISP, renewals and provider satisfaction findings
- Client PowerPoint with native charts, speaker notes and optional company template

**Next steps:**
- [ ] Try the deck with your company template and adjust layouts/colours
- [ ] Optional ISP detection from sign-in IPs (needs an IP-to-ASN lookup; consider privacy before sending IPs out)
- [ ] Costed proposal slide (map opportunities to your service catalogue and day rates)
- [ ] Before/after comparison when the review is re-run

### Phase 3: On-prem
A collector run from a laptop/VM inside the customer network.
1. Active Directory (LDAP): computers + OS versions (end-of-life servers), stale accounts, privileged groups,
   password policy
2. vCenter / Hyper-V: VMs, hosts, sizing, version/support status (or import RVTools exports)
3. WinRM / SSH: installed software, patch level
4. Network discovery (nmap/SNMP) last: requires written authorisation; can trip IDS
Also import existing exports: RVTools, Azure Migrate, Lansweeper.

### Phase 4: Roadmap intelligence
- Effort/impact scoring and dependencies (e.g. MFA registration before enforcement)
- Map findings to your company's service catalogue and pricing
- LLM-written executive narrative from the findings
- Branded Word/PowerPoint output
- Compare engagements over time (re-run quarterly and show progress)

## Open questions
- Report template / branding (Word, PowerPoint?)
- Service catalogue to map opportunities to
- Whether colleagues will use it (packaging: pipx / single exe / hosted)
