#!/usr/bin/env python3
"""Tests of setup-enac-ci. Standard library only: python3 tests/test_setup.py"""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ["SETUP_ENAC_CI_OFFLINE"] = "1"  # pins come from the package, not from the network

import setup_enac_ci  # noqa: E402
from setup_enac_ci import core, github, gitlab  # noqa: E402
from setup_enac_ci.core import Config  # noqa: E402

GITHUB = "git@github.com:EPFL-ENAC/app-test.git"
GITLAB = "git@gitlab-ssh.epfl.ch:EPFL-ENAC/app-test.git"


def repo(files, remote=GITHUB):
    """A temporary git repository that holds `files` (path -> content)."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if remote:
        subprocess.run(["git", "-C", str(root), "remote", "add", "origin", remote], check=True)
    for path, content in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content)
    return tmp, root


def cli(root, *args):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    return subprocess.run([sys.executable, "-m", "setup_enac_ci.cli", "--dir", str(root), *args],
                          capture_output=True, text=True, env=env)


def inputs_of(text):
    """Input names of a workflow_call or a component spec."""
    return set(re.findall(r"^ {4,6}([a-z_]+):$", text, re.M))


class Release(unittest.TestCase):
    def test_one_version(self):
        pyproject = (ROOT / "pyproject.toml").read_text()
        self.assertIn(f'version = "{setup_enac_ci.__version__}"', pyproject)
        self.assertIn(f"deploy.yml@{core.ACTION_REF}", (ROOT / "README.md").read_text())


class GitHub(unittest.TestCase):
    def test_quick_start_matches_the_readme(self):
        """The deploy.yml of the simplest repository is the block of the README."""
        readme = (ROOT / "README.md").read_text()
        block = re.search(r"```yml\n(.*?)```", readme, re.S).group(1)
        block = re.sub(r" +# your .*", "", block)
        self.assertEqual(github.render_deploy(Config(org="epfl-luts", repo="app-test")), block)

    def test_several_images_chart_lfs(self):
        cfg = Config(org="epfl", repo="app", contexts=["frontend", "backend/api"], branches=["dev"],
                     chart_path="helm", chart_name="app", lfs=True, enac_lfs=True, ignore_unfixed=True)
        out = github.render_deploy(cfg)
        self.assertIn("    branches: [dev]\n", out)
        self.assertIn("      id-token: write", out)
        self.assertIn("""      build_context: '["./frontend", "./backend/api"]'\n""", out)
        self.assertIn("      helm_chart_name: app\n      helm_chart_path: ./helm\n      lfs: true\n", out)
        self.assertIn("      scan_ignore_unfixed: true", out)
        self.assertNotIn("chart_only", out)

    def test_every_key_is_an_input_of_deploy_yml(self):
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text().split("    secrets:")[0]
        full = Config(org="o", repo="r", contexts=["a", "b"], chart_path="helm", chart_name="c",
                      lfs=True, enac_lfs=True, submodules=True, ignore_unfixed=True)
        chart = Config(org="o", repo="r", contexts=[], chart_path=".", chart_name="c")
        for out in (github.render_deploy(full), github.render_deploy(chart)):
            keys = set(re.findall(r"^      ([a-z_]+):", out.split("    with:")[1], re.M))
            self.assertTrue(keys)
            self.assertEqual(keys - inputs_of(workflow), set())

    def test_github_lfs_needs_no_token(self):
        out = github.render_deploy(Config(org="o", repo="r", lfs=True))
        self.assertIn("lfs: true", out)
        self.assertNotIn("id-token", out)

    def test_chart_only(self):
        cfg = Config(org="o", repo="r", contexts=[], chart_path=".", chart_name="conf")
        self.assertIn("      helm_chart_path: ./\n      chart_only: true\n", github.render_deploy(cfg))
        self.assertNotIn(github.SCAN, github.plan(cfg))

    def test_scan_images_follow_the_naming_of_deploy(self):
        cfg = Config(org="epfl", repo="app", owner="epfl-enac", contexts=[".", "backend/api"])
        self.assertIn("""images: '["epfl-enac/epfl/app","epfl-enac/epfl/app/api"]'""", github.render_scan(cfg))

    def test_dependabot(self):
        out = github.render_dependabot(Config(org="o", repo="r", ecosystems=[("docker", "/"), ("npm", "/frontend")]))
        self.assertEqual(out.count("package-ecosystem"), 3)
        self.assertLess(out.index("github-actions"), out.index("docker"))
        self.assertIn("  - package-ecosystem: npm\n    directory: /frontend\n", out)


class GitLab(unittest.TestCase):
    def cfg(self, **kw):
        return Config(org="epfl-big", repo="paper-clustering", forge="gitlab", **kw)

    def test_default_setup_of_the_wiki(self):
        out = gitlab.render_ci(self.cfg(branches=["dev", "stage"]))
        self.assertIn('    - if: $CI_COMMIT_BRANCH == "dev" || $CI_COMMIT_BRANCH == "stage"\n'
                      '    - if: $CI_COMMIT_TAG =~ /^v\\d+\\.\\d+\\.\\d+$/\n', out)
        self.assertIn(f"  - component: $CI_SERVER_FQDN/EPFL-ENAC/build-push-deploy/deploy@{core.COMPONENT_REF}\n", out)
        self.assertIn('        [{"prefix": "enac-it-harbor.epfl.ch/epfl-enac-public",\n'
                      '          "username_var": "HARBOR_USERNAME", "password_var": "HARBOR_PASSWORD",\n'
                      '          "argo_repositories": ["EPFL-ENAC/enack8s-app-config"]}]\n', out)
        self.assertNotIn("build_contexts", out)
        self.assertNotIn("enac-update-manifest", out)

    def test_several_images_get_org_and_repo_in_the_prefix(self):
        """Harbor projects are shared: without <org>/<repo>, `backend` replaces another app's image."""
        for contexts in (["backend", "frontend"], ["backend"]):
            cfg = self.cfg(contexts=contexts)
            self.assertEqual(gitlab.prefix(cfg), "enac-it-harbor.epfl.ch/epfl-enac-public/epfl-big/paper-clustering")
            self.assertIn(f"      build_contexts: [{', '.join(contexts)}]\n", gitlab.render_ci(cfg))
        self.assertEqual(gitlab.prefix(self.cfg(contexts=["a", "b"], registry="harbor-private")),
                         "enac-it-harbor.epfl.ch/epfl-enac/epfl-big/paper-clustering")

    def test_ghcr_uses_the_names_of_the_github_workflow(self):
        for contexts in ([".",], ["frontend", "backend"]):
            lab = self.cfg(contexts=contexts, registry="ghcr")
            hub = Config(org=lab.org, repo=lab.repo, contexts=contexts)
            self.assertEqual(gitlab.images(lab), [f"ghcr.io/{i}" for i in github.images(hub)])
        self.assertIn('"username_var": "GHCR_USERNAME", "password_var": "GHCR_TOKEN"', gitlab.render_ci(lab))

    def test_main_to_prod(self):
        out = gitlab.render_ci(self.cfg(main_to_prod=True))
        self.assertIn('  rules:\n    - if: $CI_COMMIT_BRANCH == "main"\n\ninclude:', out)
        self.assertNotIn("CI_COMMIT_TAG", out)
        self.assertTrue(out.endswith('enac-update-manifest:\n  rules:\n    - if: $CI_COMMIT_BRANCH == "main"\n'
                                     "      variables: { DEPLOY_ENV: prod }\n"))

    def test_every_key_is_an_input_of_the_component(self):
        """The component lives in another repository: its inputs at 0.6.0 are listed here."""
        known = {"org", "repo", "build_contexts", "chart_only", "image_name", "registries", "build_args",
                 "build_args_script", "lfs", "skip_vulnerability_scan", "reuse_unchanged_images",
                 "rescan_reused_images", "build_key_paths", "helm_chart_path", "helm_chart_repository",
                 "helm_chart_username_var", "helm_chart_password_var", "helm_chart_render_args",
                 "manifest_token_var", "create_pull_request"}
        full = self.cfg(contexts=["a", "b"], chart_path="helm", lfs=True, submodules=True, ignore_unfixed=True)
        chart = self.cfg(contexts=[], chart_path=".")
        for out in (gitlab.render_ci(full), gitlab.render_ci(chart)):
            block = out.split("    inputs:")[1].split("\nenac-")[0]
            self.assertEqual(set(re.findall(r"^      ([a-z_]+):", block, re.M)) - known, set())


class Check(unittest.TestCase):
    def test_check(self):
        self.assertEqual(core.check(Config(org="o", repo="r")), [])
        self.assertTrue(core.check(Config(org="", repo="r")))
        self.assertTrue(core.check(Config(org="o", repo="r", contexts=[])))
        self.assertTrue(core.check(Config(org="o", repo="r", contexts=[f"c{i}" for i in range(10)])))
        self.assertTrue(core.check(Config(org="o", repo="r", contexts=["a/api", "b/api"])))
        self.assertTrue(core.check(Config(org="o", repo="r", forge="")))
        self.assertTrue(core.check(Config(org="o", repo="r", forge="gitlab", registry="docker-hub")))
        self.assertEqual(core.check(Config(org="o", repo="r", forge="gitlab", branches=[], main_to_prod=True)), [])


class Detect(unittest.TestCase):
    def test_reads_the_repository(self):
        tmp, root = repo({
            "frontend/Dockerfile": "FROM nginx\n", "frontend/package.json": "{}",
            "frontend/node_modules/x/package.json": "{}",
            ".devcontainer/Dockerfile": "FROM ubuntu\n",
            "backend/Dockerfile": "FROM python\n", "backend/pyproject.toml": "", "backend/uv.lock": "",
            "helm/Chart.yaml": "apiVersion: v2\nname: my-app\n",
            ".lfsconfig": '[lfs]\n  url = "https://enac-it-git-lfs.epfl.ch/api/EPFL-ENAC/app-test"\n',
            ".gitmodules": "",
        })
        with tmp:
            found = core.detect(root)
        self.assertEqual((found.forge, found.owner, found.repo), ("github", "epfl-enac", "app-test"))
        self.assertEqual(found.contexts, ["backend", "frontend"])
        self.assertEqual((found.chart_path, found.chart_name), ("helm", "my-app"))
        self.assertTrue(found.lfs and found.enac_lfs and found.submodules)
        self.assertEqual(found.ecosystems, [("docker", "/backend"), ("docker", "/frontend"), ("npm", "/frontend"), ("uv", "/backend")])

    def test_remotes(self):
        for remote, want in (
            (GITLAB, ("gitlab", "epfl-enac", "app-test")),
            ("https://gitlab.epfl.ch/EPFL-ENAC/sub/group/site.git", ("gitlab", "epfl-enac", "site")),
            ("https://github.com/Other-Org/site", ("github", "other-org", "site")),
            ("https://example.org/a/b.git", ("", "a", "b")),
        ):
            tmp, root = repo({"Dockerfile": "FROM nginx\n", ".gitattributes": "*.png filter=lfs diff=lfs\n"}, remote=remote)
            with tmp:
                found = core.detect(root)
            self.assertEqual((found.forge, found.owner, found.repo), want)
            self.assertEqual(found.contexts, ["."])
            self.assertTrue(found.lfs and not found.enac_lfs)


class Cli(unittest.TestCase):
    def test_github_writes_three_files_then_changes_nothing(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            first = cli(root, "--yes", "--org", "epfl-luts")
            self.assertEqual(first.returncode, 0, first.stderr)
            for path in (github.DEPLOY, github.SCAN, github.DEPENDABOT):
                self.assertTrue((root / path).is_file(), path)
            self.assertEqual((root / github.DEPLOY).read_text(), github.render_deploy(Config(org="epfl-luts", repo="app-test")))
            again = cli(root, "--yes", "--org", "epfl-luts")
            self.assertEqual(again.returncode, 0)
            self.assertEqual(again.stdout.count("same "), 3)

    def test_gitlab_writes_one_file(self):
        tmp, root = repo({"api/Dockerfile": "FROM python\n", "web/Dockerfile": "FROM nginx\n"}, remote=GITLAB)
        with tmp:
            out = cli(root, "--yes", "--org", "epfl-big", "--branch", "dev")
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertFalse((root / ".github").exists())
            text = (root / gitlab.CI).read_text()
            self.assertIn("      build_contexts: [api, web]\n", text)
            self.assertIn('"prefix": "enac-it-harbor.epfl.ch/epfl-enac-public/epfl-big/app-test"', text)
            self.assertIn("no Dependabot", out.stdout)

    def test_forge_flag_wins_over_the_remote(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            out = cli(root, "--yes", "--org", "o", "--forge", "gitlab", "--main-to-prod", "--dry-run")
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("--- .gitlab-ci.yml (new)", out.stdout)
            self.assertIn("DEPLOY_ENV: prod", out.stdout)
            self.assertFalse((root / gitlab.CI).exists())

    def test_keeps_a_file_that_differs(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n", ".gitlab-ci.yml": "test:\n  script: [make test]\n"}, remote=GITLAB)
        with tmp:
            out = cli(root, "--yes", "--org", "o")
            self.assertEqual(out.returncode, 1)
            self.assertEqual((root / gitlab.CI).read_text(), "test:\n  script: [make test]\n")
            self.assertEqual(cli(root, "--yes", "--org", "o", "--force").returncode, 0)
            self.assertIn("org: o", (root / gitlab.CI).read_text())

    def test_errors(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            self.assertEqual(cli(root, "--yes").returncode, 2)  # no org
            self.assertEqual(cli(root, "--yes", "--org", "o", "--ignore-unfixed", "--no-scan").returncode, 2)
            self.assertEqual(cli(root).returncode, 2)  # no terminal, no --yes
        tmp, root = repo({"README.md": ""})
        with tmp:
            self.assertEqual(cli(root, "--yes", "--org", "o").returncode, 2)  # nothing to deploy
        tmp, root = repo({"Dockerfile": "FROM nginx\n"}, remote=None)
        with tmp:
            self.assertEqual(cli(root, "--yes", "--org", "o").returncode, 2)  # forge unknown
            self.assertEqual(cli(root, "--yes", "--org", "o", "--forge", "github", "--dry-run").returncode, 0)


if __name__ == "__main__":
    unittest.main()
