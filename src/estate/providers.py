"""Recognise third-party providers from public DNS: DNS hosting (NS), email filtering (MX) and
services that send mail as the customer (SPF includes). Used to prefill the discovery questionnaire."""

from __future__ import annotations

DNS_HOSTS: dict[str, str] = {
    "cloudflare.com": "Cloudflare", "azure-dns": "Azure DNS", "awsdns": "AWS Route 53",
    "domaincontrol.com": "GoDaddy", "registrar-servers.com": "Namecheap", "googledomains.com": "Google Domains",
    "ns-cloud": "Google Cloud DNS", "nsone.net": "NS1", "ultradns": "UltraDNS", "dnsmadeeasy.com": "DNS Made Easy",
    "akam.net": "Akamai", "dynect.net": "Oracle Dyn", "digitalocean.com": "DigitalOcean", "ovh.net": "OVHcloud",
    "blacknight.com": "Blacknight", "register365.com": "Register365", "hosting365": "Register365",
    "letshost.ie": "LetsHost", "123-reg.co.uk": "123 Reg", "ui-dns": "IONOS", "ionos": "IONOS", "gandi.net": "Gandi",
    "hover.com": "Hover", "wixdns.net": "Wix", "squarespacedns.com": "Squarespace", "fasthosts.net": "Fasthosts",
    "heartinternet.uk": "Heart Internet", "names.co.uk": "Namesco", "tsohost.com": "TSO Host",
    "worldnic.com": "Network Solutions", "hostgator.com": "HostGator", "bluehost.com": "Bluehost",
    "siteground.net": "SiteGround", "markmonitor.com": "MarkMonitor", "csc.com": "CSC", "easydns": "easyDNS",
    "dnsimple.com": "DNSimple", "he.net": "Hurricane Electric", "netlify": "Netlify", "vercel-dns.com": "Vercel",
}

MAIL_FILTERS: dict[str, str] = {
    "mail.protection.outlook.com": "Microsoft 365 (Exchange Online Protection)", "mimecast": "Mimecast",
    "ppe-hosted.com": "Proofpoint Essentials", "pphosted.com": "Proofpoint", "barracudanetworks.com": "Barracuda",
    "google.com": "Google Workspace", "googlemail.com": "Google Workspace", "messagelabs.com": "Symantec / Broadcom Email Security",
    "sophos.com": "Sophos Email", "trendmicro": "Trend Micro Email Security", "mailcontrol.com": "Forcepoint",
    "iphmx.com": "Cisco Secure Email", "hornetsecurity.com": "Hornetsecurity", "antispameurope.com": "Hornetsecurity",
    "spamtitan.com": "SpamTitan", "libraesva": "Libraesva", "mailguard": "MailGuard", "zoho": "Zoho Mail",
    "secureserver.net": "GoDaddy Email", "checkpoint": "Check Point Harmony Email", "avanan": "Check Point Harmony Email",
}

MAIL_SENDERS: dict[str, str] = {
    "spf.protection.outlook.com": "Microsoft 365", "_spf.google.com": "Google Workspace", "sendgrid.net": "SendGrid",
    "mailchimp": "Mailchimp", "mandrillapp.com": "Mailchimp Transactional", "mcsv.net": "Mailchimp",
    "salesforce.com": "Salesforce", "exacttarget.com": "Salesforce Marketing Cloud", "zendesk.com": "Zendesk",
    "hubspotemail.net": "HubSpot", "hubspot": "HubSpot", "mailgun.org": "Mailgun", "amazonses.com": "Amazon SES",
    "freshdesk.com": "Freshdesk", "freshworks": "Freshworks", "mimecast": "Mimecast", "pphosted.com": "Proofpoint",
    "zoho": "Zoho", "sparkpostmail.com": "SparkPost", "mtasv.net": "Postmark", "constantcontact.com": "Constant Contact",
    "cmail": "Campaign Monitor", "service-now.com": "ServiceNow", "atlassian.net": "Atlassian", "docusign": "DocuSign",
    "mailjet.com": "Mailjet", "sendinblue.com": "Brevo", "brevo": "Brevo", "intuit.com": "Intuit / QuickBooks",
    "xero.com": "Xero", "sage.com": "Sage", "smtp2go": "SMTP2GO", "messagebird": "MessageBird",
}


def _match(value: str, table: dict[str, str]) -> str | None:
    v = (value or "").lower()
    for pattern, name in table.items():
        if pattern in v:
            return name
    return None


def dns_host(ns_records: list[str]) -> str | None:
    names = {_match(ns, DNS_HOSTS) for ns in ns_records or []} - {None}
    if names:
        return " / ".join(sorted(names))
    if ns_records:
        # Unknown provider: show the parent domain of the first name server, e.g. "ns1.acme-isp.ie" -> "acme-isp.ie"
        parts = ns_records[0].rstrip(".").split(".")
        return ".".join(parts[-2:]) if len(parts) >= 2 else ns_records[0]
    return None


def mail_filter(mx_records: list[str]) -> str | None:
    names = {_match(mx, MAIL_FILTERS) for mx in mx_records or []} - {None}
    if names:
        return " / ".join(sorted(names))
    return mx_records[0] if mx_records else None


def mail_senders(spf: str | None) -> list[str]:
    if not spf or not isinstance(spf, str):
        return []
    found = []
    for token in spf.split():
        if token.lower().startswith(("include:", "redirect=")):
            name = _match(token, MAIL_SENDERS)
            if name and name not in found:
                found.append(name)
    return found


def detected_from_snapshot(m365: dict | None) -> dict[str, list[dict]]:
    """Per-domain provider detection from the collected email DNS data."""
    rows = []
    for d in ((m365 or {}).get("hardening") or {}).get("email_dns") or []:
        if d.get("error"):
            continue
        rows.append({
            "domain": d["domain"],
            "dns_host": dns_host(d.get("ns") or []),
            "mail_filter": mail_filter(d.get("mx") or []),
            "senders": mail_senders(d.get("spf") if isinstance(d.get("spf"), str) else None),
        })
    return {"domains": rows}
