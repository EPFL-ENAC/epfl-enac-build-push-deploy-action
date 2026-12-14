"""The questions. The only module that needs questionary and rich."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import questionary
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from . import gitlab
from .cli import config_from, next_steps, plan, resolve_refs
from .core import ACTION_URL, BRANCHES, MAX_CONTEXTS, NAME, REGISTRIES, WIKI, Found, check, diff, status, write

RED = "#e2001a"  # EPFL red
STYLE = questionary.Style([("qmark", f"fg:{RED} bold"), ("pointer", f"fg:{RED} bold"), ("highlighted", "bold"), ("selected", f"fg:{RED}")])
REGISTRY_LABELS = {
    "harbor-public": "Harbor, public on the EPFL network (the default for a new app)",
    "harbor-private": "Harbor, private (the cluster then needs a pull secret)",
    "ghcr": "ghcr.io, on GitHub",
}


def run_interactive(args: argparse.Namespace, root: Path, found: Found) -> int:
    console = Console()

    def ask(question):
        answer = question.ask()
        if answer is None:  # Ctrl-C
            console.print("[dim]Stopped. Nothing was written.[/dim]")
            raise SystemExit(130)
        return answer

    def name(label):
        return lambda v: bool(re.fullmatch(NAME, v)) or f"{label}: letters, digits, '.', '_' and '-' only"

    console.print(Panel.fit(
        "[bold]ENAC-IT deploy setup[/bold]\nFrom a push to a running pod: build, scan, push, deploy.\n"
        f"[dim]{ACTION_URL}/blob/main/docs/setup.md[/dim]", border_style=RED))

    table = Table(title="What this repository holds", title_justify="left", show_header=False, box=None, padding=(0, 2))
    table.add_row("Repository", f"{found.owner or '?'}/{found.repo}" + (f"  ({found.forge})" if found.forge else ""))
    table.add_row("Dockerfiles", ", ".join(found.contexts) or "[yellow]none[/yellow]")
    table.add_row("Helm chart", f"{found.chart_path} ({found.chart_name})" if found.chart_path else "none")
    table.add_row("Git LFS", ("ENAC-IT's server" if found.enac_lfs else "the store of the forge") if found.lfs else "no")
    table.add_row("Submodules", "yes" if found.submodules else "no")
    table.add_row("Dependencies", ", ".join(f"{e} {d}" for e, d in found.ecosystems) or "none")
    console.print(table)
    console.print()

    if not found.contexts and not found.chart_path:
        console.print("[red]No Dockerfile and no Helm chart.[/red] Add a Dockerfile, then run this again.")
        return 2

    cfg = config_from(args, found)
    if not cfg.forge:
        cfg.forge = ask(questionary.select("Where does the pipeline run?", style=STYLE, choices=[
            questionary.Choice("GitLab (gitlab.epfl.ch), the default for a new repository", "gitlab"),
            questionary.Choice("GitHub Actions", "github")]))

    wanted = ["deploy"]
    if cfg.forge == "github":
        choices = [questionary.Choice("deploy.yml: build, scan, push and deploy on every push", "deploy", checked=not args.no_deploy)]
        if cfg.contexts:
            choices.append(questionary.Choice("registry-scan.yml: weekly scan of the deployed images, as code scanning alerts", "scan", checked=not args.no_scan))
        choices.append(questionary.Choice("dependabot.yml: weekly pull requests for dependency updates", "dependabot", checked=not args.no_dependabot))
        wanted = ask(questionary.checkbox("What do you want to set up?", choices=choices, style=STYLE,
                                          validate=lambda a: bool(a) or "Pick one with the space bar"))
        args.no_deploy, args.no_scan, args.no_dependabot = ("deploy" not in wanted, "scan" not in wanted, "dependabot" not in wanted)

    if wanted == ["dependabot"]:
        cfg.org = cfg.org or "unused"
    else:
        cfg.org = ask(questionary.text("Org folder of your overlay (for example epfl-luts):", default=cfg.org, validate=name("org"), style=STYLE))
        cfg.repo = ask(questionary.text("App folder of your overlay, usually the repository name:", default=cfg.repo, validate=name("app"), style=STYLE))
        if len(cfg.contexts) > 1:
            cfg.contexts = ask(questionary.checkbox(
                "Which directories become an image?", style=STYLE,
                choices=[questionary.Choice(c, checked=True) for c in cfg.contexts],
                validate=lambda a: 0 < len(a) <= MAX_CONTEXTS or f"Pick 1 to {MAX_CONTEXTS}"))

    if "deploy" in wanted:
        if cfg.forge == "gitlab":
            cfg.main_to_prod = ask(questionary.select("Which refs deploy?", style=STYLE, choices=[
                questionary.Choice("dev, test and stage branches, and a tag v1.2.3 for prod", False),
                questionary.Choice("main only, straight to prod (one environment, no release tag)", True)],
                default=None))
        if not cfg.main_to_prod:
            cfg.branches = ask(questionary.checkbox(
                "Which branches deploy? A tag v1.2.3 always deploys prod.", style=STYLE,
                choices=[questionary.Choice(f"{b}  (overlay {b})", b, checked=b in cfg.branches) for b in BRANCHES],
                validate=lambda a: bool(a) or "Pick one with the space bar"))
        if cfg.forge == "gitlab" and cfg.contexts:
            cfg.registry = ask(questionary.select("Where do the images go?", style=STYLE, default=cfg.registry,
                                                  choices=[questionary.Choice(REGISTRY_LABELS[k], k) for k in REGISTRIES]))
        if found.lfs and not args.no_lfs:
            cfg.lfs = ask(questionary.confirm("Does the image need the Git LFS files at build time?", default=True, style=STYLE))
            cfg.enac_lfs = cfg.lfs and found.enac_lfs
        if found.submodules and cfg.forge == "github":
            cfg.submodules = ask(questionary.confirm("Does the build need the submodules?", default=True, style=STYLE))
        cfg.ignore_unfixed = cfg.forge == "github" and "scan" in wanted and ask(questionary.confirm(
            "Let a deploy pass on a finding that has no fix yet? The weekly scan still reports it.",
            default=cfg.ignore_unfixed, style=STYLE))

    problems = check(cfg)
    if problems:
        for problem in problems:
            console.print(f"[red]{problem}[/red]")
        return 2

    with console.status("Looking for the newest release..."):
        resolve_refs(cfg)
    files = plan(cfg, args)
    to_write: dict[Path, str] = {}
    for path, content in files.items():
        state = status(root, path, content)
        console.print()
        if state == "same":
            console.print(f"[dim]{path}: already up to date[/dim]")
        elif state == "new":
            console.print(Panel(Syntax(content, "yaml", theme="ansi_dark", background_color="default"),
                                title=f"{path}  [green]new[/green]", title_align="left", border_style="dim"))
            to_write[path] = content
        else:
            console.print(Panel(Syntax(diff(root, path, content), "diff", theme="ansi_dark", background_color="default"),
                                title=f"{path}  [yellow]exists, would change[/yellow]", title_align="left", border_style="yellow"))
            if path == gitlab.CI:
                console.print(f"[yellow]To keep the jobs of your file, say no and add the `include` block by hand: {WIKI}[/yellow]")
            if not args.dry_run and ask(questionary.confirm(f"Overwrite {path}?", default=False, style=STYLE)):
                to_write[path] = content

    console.print()
    if args.dry_run:
        console.print("[dim]--dry-run: nothing was written.[/dim]")
        return 0
    if not to_write:
        console.print("Nothing to write.")
        return 0
    if not ask(questionary.confirm(f"Write {len(to_write)} file{'s' if len(to_write) > 1 else ''}?", default=True, style=STYLE)):
        console.print("[dim]Nothing was written.[/dim]")
        return 0
    for path, content in to_write.items():
        write(root, path, content)
        console.print(f"[green]written[/green]  {path}")

    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(next_steps(cfg, files), 1))
    console.print()
    console.print(Panel(steps, title="Next", title_align="left", border_style=RED))
    return 0
