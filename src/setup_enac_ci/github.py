"""The files of a GitHub repository: deploy.yml, registry-scan.yml, dependabot.yml."""
from __future__ import annotations

import json
from pathlib import Path

from .core import ACTION, ACTION_URL, Config, leaf

DEPLOY = Path(".github/workflows/deploy.yml")
SCAN = Path(".github/workflows/registry-scan.yml")
DEPENDABOT = Path(".github/dependabot.yml")


def context(directory: str) -> str:
    return "./" if directory == "." else f"./{directory}"


def images(cfg: Config) -> list[str]:
    """ghcr paths, without the host, as deploy.yml names them."""
    return [
        f"{cfg.owner}/{cfg.org}/{cfg.repo}" if c == "." else f"{cfg.owner}/{cfg.org}/{cfg.repo}/{leaf(c)}"
        for c in cfg.contexts
    ]


def render_deploy(cfg: Config) -> str:
    lines = [
        f"# {ACTION_URL}#readme",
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
        f"    uses: {ACTION}/.github/workflows/deploy.yml@{cfg.action_ref}",
        "    secrets:",
        "      token: ${{ secrets.CD_TOKEN }}",
        "    with:",
        f"      org: {cfg.org}",
        f"      repo: {cfg.repo}",
    ]
    if cfg.contexts and not cfg.one_root_image:
        lines.append(f"      build_context: '{json.dumps([context(c) for c in cfg.contexts])}'")
    if cfg.chart_path:
        lines.append(f"      helm_chart_name: {cfg.chart_name or cfg.repo}")
        lines.append(f"      helm_chart_path: {context(cfg.chart_path)}")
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
        f"# {ACTION_URL}/blob/main/docs/registry-scan.md",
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
        f"    uses: {ACTION}/.github/workflows/registry-scan.yml@{cfg.action_ref}",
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


def plan(cfg: Config, deploy: bool = True, scan: bool = True, dependabot: bool = True) -> dict[Path, str]:
    files: dict[Path, str] = {}
    if deploy:
        files[DEPLOY] = render_deploy(cfg)
    if scan and cfg.contexts:
        files[SCAN] = render_scan(cfg)
    if dependabot:
        files[DEPENDABOT] = render_dependabot(cfg)
    return files


def next_steps(cfg: Config, files: dict[Path, str]) -> list[str]:
    steps = []
    if DEPLOY in files:
        steps.append(
            f"If the app is new, ask ENAC-IT for the overlays {cfg.org}/{cfg.repo}/overlays/<env> "
            "in enack8s-app-config: https://github.com/EPFL-ENAC/enack8s-app-config#readme"
        )
        if cfg.owner != "epfl-enac":
            steps.append("Add the CD_TOKEN secret that ENAC-IT gave you: https://enac-it-wiki.epfl.ch/CD%20Token/")
        names = [leaf(c) for c in cfg.contexts if c != "."]
        if names:
            steps.append("Make sure that the overlay lists these image names: " + ", ".join(names))
        steps.append(f"The scan stops a deploy on a HIGH or CRITICAL finding: {ACTION_URL}/blob/main/docs/deploy.md#vulnerability-scan")
    if SCAN in files:
        steps.append("A private repository needs GitHub Code Security for the alerts of the weekly scan")
    steps.append("Commit the files, then push to " + (cfg.branches[0] if cfg.branches else "dev"))
    return steps
