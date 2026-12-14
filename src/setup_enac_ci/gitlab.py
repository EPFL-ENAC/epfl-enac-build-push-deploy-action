"""The file of a GitLab repository: .gitlab-ci.yml with the build-push-deploy component.

The model is the "Default setup" of the wiki:
https://enac-it-wiki.epfl.ch/Continuous%20Deployment/
"""
from __future__ import annotations

import json
from pathlib import Path

from .core import COMPONENT_URL, REGISTRIES, WIKI, Config, leaf

CI = Path(".gitlab-ci.yml")


def prefix(cfg: Config) -> str:
    """The image name without its last segment.

    The Harbor projects are shared by all the apps. An image that is not named
    after the repository needs <org>/<repo> in the prefix, or the `backend` of
    this app replaces the `backend` of another app.
    """
    base = REGISTRIES[cfg.registry][0]
    if cfg.registry == "ghcr":
        # same names as the GitHub workflow: <owner>/<org>/<repo>[/<image>]
        return f"{base}/{cfg.org}" if cfg.one_root_image else f"{base}/{cfg.org}/{cfg.repo}"
    return base if cfg.one_root_image or cfg.chart_only else f"{base}/{cfg.org}/{cfg.repo}"


def images(cfg: Config) -> list[str]:
    return [f"{prefix(cfg)}/{cfg.repo if c == '.' else leaf(c)}" for c in cfg.contexts]


def render_ci(cfg: Config) -> str:
    _, user, password = REGISTRIES[cfg.registry]
    lines = [f"# {COMPONENT_URL}", "workflow:", "  rules:"]
    if cfg.main_to_prod:
        lines.append('    - if: $CI_COMMIT_BRANCH == "main"')
    else:
        lines.append("    - if: " + " || ".join(f'$CI_COMMIT_BRANCH == "{b}"' for b in cfg.branches))
        lines.append(r"    - if: $CI_COMMIT_TAG =~ /^v\d+\.\d+\.\d+$/")
    lines += [
        "",
        "include:",
        f"  - component: $CI_SERVER_FQDN/EPFL-ENAC/build-push-deploy/deploy@{cfg.component_ref}",
        "    inputs:",
        "      # the folder of your overlay is <org>/<repo>/overlays/<env>",
        f"      org: {cfg.org}",
        f"      repo: {cfg.repo}",
    ]
    if cfg.contexts and not cfg.one_root_image:
        lines.append(f"      build_contexts: [{', '.join(cfg.contexts)}]")
    if cfg.chart_path:
        lines.append(f"      helm_chart_path: {cfg.chart_path}")
        lines.append(f"      helm_chart_repository: ghcr.io/epfl-enac/{cfg.repo.lower()}/helm")
    if cfg.chart_only:
        lines.append("      chart_only: true")
    if cfg.lfs:
        lines.append("      lfs: true")
    entry = {
        "prefix": prefix(cfg), "username_var": user, "password_var": password,
        "argo_repositories": ["EPFL-ENAC/enack8s-app-config"],
    }
    lines += [
        "      # prefix: an image name from your overlay, without its last segment",
        "      registries: |",
        f'        [{{"prefix": {json.dumps(entry["prefix"])},',
        f'          "username_var": "{user}", "password_var": "{password}",',
        f'          "argo_repositories": {json.dumps(entry["argo_repositories"])}}}]',
    ]
    if cfg.main_to_prod:
        lines += [
            "",
            "# One environment and no release tag: main deploys prod. Without this",
            "# override, the component deploys dev, test and stage branches and v* tags.",
            "enac-update-manifest:",
            "  rules:",
            '    - if: $CI_COMMIT_BRANCH == "main"',
            "      variables: { DEPLOY_ENV: prod }",
        ]
    return "\n".join(lines) + "\n"


def plan(cfg: Config) -> dict[Path, str]:
    return {CI: render_ci(cfg)}


def next_steps(cfg: Config, files: dict[Path, str]) -> list[str]:
    refs = "main" if cfg.main_to_prod else ", ".join(cfg.branches) + " and the v* tags"
    steps = [
        f"If the app is new, ask ENAC-IT for the overlays {cfg.org}/{cfg.repo}/overlays/<env> in enack8s-app-config",
        f"Protect {refs} in Settings > Repository: the credentials operate only on protected refs",
        "Set Auto DevOps to off in Settings > CI/CD",
    ]
    if cfg.contexts:
        steps.append("Make sure that the overlay lists these images: " + ", ".join(images(cfg)))
    if cfg.registry == "harbor-private":
        steps.append(f"A private Harbor image needs a pull secret in the overlay: {WIKI}#private-image")
    if cfg.owner != "epfl-enac":
        steps.append(f"Outside the EPFL-ENAC group, add the registry variables and MANIFEST_TOKEN to your group: {WIKI}#tokens")
    steps.append("GitLab has no Dependabot and no weekly registry scan yet: this tool writes only .gitlab-ci.yml")
    steps.append("Commit the file, then push to " + ("main" if cfg.main_to_prod else cfg.branches[0]))
    return steps
