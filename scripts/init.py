#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["questionary>=2,<3", "rich>=13"]
# ///
"""Set up the ENAC-IT deploy workflows in a repository.

Reads the repository, asks a few questions, and writes up to three files:

  .github/workflows/deploy.yml         build, scan, push, deploy
  .github/workflows/registry-scan.yml  weekly Trivy scan of the deployed images
  .github/dependabot.yml               weekly dependency updates

Run it from the root of your repository:

  uv run https://raw.githubusercontent.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/v5.1.0/scripts/init.py

Without prompts (CI, or to script it): --yes --org <org>. See --help.

Everything above main() uses the standard library only, so the tests run with
plain python3. questionary and rich are imported by the interactive part.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Bumped with the other pins by the release commit.
REF = "@v5.1.0"
ACTION = "EPFL-ENAC/epfl-enac-build-push-deploy-action"
DOCS = f"https://github.com/{ACTION}"
BRANCHES = ["dev", "test", "stage"]
MAX_CONTEXTS = 9
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build", "target", "__pycache__"}
# file name -> Dependabot package-ecosystem, in order of preference per directory
ECOSYSTEMS = [
    ("Dockerfile", "docker"),
    ("package.json", "npm"),
    ("uv.lock", "uv"),
    ("pyproject.toml", "pip"),
    ("requirements.txt", "pip"),
    ("go.mod", "gomod"),
    ("Cargo.toml", "cargo"),
]

DEPLOY = Path(".github/workflows/deploy.yml")
SCAN = Path(".github/workflows/registry-scan.yml")
DEPENDABOT = Path(".github/dependabot.yml")


@dataclass
class Found:
    """What the repository holds, before any question."""

    owner: str = ""  # GitHub owner of the repository, lowercased
    repo: str = ""  # repository name
    contexts: list[str] = field(default_factory=list)  # "./" or "./dir"
    chart_path: str = ""
    chart_name: str = ""
    lfs: bool = False
    enac_lfs: bool = False  # .lfsconfig points to ENAC-IT's LFS server
    submodules: bool = False
    ecosystems: list[tuple[str, str]] = field(default_factory=list)  # (ecosystem, directory)
    existing: list[str] = field(default_factory=list)


@dataclass
class Config:
    """The answers. Each field maps to a line of a generated file."""

    org: str
    repo: str
    owner: str = "epfl-enac"
    contexts: list[str] = field(default_factory=lambda: ["./"])
    branches: list[str] = field(default_factory=lambda: list(BRANCHES))
    chart_path: str = ""
    chart_name: str = ""
    lfs: bool = False
    enac_lfs: bool = False
    submodules: bool = False
    ignore_unfixed: bool = False
    ecosystems: list[tuple[str, str]] = field(default_factory=list)

    @property
    def chart_only(self) -> bool:
        return bool(self.chart_path) and not self.contexts


# ---------------------------------------------------------------- detection


def list_files(root: Path) -> list[str]:
    """Tracked and untracked-but-not-ignored files, or a plain walk outside git."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"],
            capture_output=True, text=True, check=True,
        ).stdout
        files = [line for line in out.splitlines() if line]
    except (OSError, subprocess.CalledProcessError):
        files = []
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            files += [os.path.relpath(os.path.join(base, n), root) for n in names]
    # a directory that starts with a dot (.devcontainer, .github) holds tooling,
    # not something to deploy, and gives an image name a registry refuses
    return sorted(
        f for f in files
        if not SKIP_DIRS & set(Path(f).parts) and not any(part.startswith(".") for part in Path(f).parts[:-1])
    )


def origin(root: Path) -> tuple[str, str]:
    """(owner, repo) of the origin remote, or two empty strings."""
    try:
        url = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "", ""
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    return (m.group(1).lower(), m.group(2)) if m else ("", "")


def as_context(directory: str) -> str:
    return "./" if directory in ("", ".") else f"./{directory}"


def detect(root: Path) -> Found:
    files = list_files(root)
    owner, repo = origin(root)
    found = Found(owner=owner, repo=repo or root.resolve().name)

    for f in files:
        path = Path(f)
        directory = "" if str(path.parent) == "." else path.parent.as_posix()
        if path.name == "Dockerfile":
            found.contexts.append(as_context(directory))
        if path.name == "Chart.yaml" and not found.chart_path and len(path.parts) <= 3:
            found.chart_path = as_context(directory)
            m = re.search(r"^name:\s*['\"]?([^'\"\s#]+)", (root / f).read_text(errors="replace"), re.M)
            found.chart_name = m.group(1) if m else ""

    # one ecosystem per (kind, directory); uv.lock wins over pyproject.toml
    seen: set[tuple[str, str]] = set()
    python_dirs: set[str] = set()
    for name, ecosystem in ECOSYSTEMS:
        for f in files:
            path = Path(f)
            if path.name != name or len(path.parts) > 3:
                continue
            directory = "/" if str(path.parent) == "." else "/" + path.parent.as_posix()
            if ecosystem in ("uv", "pip"):
                if directory in python_dirs:
                    continue
                python_dirs.add(directory)
            if (ecosystem, directory) not in seen:
                seen.add((ecosystem, directory))
                found.ecosystems.append((ecosystem, directory))
    found.ecosystems.sort()

    lfsconfig = root / ".lfsconfig"
    attributes = root / ".gitattributes"
    if lfsconfig.is_file():
        found.lfs = True
        found.enac_lfs = "enac-it-git-lfs" in lfsconfig.read_text(errors="replace")
    elif attributes.is_file() and "filter=lfs" in attributes.read_text(errors="replace"):
        found.lfs = True
    found.submodules = (root / ".gitmodules").is_file()
    found.existing = [str(p) for p in (DEPLOY, SCAN, DEPENDABOT) if (root / p).exists()]
    return found


# --------------------------------------------------------------- generation


def images(cfg: Config) -> list[str]:
    """ghcr paths, without the host, as deploy.yml names them."""
    out = []
    for ctx in cfg.contexts:
        if ctx == "./":
            out.append(f"{cfg.owner}/{cfg.org}/{cfg.repo}")
        else:
            out.append(f"{cfg.owner}/{cfg.org}/{cfg.repo}/{ctx.rstrip('/').split('/')[-1]}")
    return out


def render_deploy(cfg: Config) -> str:
    lines = [
        f"# {DOCS}#readme",
        "name: deploy",
        "",
        "'on':",
        "  push:",
        f"    branches: [{', '.join(cfg.branches)}]",
        "    tags: ['v*.*.*']",
        "",
        "jobs:",
        "  deploy:",
        "    permissions:",
        "      contents: read",
        "      packages: write",
    ]
    if cfg.lfs and cfg.enac_lfs:
        lines.append("      id-token: write # ENAC-IT's LFS server takes this token, no secret")
    lines += [
        f"    uses: {ACTION}/.github/workflows/deploy.yml{REF}",
        "    secrets:",
        "      token: ${{ secrets.CD_TOKEN }}",
        "    with:",
        f"      org: {cfg.org}",
        f"      repo: {cfg.repo}",
    ]
    if cfg.contexts and cfg.contexts != ["./"]:
        lines.append(f"      build_context: '{json.dumps(cfg.contexts)}'")
    if cfg.chart_path:
        lines.append(f"      helm_chart_name: {cfg.chart_name or cfg.repo}")
        lines.append(f"      helm_chart_path: {cfg.chart_path}")
    if cfg.chart_only:
        lines.append("      chart_only: true")
    if cfg.lfs:
        lines.append("      lfs: true")
    if cfg.submodules:
        lines.append("      submodules: recursive")
    if cfg.ignore_unfixed:
        lines.append("      scan_ignore_unfixed: true # registry-scan.yml reports what this lets pass")
    return "\n".join(lines) + "\n"


def render_scan(cfg: Config) -> str:
    return "\n".join([
        f"# {DOCS}/blob/main/docs/registry-scan.md",
        "name: registry-scan",
        "",
        "'on':",
        "  schedule:",
        '    - cron: "0 3 * * 0" # every Sunday at 03:00 UTC',
        "  workflow_dispatch:",
        "",
        "permissions:",
        "  contents: read",
        "  packages: read",
        "  security-events: write",
        "  actions: read",
        "",
        "jobs:",
        "  scan:",
        f"    uses: {ACTION}/.github/workflows/registry-scan.yml{REF}",
        "    with:",
        "      # ghcr image paths without the ghcr.io/ prefix",
        f"      images: '{json.dumps(images(cfg), separators=(',', ':'))}'",
    ]) + "\n"


def render_dependabot(cfg: Config) -> str:
    entries = [("github-actions", "/")] + [e for e in cfg.ecosystems if e[0] != "github-actions"]
    lines = [
        "# https://docs.github.com/en/code-security/dependabot/working-with-dependabot/dependabot-options-reference",
        "version: 2",
        "updates:",
    ]
    for ecosystem, directory in entries:
        if ecosystem == "github-actions":
            lines.append("  # also moves the deploy.yml and registry-scan.yml pins to new releases")
        lines += [
            f"  - package-ecosystem: {ecosystem}",
            f"    directory: {directory}",
            "    schedule:",
            "      interval: weekly",
        ]
    return "\n".join(lines) + "\n"


def plan(cfg: Config, deploy: bool, scan: bool, dependabot: bool) -> dict[Path, str]:
    files: dict[Path, str] = {}
    if deploy:
        files[DEPLOY] = render_deploy(cfg)
    if scan and cfg.contexts:
        files[SCAN] = render_scan(cfg)
    if dependabot:
        files[DEPENDABOT] = render_dependabot(cfg)
    return files


def status(root: Path, path: Path, content: str) -> str:
    target = root / path
    if not target.exists():
        return "new"
    return "same" if target.read_text() == content else "differs"


def diff(root: Path, path: Path, content: str) -> str:
    old = (root / path).read_text().splitlines(keepends=True)
    new = content.splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, f"{path} (now)", f"{path} (new)"))


def write(root: Path, path: Path, content: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


def check(cfg: Config) -> list[str]:
    """Problems that stop the run."""
    problems = []
    for label, value in (("org", cfg.org), ("repo", cfg.repo), ("owner", cfg.owner)):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value or ""):
            problems.append(f"{label} '{value}' is empty or holds a character other than letters, digits, '.', '_', '-'")
    if len(cfg.contexts) > MAX_CONTEXTS:
        problems.append(f"{len(cfg.contexts)} build contexts, the workflow takes {MAX_CONTEXTS} at most")
    if not cfg.contexts and not cfg.chart_path:
        problems.append("no Dockerfile and no Helm chart: nothing to deploy")
    if not cfg.branches:
        problems.append("no branch: pick one of " + ", ".join(BRANCHES))
    leaves = [c.rstrip("/").split("/")[-1] for c in cfg.contexts if c != "./"]
    for leaf in sorted({x for x in leaves if leaves.count(x) > 1}):
        problems.append(f"two build contexts end with '{leaf}': the image name is the last path segment, so they collide")
    return problems


def next_steps(cfg: Config, files: dict[Path, str]) -> list[str]:
    steps = []
    if DEPLOY in files:
        steps.append(
            f"Ask ENAC-IT for the overlays {cfg.org}/{cfg.repo}/overlays/<env> in enack8s-app-config, "
            "if the app is new: https://github.com/EPFL-ENAC/enack8s-app-config#readme"
        )
        if cfg.owner != "epfl-enac":
            steps.append("Add the CD_TOKEN secret that ENAC-IT gave you: https://enac-it-wiki.epfl.ch/CD%20Token/")
        names = [c.rstrip("/").split("/")[-1] for c in cfg.contexts if c != "./"]
        if names:
            steps.append("Make sure that the overlay lists these image names: " + ", ".join(names))
        steps.append("The scan stops a deploy on a HIGH or CRITICAL finding: " + f"{DOCS}/blob/main/docs/deploy.md#vulnerability-scan")
    if SCAN in files:
        steps.append("A private repository needs GitHub Code Security for the weekly scan alerts")
    steps.append("Commit the files, then push to " + (cfg.branches[0] if cfg.branches else "dev"))
    return steps


# ---------------------------------------------------------------------- cli


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="init.py",
        description="Set up the ENAC-IT deploy workflows in a repository.",
        epilog=f"Docs: {DOCS}#readme",
    )
    p.add_argument("--dir", default=".", help="repository root (default: the current directory)")
    p.add_argument("--org", help="org folder in the Argo repos, for example epfl-luts")
    p.add_argument("--repo", help="app folder in the Argo repos (default: the repository name)")
    p.add_argument("--owner", help="GitHub owner of the images on ghcr (default: from the origin remote)")
    p.add_argument("--context", action="append", metavar="DIR", help="build context, repeat for several (default: every Dockerfile found)")
    p.add_argument("--branch", action="append", choices=BRANCHES, help="branch that deploys, repeat for several (default: all three)")
    p.add_argument("--no-deploy", action="store_true", help="do not write deploy.yml")
    p.add_argument("--no-scan", action="store_true", help="do not write registry-scan.yml")
    p.add_argument("--no-dependabot", action="store_true", help="do not write dependabot.yml")
    p.add_argument("--no-lfs", action="store_true", help="do not pull Git LFS files, even if the repository uses LFS")
    p.add_argument("--ignore-unfixed", action="store_true", help="let the deploy pass on findings with no fix (needs the weekly scan)")
    p.add_argument("-y", "--yes", action="store_true", help="no prompt: take the flags and what the repository holds")
    p.add_argument("--force", action="store_true", help="with --yes, overwrite a file that differs")
    p.add_argument("--dry-run", action="store_true", help="print the files, write nothing")
    return p.parse_args(argv)


def config_from(args: argparse.Namespace, found: Found) -> Config:
    contexts = [as_context(c.strip("/").removeprefix("./")) for c in args.context] if args.context else list(found.contexts)
    lfs = found.lfs and not args.no_lfs
    return Config(
        org=args.org or "",
        repo=args.repo or found.repo,
        owner=(args.owner or found.owner or "epfl-enac").lower(),
        contexts=contexts,
        branches=args.branch or list(BRANCHES),
        chart_path=found.chart_path,
        chart_name=found.chart_name,
        lfs=lfs,
        enac_lfs=lfs and found.enac_lfs,
        submodules=found.submodules,
        ignore_unfixed=args.ignore_unfixed,
        ecosystems=list(found.ecosystems),
    )


def run_plain(args: argparse.Namespace, root: Path, found: Found) -> int:
    """--yes: no prompt, plain output, safe for CI."""
    cfg = config_from(args, found)
    problems = check(cfg)
    if cfg.ignore_unfixed and (args.no_scan or not cfg.contexts):
        problems.append("--ignore-unfixed needs the weekly scan: without it, nothing reports those findings")
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 2
    files = plan(cfg, not args.no_deploy, not args.no_scan, not args.no_dependabot)
    code = 0
    for path, content in files.items():
        state = status(root, path, content)
        if args.dry_run:
            print(f"--- {path} ({state})\n{content}")
        elif state == "same":
            print(f"same     {path}")
        elif state == "differs" and not args.force:
            print(f"skipped  {path} (it exists and differs: --force overwrites it)")
            print(diff(root, path, content), end="")
            code = 1
        else:
            write(root, path, content)
            print(f"written  {path}")
    for step in next_steps(cfg, files):
        print(f"next: {step}")
    return code


def run_interactive(args: argparse.Namespace, root: Path, found: Found) -> int:
    import questionary
    from rich.console import Console
    from rich.panel import Panel
    from rich.syntax import Syntax
    from rich.table import Table

    console = Console()
    style = questionary.Style([("qmark", "fg:#e2001a bold"), ("pointer", "fg:#e2001a bold"), ("highlighted", "bold"), ("selected", "fg:#e2001a")])

    def ask(question):
        answer = question.ask()
        if answer is None:  # Ctrl-C
            console.print("[dim]Stopped. Nothing was written.[/dim]")
            raise SystemExit(130)
        return answer

    console.print(Panel.fit(
        "[bold]ENAC-IT deploy setup[/bold]\nFrom a push to a running pod: build, scan, push, deploy.\n"
        f"[dim]{DOCS}#readme[/dim]", border_style="#e2001a"))

    table = Table(title="What this repository holds", title_justify="left", show_header=False, box=None, padding=(0, 2))
    table.add_row("Repository", f"{found.owner or '?'}/{found.repo}")
    table.add_row("Dockerfiles", ", ".join(found.contexts) or "[yellow]none[/yellow]")
    table.add_row("Helm chart", f"{found.chart_path} ({found.chart_name})" if found.chart_path else "none")
    table.add_row("Git LFS", ("ENAC-IT's server" if found.enac_lfs else "GitHub's store") if found.lfs else "no")
    table.add_row("Submodules", "yes" if found.submodules else "no")
    table.add_row("Dependencies", ", ".join(f"{e} {d}" for e, d in found.ecosystems) or "none")
    if found.existing:
        table.add_row("Already here", "[yellow]" + ", ".join(found.existing) + "[/yellow]")
    console.print(table)
    console.print()

    if not found.contexts and not found.chart_path:
        console.print("[red]No Dockerfile and no Helm chart.[/red] Add a Dockerfile, then run this again.")
        return 2

    cfg = config_from(args, found)
    can_scan = bool(cfg.contexts)
    choices = [questionary.Choice("deploy.yml: build, scan, push and deploy on every push", "deploy", checked=not args.no_deploy)]
    if can_scan:
        choices.append(questionary.Choice("registry-scan.yml: weekly scan of the deployed images, as code scanning alerts", "scan", checked=not args.no_scan))
    choices.append(questionary.Choice("dependabot.yml: weekly pull requests for dependency updates", "dependabot", checked=not args.no_dependabot))
    wanted = ask(questionary.checkbox("What do you want to set up?", choices=choices, style=style,
                                      validate=lambda a: bool(a) or "Pick one with the space bar"))

    name = lambda label: (lambda v: bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", v)) or f"{label}: letters, digits, '.', '_' and '-' only")
    if "deploy" in wanted or "scan" in wanted:
        cfg.org = ask(questionary.text("Org folder in the Argo repository (for example epfl-luts):", default=cfg.org, validate=name("org"), style=style))
        cfg.repo = ask(questionary.text("App name, usually the repository name:", default=cfg.repo, validate=name("app name"), style=style))
        if not found.owner:
            cfg.owner = ask(questionary.text("GitHub owner of the repository:", default=cfg.owner, validate=name("owner"), style=style)).lower()
        if len(cfg.contexts) > 1:
            cfg.contexts = ask(questionary.checkbox(
                "Which directories become an image?", style=style,
                choices=[questionary.Choice(c, checked=True) for c in cfg.contexts],
                validate=lambda a: 0 < len(a) <= MAX_CONTEXTS or f"Pick 1 to {MAX_CONTEXTS}"))
    else:
        cfg.org = cfg.org or "unused"

    if "deploy" in wanted:
        cfg.branches = ask(questionary.checkbox(
            "Which branches deploy? A tag v1.2.3 always deploys prod.", style=style,
            choices=[questionary.Choice(f"{b}  (overlay {b})", b, checked=b in cfg.branches) for b in BRANCHES],
            validate=lambda a: bool(a) or "Pick one with the space bar"))
        if found.lfs and not args.no_lfs:
            cfg.lfs = ask(questionary.confirm("Does the image need the Git LFS files at build time?", default=True, style=style))
            cfg.enac_lfs = cfg.lfs and found.enac_lfs
        if found.submodules:
            cfg.submodules = ask(questionary.confirm("Does the build need the submodules?", default=True, style=style))
        if "scan" in wanted:
            cfg.ignore_unfixed = ask(questionary.confirm(
                "Let a deploy pass on a finding that has no fix yet? The weekly scan still reports it.",
                default=cfg.ignore_unfixed, style=style))
        else:
            cfg.ignore_unfixed = False

    problems = check(cfg)
    if problems:
        for problem in problems:
            console.print(f"[red]{problem}[/red]")
        return 2

    files = plan(cfg, "deploy" in wanted, "scan" in wanted, "dependabot" in wanted)
    to_write: dict[Path, str] = {}
    for path, content in files.items():
        state = status(root, path, content)
        console.print()
        if state == "same":
            console.print(f"[dim]{path}: already up to date[/dim]")
        elif state == "new":
            console.print(Panel(Syntax(content, "yaml", theme="ansi_dark", background_color="default"), title=f"{path}  [green]new[/green]", title_align="left", border_style="dim"))
            to_write[path] = content
        else:
            console.print(Panel(Syntax(diff(root, path, content), "diff", theme="ansi_dark", background_color="default"), title=f"{path}  [yellow]exists, would change[/yellow]", title_align="left", border_style="yellow"))
            if not args.dry_run and ask(questionary.confirm(f"Overwrite {path}?", default=False, style=style)):
                to_write[path] = content

    console.print()
    if args.dry_run:
        console.print("[dim]--dry-run: nothing was written.[/dim]")
        return 0
    if not to_write:
        console.print("Nothing to write.")
        return 0
    if not ask(questionary.confirm(f"Write {len(to_write)} file{'s' if len(to_write) > 1 else ''}?", default=True, style=style)):
        console.print("[dim]Nothing was written.[/dim]")
        return 0
    for path, content in to_write.items():
        write(root, path, content)
        console.print(f"[green]written[/green]  {path}")

    steps = "\n".join(f"{i}. {s}" for i, s in enumerate(next_steps(cfg, files), 1))
    console.print()
    console.print(Panel(steps, title="Next", title_align="left", border_style="#e2001a"))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    root = Path(args.dir)
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    found = detect(root)
    if args.yes:
        return run_plain(args, root, found)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("error: no terminal for the questions. Use --yes --org <org> to run without prompts.", file=sys.stderr)
        return 2
    try:
        return run_interactive(args, root, found)
    except ModuleNotFoundError as e:
        print(f"error: {e.name} is not installed. Run this script with `uv run`, or use --yes.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
