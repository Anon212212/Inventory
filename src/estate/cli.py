"""`estate` command line."""

from __future__ import annotations

import sys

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
    """Presales estate discovery: inventory a customer estate and build a roadmap.

    Engagement folders live in ./engagements (override with ESTATE_HOME).
    """


@main.command()
@click.argument("customer")
@click.option("--currency", default="USD", show_default=True, help="Currency label for savings (prices are USD list "
              "by default - add prices.json to the engagement to use customer pricing).")
def new(customer: str, currency: str) -> None:
    """Create an engagement folder for CUSTOMER."""
    eng = Engagement.create(customer, currency=currency.upper())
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
@click.option("--app-only", is_flag=True, help="Use client credentials (secret in ESTATE_CLIENT_SECRET) instead of "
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
@click.option("--app-only", is_flag=True, help="Use client credentials (secret in ESTATE_CLIENT_SECRET); the app needs "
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
def report(engagement: str) -> None:
    """Build the Excel workbook and Markdown summary."""
    eng = Engagement.open(engagement)
    if not eng.has("findings.json"):
        pipeline.analyze(eng)
    xlsx, md = pipeline.report(eng)
    click.echo(f"Workbook: {xlsx}\nSummary:  {md}")


@main.command()
@click.option("--name", default="Demo Customer", show_default=True)
def demo(name: str) -> None:
    """Generate a synthetic engagement end-to-end (no tenant needed)."""
    from .demo import build_azure_snapshot, build_snapshot
    try:
        eng = Engagement.create(name, currency="USD")
    except FileExistsError:
        eng = Engagement.open(name)
    eng.write_json("m365.json", build_snapshot())
    eng.write_json("azure.json", build_azure_snapshot())
    findings = pipeline.analyze(eng)
    _summary(eng, findings)
    xlsx, md = pipeline.report(eng)
    click.echo(f"\nWorkbook: {xlsx}\nSummary:  {md}")


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
