"""Command line of setup-enac-ci."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, github, gitlab
from .core import (ACTION_REF, ACTION_URL, BRANCHES, COMPONENT_REF, COMPONENT_URL, REGISTRIES, Config, Found,
                   check, detect, diff, latest_tag, status, write)


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="setup-enac-ci",
        description="Set up the ENAC-IT deploy pipeline in a repository. Run it from the root of the "
                    "repository. With no flag, it asks its questions and writes nothing before you confirm.",
        epilog=f"Docs: {ACTION_URL}/blob/main/docs/setup.md",
    )
    p.add_argument("--version", action="version", version=f"setup-enac-ci {__version__}")
    p.add_argument("--dir", default=".", help="repository root (default: the current directory)")
    p.add_argument("--forge", choices=["github", "gitlab"], help="where the pipeline runs (default: from the origin remote)")
    p.add_argument("--org", help="org folder of the overlay in the Argo repository, for example epfl-luts")
    p.add_argument("--repo", help="app folder of the overlay (default: the repository name)")
    p.add_argument("--context", action="append", metavar="DIR", help="directory with a Dockerfile, repeat for several (default: each one found)")
    p.add_argument("--branch", action="append", choices=BRANCHES, help="branch that deploys, repeat for several (default: all three)")
    p.add_argument("--no-lfs", action="store_true", help="do not pull Git LFS files, even if the repository uses LFS")
    p.add_argument("-y", "--yes", action="store_true", help="no question: take the flags and what the repository holds")
    p.add_argument("--force", action="store_true", help="with --yes, overwrite a file that differs")
    p.add_argument("--dry-run", action="store_true", help="print the files, write nothing")
    gh = p.add_argument_group("GitHub only")
    gh.add_argument("--owner", help="GitHub owner of the images on ghcr (default: from the origin remote)")
    gh.add_argument("--no-deploy", action="store_true", help="do not write deploy.yml")
    gh.add_argument("--no-scan", action="store_true", help="do not write registry-scan.yml")
    gh.add_argument("--no-dependabot", action="store_true", help="do not write dependabot.yml")
    gh.add_argument("--ignore-unfixed", action="store_true", help="let a deploy pass on a finding with no fix (needs the weekly scan)")
    gl = p.add_argument_group("GitLab only")
    gl.add_argument("--registry", choices=list(REGISTRIES), default="harbor-public", help="where the images go (default: harbor-public)")
    gl.add_argument("--main-to-prod", action="store_true", help="one environment: main deploys prod, no dev/test/stage and no tag")
    return p.parse_args(argv)


def clean(directory: str) -> str:
    directory = directory.strip().removeprefix("./").strip("/")
    return directory or "."


def config_from(args: argparse.Namespace, found: Found) -> Config:
    lfs = found.lfs and not args.no_lfs
    forge = args.forge or found.forge
    return Config(
        org=args.org or "",
        repo=args.repo or found.repo,
        forge=forge,
        owner=(args.owner or found.owner or "epfl-enac").lower(),
        contexts=[clean(c) for c in args.context] if args.context else list(found.contexts),
        branches=args.branch or list(BRANCHES),
        chart_path=found.chart_path,
        chart_name=found.chart_name,
        lfs=lfs,
        enac_lfs=lfs and found.enac_lfs,
        submodules=found.submodules,
        ignore_unfixed=args.ignore_unfixed,
        ecosystems=list(found.ecosystems),
        registry=args.registry,
        main_to_prod=args.main_to_prod,
    )


def resolve_refs(cfg: Config) -> None:
    """Pin the newest release of the same major version, if the forge answers."""
    if cfg.forge == "github":
        major = ACTION_REF.split(".")[0]
        cfg.action_ref = latest_tag(f"{ACTION_URL}.git", rf"{major}\.\d+\.\d+", ACTION_REF)
    elif cfg.forge == "gitlab":
        major = COMPONENT_REF.split(".")[0]
        cfg.component_ref = latest_tag(f"{COMPONENT_URL}.git", rf"{major}\.\d+\.\d+", COMPONENT_REF)


def plan(cfg: Config, args: argparse.Namespace) -> dict[Path, str]:
    if cfg.forge == "gitlab":
        return gitlab.plan(cfg)
    return github.plan(cfg, not args.no_deploy, not args.no_scan, not args.no_dependabot)


def next_steps(cfg: Config, files: dict[Path, str]) -> list[str]:
    return (gitlab if cfg.forge == "gitlab" else github).next_steps(cfg, files)


def run_plain(args: argparse.Namespace, root: Path, found: Found) -> int:
    """--yes: no question, plain output, for a script or CI."""
    cfg = config_from(args, found)
    problems = check(cfg)
    if cfg.forge == "github" and cfg.ignore_unfixed and (args.no_scan or not cfg.contexts):
        problems.append("--ignore-unfixed needs the weekly scan: without it, nothing reports those findings")
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 2
    resolve_refs(cfg)
    code = 0
    files = plan(cfg, args)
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
        print("error: no terminal for the questions. Use --yes --org <org> to run with no question.", file=sys.stderr)
        return 2
    from .ui import run_interactive
    return run_interactive(args, root, found)


if __name__ == "__main__":
    sys.exit(main())
