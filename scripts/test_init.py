#!/usr/bin/env python3
"""Tests of scripts/init.py. Standard library only: python3 scripts/test_init.py"""
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("init", HERE / "init.py")
init = importlib.util.module_from_spec(spec)
sys.modules["init"] = init
spec.loader.exec_module(init)


def repo(files, remote="git@github.com:EPFL-ENAC/app-test.git"):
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
    return subprocess.run([sys.executable, str(HERE / "init.py"), "--dir", str(root), *args],
                          capture_output=True, text=True)


class Render(unittest.TestCase):
    def test_quick_start_matches_the_readme(self):
        """The generated deploy.yml of the simplest repository is the README quick start."""
        readme = (HERE.parent / "README.md").read_text()
        block = re.search(r"```yml\n(.*?)```", readme, re.S).group(1)
        block = re.sub(r" +# your .*", "", block)
        got = init.render_deploy(init.Config(org="epfl-luts", repo="app-test"))
        self.assertEqual(got, block)

    def test_pins_are_the_release_of_the_docs(self):
        readme = (HERE.parent / "README.md").read_text()
        self.assertIn(f"deploy.yml{init.REF}", readme)

    def test_several_images_chart_lfs(self):
        cfg = init.Config(org="epfl", repo="app", contexts=["./frontend", "./backend/api"], branches=["dev"],
                          chart_path="./helm", chart_name="app", lfs=True, enac_lfs=True, ignore_unfixed=True)
        out = init.render_deploy(cfg)
        self.assertIn("    branches: [dev]\n", out)
        self.assertIn("      id-token: write", out)
        self.assertIn("""      build_context: '["./frontend", "./backend/api"]'\n""", out)
        self.assertIn("      helm_chart_name: app\n      helm_chart_path: ./helm\n      lfs: true\n", out)
        self.assertIn("      scan_ignore_unfixed: true", out)
        self.assertNotIn("chart_only", out)

    def test_every_key_is_an_input_of_deploy_yml(self):
        workflow = (HERE.parent / ".github/workflows/deploy.yml").read_text()
        inputs = set(re.findall(r"^      ([a-z_]+):", workflow.split("    secrets:")[0], re.M))
        cfg = init.Config(org="o", repo="r", contexts=["./a", "./b"], chart_path="./helm", chart_name="c",
                          lfs=True, enac_lfs=True, submodules=True, ignore_unfixed=True)
        chart = init.Config(org="o", repo="r", contexts=[], chart_path="./", chart_name="c")
        for out in (init.render_deploy(cfg), init.render_deploy(chart)):
            keys = set(re.findall(r"^      ([a-z_]+):", out.split("    with:")[1], re.M))
            self.assertTrue(keys, out)
            self.assertEqual(keys - inputs, set())

    def test_github_lfs_needs_no_token(self):
        out = init.render_deploy(init.Config(org="o", repo="r", lfs=True))
        self.assertIn("lfs: true", out)
        self.assertNotIn("id-token", out)

    def test_chart_only(self):
        cfg = init.Config(org="o", repo="r", contexts=[], chart_path="./", chart_name="conf")
        self.assertIn("      chart_only: true\n", init.render_deploy(cfg))
        self.assertNotIn(init.SCAN, init.plan(cfg, True, True, True))

    def test_scan_images_follow_the_naming_of_deploy(self):
        cfg = init.Config(org="epfl", repo="app", owner="epfl-enac", contexts=["./", "./backend/api"])
        self.assertIn("""images: '["epfl-enac/epfl/app","epfl-enac/epfl/app/api"]'""", init.render_scan(cfg))

    def test_dependabot(self):
        cfg = init.Config(org="o", repo="r", ecosystems=[("docker", "/"), ("npm", "/frontend")])
        out = init.render_dependabot(cfg)
        self.assertEqual(out.count("package-ecosystem"), 3)
        self.assertLess(out.index("github-actions"), out.index("docker"))
        self.assertIn("  - package-ecosystem: npm\n    directory: /frontend\n", out)

    def test_check(self):
        self.assertEqual(init.check(init.Config(org="o", repo="r")), [])
        self.assertTrue(init.check(init.Config(org="", repo="r")))
        self.assertTrue(init.check(init.Config(org="o", repo="r", contexts=[])))
        self.assertTrue(init.check(init.Config(org="o", repo="r", contexts=[f"./c{i}" for i in range(10)])))
        self.assertTrue(init.check(init.Config(org="o", repo="r", contexts=["./a/api", "./b/api"])))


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
            found = init.detect(root)
        self.assertEqual((found.owner, found.repo), ("epfl-enac", "app-test"))
        self.assertEqual(found.contexts, ["./backend", "./frontend"])
        self.assertEqual((found.chart_path, found.chart_name), ("./helm", "my-app"))
        self.assertTrue(found.lfs and found.enac_lfs and found.submodules)
        self.assertEqual(found.ecosystems, [("docker", "/backend"), ("docker", "/frontend"), ("npm", "/frontend"), ("uv", "/backend")])

    def test_root_dockerfile_and_https_remote(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n", ".gitattributes": "*.png filter=lfs diff=lfs\n"},
                         remote="https://github.com/Other-Org/site")
        with tmp:
            found = init.detect(root)
        self.assertEqual((found.owner, found.repo, found.contexts), ("other-org", "site", ["./"]))
        self.assertTrue(found.lfs and not found.enac_lfs)


class Cli(unittest.TestCase):
    def test_yes_writes_three_files_then_changes_nothing(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            first = cli(root, "--yes", "--org", "epfl-luts")
            self.assertEqual(first.returncode, 0, first.stderr)
            for path in (init.DEPLOY, init.SCAN, init.DEPENDABOT):
                self.assertTrue((root / path).is_file(), path)
            self.assertEqual((root / init.DEPLOY).read_text(), init.render_deploy(init.Config(org="epfl-luts", repo="app-test")))
            again = cli(root, "--yes", "--org", "epfl-luts")
            self.assertEqual(again.returncode, 0)
            self.assertEqual(again.stdout.count("same "), 3)

    def test_yes_keeps_a_file_that_differs(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n", ".github/workflows/deploy.yml": "name: mine\n"})
        with tmp:
            out = cli(root, "--yes", "--org", "o")
            self.assertEqual(out.returncode, 1)
            self.assertEqual((root / init.DEPLOY).read_text(), "name: mine\n")
            self.assertEqual(cli(root, "--yes", "--org", "o", "--force").returncode, 0)
            self.assertIn("org: o", (root / init.DEPLOY).read_text())

    def test_dry_run_writes_nothing(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            out = cli(root, "--yes", "--org", "o", "--dry-run")
            self.assertEqual(out.returncode, 0)
            self.assertIn("name: deploy", out.stdout)
            self.assertFalse((root / ".github").exists())

    def test_errors(self):
        tmp, root = repo({"Dockerfile": "FROM nginx\n"})
        with tmp:
            self.assertEqual(cli(root, "--yes").returncode, 2)  # no org
            self.assertEqual(cli(root, "--yes", "--org", "o", "--ignore-unfixed", "--no-scan").returncode, 2)
            self.assertEqual(cli(root).returncode, 2)  # no terminal, no --yes
        tmp, root = repo({"README.md": ""})
        with tmp:
            self.assertEqual(cli(root, "--yes", "--org", "o").returncode, 2)  # nothing to deploy


if __name__ == "__main__":
    unittest.main()
