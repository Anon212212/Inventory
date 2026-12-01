"""`estate` command line."""

from __future__ import annotations

import sys

from pathlib import Path

import click

from . import __version__, pipeline
from .engagement import Engagement, engagements_root


def _summary(eng: Engagement, findings) -> None:
    from .roadmap import Roadmap
    from .rules.util import money
    rm = Roadmap(findings)
    click.echo(f"\n{len(findings)} findings for {eng.customer}:")
    for f in findings:
        colour = {"critical": "red", "high": "yellow", "medium": "cyan"}.get(f.severity)
        saving = f"  ~{money(f.monthly_saving, eng.currency)}/mo" if f.monthly_saving else ""
        click.echo("  " + click.style(f"[{f.severity:8}]", fg=colour) + f" {f.horizon:5} {f.id:8} {f.title}{saving}")
    click.echo(f"\nIndicative savings: {money(rm.monthly_saving, eng.currency)}/month "
               f"({money(rm.annual_saving, eng.currency)}/year)")


@click.group()
@click.version_option(__version__)
def main() -> None:
    """EOIN - Environment, Objectives, Issues, Next steps.

    Presales discovery and client qualification: inventory the customer's estate, capture their objectives
    and issues in a workshop, qualify the opportunity and present a roadmap.

    Engagement folders live in ./engagements (override with EOIN_HOME).
    """


@main.command()
@click.argument("customer")
@click.option("--currency", default="USD", show_default=True, help="Currency label for savings (prices are USD list "
              "by default - add prices.json to the engagement to use customer pricing).")
@click.option("--industry", help="Industry/sector, e.g. legal, financial, manufacturing, healthcare, retail.")
def new(customer: str, currency: str, industry: str | None) -> None:
    """Create an engagement folder for CUSTOMER."""
    eng = Engagement.create(customer, currency=currency.upper(), industry=industry)
    click.echo(f"Created {eng.path}")


@main.command("list")
def list_cmd() -> None:
    """List engagements."""
    root = engagements_root()
    if not root.exists():
        click.echo(f"No engagements yet in {root}")
        return
    for p in sorted(root.iterdir()):
        if (p / "engagement.json").exists():
            eng = Engagement(p)
            status = ", ".join(src for src in ("m365", "azure") if eng.has(f"{src}.json")) or "empty"
            click.echo(f"{p.name:30} {eng.customer:30} {status}")


@main.group()
def m365() -> None:
    """Microsoft 365 / Entra ID discovery."""


@m365.command("collect")
@click.argument("engagement")
@click.option("--tenant", required=True, help="Customer tenant ID or domain (e.g. contoso.onmicrosoft.com).")
@click.option("--client-id", help="Your app registration's client ID (default: Microsoft Graph Command Line Tools).")
@click.option("--app-only", is_flag=True, help="Use client credentials (secret in EOIN_CLIENT_SECRET) instead of "
              "interactive device-code sign-in.")
def m365_collect(engagement: str, tenant: str, client_id: str | None, app_only: bool) -> None:
    """Collect licensing, security and AI data from a tenant (read-only)."""
    from .auth import client_credentials_provider, device_code_provider
    from .collectors.m365 import M365Collector
    from .graph import GraphClient

    eng = Engagement.open(engagement)
    if app_only:
        if not client_id:
            raise click.UsageError("--app-only needs --client-id")
        token = client_credentials_provider(tenant, client_id)
    else:
        token = device_code_provider(tenant, client_id, echo=lambda m: click.secho(m, fg="green", bold=True))
    collector = M365Collector(GraphClient(token), raw_sink=lambda name, data: eng.write_json(f"raw/m365/{name}.json", data),
                              log=click.echo)
    click.echo(f"Collecting from {tenant} ...")
    snapshot = collector.collect()
    eng.write_json("m365.json", snapshot)
    gaps = [k for k, v in snapshot["sections"].items() if v["status"] != "ok"]
    click.echo(f"Saved snapshot: {len(snapshot['users'])} users, {len(snapshot['skus'])} subscriptions"
               + (f"; unavailable: {', '.join(gaps)}" if gaps else ""))


@main.group()
def azure() -> None:
    """Azure discovery (Resource Graph, Advisor, Defender for Cloud, Cost Management)."""


@azure.command("collect")
@click.argument("engagement")
@click.option("--tenant", required=True, help="Customer tenant ID or domain.")
@click.option("--subscription", "subscriptions", multiple=True,
              help="Limit to these subscription IDs/names (repeatable). Default: every subscription you can read.")
@click.option("--cost-months", default=3, show_default=True, help="Full months of cost history to pull.")
@click.option("--client-id", help="Your app registration's client ID (default: Azure CLI public client).")
@click.option("--app-only", is_flag=True, help="Use client credentials (secret in EOIN_CLIENT_SECRET); the app needs "
              "Reader on the subscriptions.")
def azure_collect(engagement: str, tenant: str, subscriptions: tuple[str, ...], cost_months: int,
                  client_id: str | None, app_only: bool) -> None:
    """Collect Azure inventory, cost, security and AI data (read-only, needs Reader)."""
    from .auth import ARM_RESOURCE, azure_device_code_provider, client_credentials_provider
    from .collectors.azure import AzureCollector
    from .graph import ArmClient

    eng = Engagement.open(engagement)
    if app_only:
        if not client_id:
            raise click.UsageError("--app-only needs --client-id")
        token = client_credentials_provider(tenant, client_id, resource=ARM_RESOURCE)
    else:
        token = azure_device_code_provider(tenant, client_id, echo=lambda m: click.secho(m, fg="green", bold=True))
    collector = AzureCollector(ArmClient(token), raw_sink=lambda n, d: eng.write_json(f"raw/azure/{n}.json", d),
                               log=click.echo, subscriptions=list(subscriptions), cost_months=cost_months)
    click.echo(f"Collecting Azure from {tenant} ...")
    snapshot = collector.collect()
    eng.write_json("azure.json", snapshot)
    gaps = [k for k, v in snapshot["sections"].items() if v["status"] != "ok"]
    click.echo(f"Saved snapshot: {len(snapshot['subscriptions'])} subscriptions, {len(snapshot['vms'])} VMs"
               + (f"; unavailable: {', '.join(gaps)}" if gaps else ""))


@main.command()
@click.argument("engagement")
@click.option("--inactive-days", default=90, show_default=True, help="Days without sign-in to count as inactive.")
def analyze(engagement: str, inactive_days: int) -> None:
    """Run the rules over all collected data (M365 and/or Azure)."""
    eng = Engagement.open(engagement)
    findings = pipeline.analyze(eng, inactive_days=inactive_days)
    _summary(eng, findings)


@main.command()
@click.argument("engagement")
@click.option("--industry", help="Industry/sector (seeds questionnaire talking points and the industry slide).")
@click.option("--company", help="Your company name, shown on the presentation.")
@click.option("--brand", help="Brand colour for the presentation, hex e.g. 0B5394.")
@click.option("--template", type=click.Path(exists=True, dir_okay=False), help="Company PowerPoint template (.pptx).")
@click.option("--currency", help="Currency label for savings.")
def config(engagement: str, industry, company, brand, template, currency) -> None:
    """Set engagement details used by the questionnaire and presentation."""
    eng = Engagement.open(engagement)
    meta = eng.update_meta(industry=industry, company=company, brand=brand.lstrip("#") if brand else None,
                           template=str(Path(template).resolve()) if template else None,
                           currency=currency.upper() if currency else None)
    for k in ("customer", "industry", "company", "brand", "template", "currency"):
        if meta.get(k):
            click.echo(f"{k:10} {meta[k]}")


@main.command()
@click.argument("engagement")
@click.option("--force", is_flag=True, help="Overwrite an existing questionnaire.xlsx.")
def questionnaire(engagement: str, force: bool) -> None:
    """Create the EOIN workshop questionnaire (E/O/I/N tabs, prefilled with detected data)."""
    from . import questionnaire as q
    eng = Engagement.open(engagement)
    path = eng.path / "questionnaire.xlsx"
    if path.exists() and not force:
        raise click.ClickException(f"{path} already exists (use --force to overwrite - answers would be lost)")
    snaps = {src: eng.read_json(f"{src}.json") for src in pipeline.SOURCES if eng.has(f"{src}.json")}
    q.build(path, eng.customer, snaps, eng.meta)
    click.echo(f"Questionnaire: {path}\nFill it in during the workshop, then run: eoin import-questionnaire \"{engagement}\"")


@main.command("import-questionnaire")
@click.argument("engagement")
@click.argument("path", required=False, type=click.Path(exists=True, dir_okay=False))
def import_questionnaire(engagement: str, path: str | None) -> None:
    """Import a completed questionnaire (default: the engagement's questionnaire.xlsx)."""
    from . import questionnaire as q
    eng = Engagement.open(engagement)
    src = Path(path) if path else eng.path / "questionnaire.xlsx"
    if not src.exists():
        raise click.ClickException(f"No questionnaire at {src}. Create one with: eoin questionnaire \"{engagement}\"")
    disc = q.load(src)
    eng.write_json("discovery.json", disc)
    industry = disc["industry"].get("label")
    if industry and industry != "Other":
        eng.update_meta(industry=industry)
    click.echo(f"Imported: {len(disc['working_well'])} working well, {len(disc['challenges'])} challenges, "
               f"{len(disc['issues'])} issues, {len(disc['providers'])} providers, {len(disc['sites'])} sites, "
               f"{sum(1 for v in disc['answers'].values() if v)} answers")


@main.command()
@click.argument("engagement")
@click.option("--company", help="Your company name for the presentation (or set with `eoin config`).")
@click.option("--brand", help="Brand colour hex for the presentation, e.g. 0B5394.")
@click.option("--template", type=click.Path(exists=True, dir_okay=False), help="Company PowerPoint template (.pptx).")
def report(engagement: str, company: str | None, brand: str | None, template: str | None) -> None:
    """Build the Excel workbook, Markdown summary and client PowerPoint."""
    eng = Engagement.open(engagement)
    pipeline.analyze(eng)
    xlsx, md, pptx = pipeline.report(eng, company=company, brand=brand.lstrip("#") if brand else None,
                                     template=Path(template) if template else None)
    click.echo(f"Workbook:      {xlsx}\nSummary:       {md}\nPresentation:  {pptx}\n"
               f"Qualification: {eng.reports_dir / ('INTERNAL-' + eng.path.name + '-qualification.md')} (internal - not for the client)")


@main.command()
@click.argument("engagement")
def qualify(engagement: str) -> None:
    """Score the EOIN qualification checklist and list the questions still to ask (internal)."""
    eng = Engagement.open(engagement)
    if eng.has("m365.json") or eng.has("azure.json") or eng.has("discovery.json"):
        pipeline.analyze(eng)
    sc, path = pipeline.qualify(eng, snaps={src: eng.read_json(f"{src}.json") for src in pipeline.SOURCES
                                            if eng.has(f"{src}.json")})
    colour = lambda v: "green" if v >= 80 else "yellow" if v >= 50 else "red"  # noqa: E731
    from .qualification import LETTERS
    click.echo(f"\nEOIN qualification - {eng.customer}  (INTERNAL)\n")
    for k, (name, question) in LETTERS.items():
        v = sc.score(k)
        click.echo(click.style(f"  {k}  {name:12} {v:3d}%  {sc.status(v)}", fg=colour(v), bold=True))
        for c in sc.letter(k):
            if not c.met:
                click.echo(f"       - ask: {c.ask}")
    v = sc.score()
    click.echo(click.style(f"\n  Overall {v}% - {sc.status(v)}", fg=colour(v), bold=True))
    click.echo(f"\nBrief: {path}")


@main.command()
@click.option("--name", default="Demo Customer", show_default=True)
def demo(name: str) -> None:
    """Generate a synthetic engagement end-to-end (no tenant needed)."""
    from .demo import build_azure_snapshot, build_snapshot
    try:
        eng = Engagement.create(name, currency="USD")
    except FileExistsError:
        eng = Engagement.open(name)
    from . import questionnaire as q
    from .demo import build_discovery
    eng.update_meta(industry="Legal & professional services", company="Your Company")
    eng.write_json("m365.json", build_snapshot())
    eng.write_json("azure.json", build_azure_snapshot())
    snaps = {"m365": eng.read_json("m365.json"), "azure": eng.read_json("azure.json")}
    q.build(eng.path / "questionnaire.xlsx", eng.customer, snaps, eng.meta)
    eng.write_json("discovery.json", build_discovery())
    findings = pipeline.analyze(eng)
    _summary(eng, findings)
    xlsx, md, pptx = pipeline.report(eng)
    click.echo(f"\nWorkbook:      {xlsx}\nSummary:       {md}\nPresentation:  {pptx}"
               f"\nQualification: {eng.reports_dir / ('INTERNAL-' + eng.path.name + '-qualification.md')} (internal)"
               f"\nQuestionnaire: {eng.path / 'questionnaire.xlsx'} (blank, prefilled - demo answers are in discovery.json)")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
