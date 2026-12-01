"""Industry talking points used to seed the discovery conversation and the 'industry context' slide.

These are prompts for the consultant to validate with the client, not research claims - edit freely.
Every industry also gets the COMMON set.
"""

from __future__ import annotations

COMMON = [
    "Ransomware and business email compromise remain the most disruptive incidents for organisations of all sizes",
    "Cyber insurers increasingly require MFA, EDR, tested backups and privileged access controls before renewal",
    "Pressure to adopt AI (Copilot, ChatGPT) safely - staff are already using it, often without guardrails",
    "Hybrid working: secure access from anywhere without VPN pain",
    "Licensing cost growth and price rises versus getting value from what is already owned",
]

INDUSTRIES: dict[str, dict] = {
    "financial": {
        "label": "Financial services",
        "challenges": [
            "Operational resilience regulation (e.g. DORA in the EU): ICT risk management, incident reporting, third-party oversight",
            "Payment and invoice fraud via impersonation of executives and suppliers",
            "Strict record-keeping, retention and audit evidence for regulators",
            "Due diligence on cloud and AI providers as critical third parties",
        ],
    },
    "legal": {
        "label": "Legal & professional services",
        "challenges": [
            "Client confidentiality and privilege - data loss is reputational as well as regulatory",
            "Business email compromise targeting client funds and conveyancing transactions",
            "Clients and panels demanding security questionnaires and certifications (ISO 27001, Cyber Essentials)",
            "Secure external collaboration with clients and counsel; document management modernisation",
            "Using generative AI for drafting and research without exposing client data",
        ],
    },
    "healthcare": {
        "label": "Healthcare & life sciences",
        "challenges": [
            "Protecting special-category patient data under GDPR / health-data regulation",
            "Legacy clinical systems and medical devices that can't be patched easily",
            "24x7 availability - downtime directly affects patient care",
            "Shared workstations and frontline staff identity (fast, secure sign-in)",
        ],
    },
    "manufacturing": {
        "label": "Manufacturing & engineering",
        "challenges": [
            "Converging IT and OT networks - ransomware that stops production lines",
            "Legacy operating systems running plant equipment",
            "Protecting intellectual property and designs (CAD, R&D) shared with suppliers",
            "Connectivity and resilience across plants and remote sites",
            "Supply-chain security requirements from larger customers (NIS2 flows down the chain)",
        ],
    },
    "retail": {
        "label": "Retail & hospitality",
        "challenges": [
            "Card data security (PCI DSS v4.0) across stores and e-commerce",
            "Seasonal peaks and a large frontline workforce with high turnover",
            "Store connectivity, Wi-Fi and point-of-sale resilience",
            "Customer data, loyalty platforms and marketing consent",
        ],
    },
    "public": {
        "label": "Public sector",
        "challenges": [
            "NIS2 / national cyber requirements and public accountability for incidents",
            "Budget constraints and long procurement cycles",
            "Legacy line-of-business systems and technical debt",
            "Data sovereignty and Freedom of Information / records management",
        ],
    },
    "education": {
        "label": "Education",
        "challenges": [
            "Large, transient user populations (students) with mixed devices",
            "Safeguarding, filtering and protecting minors' data",
            "Tight budgets and dependence on education licensing",
            "Academic use of AI and assessment integrity",
        ],
    },
    "construction": {
        "label": "Construction & property",
        "challenges": [
            "Connectivity and secure access at temporary sites",
            "Large drawings and model files shared with many external parties",
            "Payment-diversion fraud on subcontractor and supplier invoices",
            "Field workforce on mobile devices",
        ],
    },
    "charity": {
        "label": "Charity & not-for-profit",
        "challenges": [
            "Making the most of nonprofit licensing grants and donated software",
            "Volunteer and short-term staff identity management",
            "Donor data protection and fundraising regulation",
            "Limited IT resource - reliance on a single person or partner",
        ],
    },
    "technology": {
        "label": "Technology & software",
        "challenges": [
            "Protecting source code, CI/CD pipelines and cloud secrets",
            "Customer security due diligence and SOC 2 / ISO 27001 evidence",
            "Rapid growth: onboarding/offboarding at scale, SaaS sprawl",
            "Shipping AI features responsibly (EU AI Act, data use)",
        ],
    },
}


def resolve(industry: str | None) -> tuple[str, list[str]]:
    """Return (label, challenges) for a key or free-text industry name."""
    if not industry:
        return "Your industry", list(COMMON)
    key = industry.strip().lower()
    for k, v in INDUSTRIES.items():
        if key == k or key in v["label"].lower() or k in key:
            return v["label"], v["challenges"] + COMMON
    return industry.strip(), list(COMMON)
