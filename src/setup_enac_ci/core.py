"""What the repository holds, the answers, and the files to write.

Standard library only: the tests run with plain python3.
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__

ACTION = "EPFL-ENAC/epfl-enac-build-push-deploy-action"
ACTION_URL = f"https://github.com/{ACTION}"
ACTION_REF = f"v{__version__}"
COMPONENT_URL = "https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy"
# Used when gitlab.epfl.ch does not answer. The newest 0.x tag is read at run time.
COMPONENT_REF = "0.6.0"
WIKI = "https://enac-it-wiki.epfl.ch/Continuous%20Deployment/"

BRANCHES = ["dev", "test", "stage"]
MAX_CONTEXTS = 9
SKIP_DIRS = {"node_modules", "venv", "vendor", "dist", "build", "target", "__pycache__"}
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
# GitLab: registry choice -> (prefix, username variable, password variable)
REGISTRIES = {
    "harbor-public": ("enac-it-harbor.epfl.ch/epfl-enac-public", "HARBOR_USERNAME", "HARBOR_PASSWORD"),
    "harbor-private": ("enac-it-harbor.epfl.ch/epfl-enac", "HARBOR_USERNAME", "HARBOR_PASSWORD"),
    "ghcr": ("ghcr.io/epfl-enac", "GHCR_USERNAME", "GHCR_TOKEN"),
}
NAME = r"[A-Za-z0-9][A-Za-z0-9._-]*"


@dataclass
class Found:
    """What the repository holds, before any question."""

    forge: str = ""  # "github", "gitlab" or "" when the origin remote does not tell
    owner: str = ""  # owner of the repository, lowercased
    repo: str = ""
    contexts: list[str] = field(default_factory=list)  # "." or "dir", no "./"
    chart_path: str = ""  # "." or "dir"
    chart_name: str = ""
    lfs: bool = False
    enac_lfs: bool = False  # .lfsconfig points to ENAC-IT's LFS server
    submodules: bool = False
    ecosystems: list[tuple[str, str]] = field(default_factory=list)  # (ecosystem, "/dir")


@dataclass
class Config:
    """The answers. Each field maps to a line of a generated file."""

    org: str
    repo: str
    forge: str = "github"
    owner: str = "epfl-enac"
    contexts: list[str] = field(default_factory=lambda: ["."])
    branches: list[str] = field(default_factory=lambda: list(BRANCHES))
    chart_path: str = ""
    chart_name: str = ""
    lfs: bool = False
    enac_lfs: bool = False
    submodules: bool = False  # GitHub only
    ignore_unfixed: bool = False  # GitHub only
    ecosystems: list[tuple[str, str]] = field(default_factory=list)  # GitHub only
    registry: str = "harbor-public"  # GitLab only, a key of REGISTRIES
    main_to_prod: bool = False  # GitLab only: one environment, main deploys prod
    action_ref: str = ACTION_REF
    component_ref: str = COMPONENT_REF

    @property
    def chart_only(self) -> bool:
        return bool(self.chart_path) and not self.contexts

    @property
    def one_root_image(self) -> bool:
        return self.contexts == ["."]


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
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            files += [os.path.relpath(os.path.join(base, n), root) for n in names]
    # a directory that starts with a dot (.devcontainer, .github) holds tooling,
    # not something to deploy, and gives an image name a registry refuses
    return sorted(
        f for f in files
        if not SKIP_DIRS & set(Path(f).parts) and not any(part.startswith(".") for part in Path(f).parts[:-1])
    )


def origin(root: Path) -> tuple[str, str, str]:
    """(forge, owner, repo) of the origin remote; empty strings when unknown."""
    try:
        url = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "", "", ""
    m = re.search(r"(?:@|//)([^/:@]+)(?::\d+)?[:/](.+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        return "", "", ""
    host = m.group(1).lower()
    forge = "gitlab" if "gitlab" in host else "github" if "github" in host else ""
    # the owner is the top-level group: a GitLab project can sit in a subgroup,
    # and the group variables come from the top
    return forge, m.group(2).split("/")[0].lower(), m.group(3)


def detect(root: Path) -> Found:
    files = list_files(root)
    forge, owner, repo = origin(root)
    found = Found(forge=forge, owner=owner, repo=repo or root.resolve().name)

    for f in files:
        path = Path(f)
        directory = path.parent.as_posix()  # "." at the root
        if path.name == "Dockerfile":
            found.contexts.append(directory)
        if path.name == "Chart.yaml" and not found.chart_path and len(path.parts) <= 3:
            found.chart_path = directory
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
    return found


def latest_tag(url: str, pattern: str, fallback: str) -> str:
    """The newest tag of `url` that matches `pattern`, or `fallback`.

    A new minor release of the workflows must not need a new release of this
    tool. The pattern keeps the major version, whose inputs this tool knows.
    """
    if os.environ.get("SETUP_ENAC_CI_OFFLINE"):
        return fallback
    try:
        out = subprocess.run(
            ["git", "ls-remote", "--tags", "--refs", url],
            capture_output=True, text=True, check=True, timeout=8,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return fallback
    tags = [line.rsplit("/", 1)[-1] for line in out.splitlines()]
    tags = [t for t in tags if re.fullmatch(pattern, t)]
    number = lambda t: tuple(int(x) for x in re.findall(r"\d+", t))
    return max(tags + [fallback], key=number)


# ------------------------------------------------------------------- checks


def leaf(context: str) -> str:
    return context.rstrip("/").split("/")[-1]


def check(cfg: Config) -> list[str]:
    """Problems that stop the run."""
    problems = []
    for label, value in (("org", cfg.org), ("repo", cfg.repo), ("owner", cfg.owner)):
        if not re.fullmatch(NAME, value or ""):
            problems.append(f"{label} '{value}' is empty or holds a character other than letters, digits, '.', '_', '-'")
    if len(cfg.contexts) > MAX_CONTEXTS:
        problems.append(f"{len(cfg.contexts)} build contexts, the pipeline takes {MAX_CONTEXTS} at most")
    if not cfg.contexts and not cfg.chart_path:
        problems.append("no Dockerfile and no Helm chart: nothing to deploy")
    if not cfg.branches and not cfg.main_to_prod:
        problems.append("no branch: pick one of " + ", ".join(BRANCHES))
    leaves = [leaf(c) for c in cfg.contexts if c != "."]
    for name in sorted({x for x in leaves if leaves.count(x) > 1}):
        problems.append(f"two build contexts end with '{name}': the image name is the last path segment, so they collide")
    if cfg.forge == "gitlab" and cfg.registry not in REGISTRIES:
        problems.append(f"registry '{cfg.registry}': pick one of " + ", ".join(REGISTRIES))
    if cfg.forge not in ("github", "gitlab"):
        problems.append("the origin remote is not on GitHub or GitLab: add --forge github or --forge gitlab")
    return problems


# -------------------------------------------------------------------- files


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
