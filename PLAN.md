# Build plan

Goal: one tool a presales architect runs at a customer to discover their estate (cloud + on-prem) and
produce a prioritised roadmap tied to engagement opportunities.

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
- [ ] Intune device inventory: OS versions, compliance, unmanaged devices
- [ ] Guest sprawl (inactive guests, guests with access to sensitive sites)
- [ ] Copilot readiness depth: SharePoint oversharing ("Everyone except external users"), sensitivity label
      coverage, Purview DLP policies
- [ ] Defender for Cloud Apps discovered cloud apps (browser-based shadow AI), where licensed
- [ ] Exchange: mailbox sizes, forwarding rules to external domains, DMARC/SPF/DKIM on verified domains
- [ ] Load full SKU name list from Microsoft's published CSV

### Phase 2: Azure
Azure Resource Graph inventory across subscriptions, Advisor recommendations, 3–6 months of Cost Management data,
Defender for Cloud secure score, Azure Policy compliance.
Findings: orphaned resources (disks, IPs, NICs), oversized/idle VMs, reservation/savings plan coverage,
outdated SKUs, backup/DR gaps, public endpoints, Azure OpenAI / AI Foundry usage and governance.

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
