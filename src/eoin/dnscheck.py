"""Email authentication DNS checks (SPF, DKIM, DMARC) for a customer's verified domains.

Runs from the consultant's laptop using normal DNS - nothing touches the tenant.
"""

from __future__ import annotations

import re
from typing import Any


def _resolver():
    import dns.resolver  # imported lazily so the rest of the tool works without dnspython
    r = dns.resolver.Resolver()
    r.lifetime = 6.0
    return r


def _query(resolver, name: str, rtype: str) -> list[str]:
    import dns.exception
    import dns.resolver
    try:
        answer = resolver.resolve(name, rtype)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
        return []
    except dns.exception.Timeout:
        raise
    out = []
    for rr in answer:
        if rtype == "TXT":
            out.append(b"".join(rr.strings).decode("utf-8", "replace"))
        else:
            out.append(rr.to_text().rstrip("."))
    return out


def check_domain(domain: str, resolver=None) -> dict[str, Any]:
    r = resolver or _resolver()
    result: dict[str, Any] = {"domain": domain}
    try:
        ns = _query(r, domain, "NS")
        mx = _query(r, domain, "MX")
        txt = _query(r, domain, "TXT")
        dmarc = [t for t in _query(r, f"_dmarc.{domain}", "TXT") if t.lower().startswith("v=dmarc1")]
        dkim1 = _query(r, f"selector1._domainkey.{domain}", "CNAME")
        dkim2 = _query(r, f"selector2._domainkey.{domain}", "CNAME")
    except Exception as e:  # timeouts, resolver failures
        result["error"] = f"DNS lookup failed: {e.__class__.__name__}"
        return result
    spf = [t for t in txt if t.lower().startswith("v=spf1")]
    result.update({
        "ns": [n.lower() for n in ns],
        "mx": [m.split()[-1].lower() for m in mx],
        "m365_mx": any("mail.protection.outlook.com" in m.lower() for m in mx),
        "spf": spf[0] if len(spf) == 1 else (spf or None),
        "spf_records": len(spf),
        "spf_all": (re.search(r"([-~?+])all\b", spf[0]).group(1) + "all") if len(spf) == 1 and re.search(r"[-~?+]all\b", spf[0]) else None,
        "dmarc": dmarc[0] if dmarc else None,
        "dmarc_policy": (re.search(r"\bp=(\w+)", dmarc[0]).group(1).lower() if dmarc and re.search(r"\bp=(\w+)", dmarc[0]) else None),
        "dmarc_pct": int(re.search(r"\bpct=(\d+)", dmarc[0]).group(1)) if dmarc and re.search(r"\bpct=(\d+)", dmarc[0]) else 100,
        "dmarc_rua": bool(dmarc and "rua=" in dmarc[0].lower()),
        "dkim_m365": bool(dkim1 or dkim2),
    })
    return result
