# Set up the deploy pipeline with setup-enac-ci

`setup-enac-ci` is a command that writes the deploy pipeline of a
repository. It reads the repository, asks a few questions, and shows each
file before it writes. Use it for a new repository, on gitlab.epfl.ch or
on GitHub.

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/)
and git.

```bash
uv tool install git+https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action
```

The command `setup-enac-ci` is then on your `PATH`. To get a newer
version, run `uv tool upgrade setup-enac-ci`.

## Run

Go to the root of your repository, then start the command:

```bash
cd my-app
setup-enac-ci
```

The command writes nothing before you confirm. If a file already exists,
the command shows the difference and asks before it replaces the file.

## What it writes

The command reads the `origin` remote to know where the pipeline runs.

| Repository on | File | What the file does |
| --- | --- | --- |
| gitlab.epfl.ch | `.gitlab-ci.yml` | includes the [build-push-deploy](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy) component: build, scan, push, deploy |
| GitHub | `.github/workflows/deploy.yml` | calls [`deploy.yml`](deploy.md): build, scan, push, deploy |
| GitHub | `.github/workflows/registry-scan.yml` | scans the deployed images each week: [registry-scan](registry-scan.md) |
| GitHub | `.github/dependabot.yml` | opens a pull request each week for the updates, also for a new release of the two workflows |

Each file pins the newest release of the pipeline. GitLab has no
Dependabot and no weekly scan of the registry, so the command writes one
file there.

## What it reads and what it asks

The command finds these items in the repository:

- each `Dockerfile`, which becomes one image
- a Helm chart (`Chart.yaml`)
- Git LFS, on the store of the forge or on ENAC-IT's server
- submodules, and the dependency files for Dependabot

It then asks these questions:

| Question | Default |
| --- | --- |
| The org folder of your overlay (`<org>/<repo>/overlays/<env>`) | none: you type it |
| The app folder of your overlay | the repository name |
| The directories that become an image | each `Dockerfile` found |
| The branches that deploy | `dev`, `test` and `stage`, and a tag `v1.2.3` for prod |
| GitLab: the registry | Harbor, public on the EPFL network |
| GitLab: `main` deploys to prod, with no other environment | no |
| GitHub: the files to write | all three |

On GitLab with more than one image, the command adds `<org>/<repo>` to the
registry prefix. All the apps share one Harbor project. Without that
suffix, your `backend` image replaces the `backend` image of a different
app.

## Run with no question

`--yes` takes the flags and the items that the command finds. Use it in a
script, or to see the result first with `--dry-run`:

```bash
setup-enac-ci --yes --org epfl-luts --dry-run
```

| Flag | Effect |
| --- | --- |
| `--org`, `--repo` | the overlay folder. `--org` is necessary with `--yes` |
| `--context DIR` | a directory with a `Dockerfile`. Repeat the flag for more than one |
| `--branch dev` | a branch that deploys. Repeat the flag for more than one |
| `--forge github` or `gitlab` | where the pipeline runs, if the `origin` remote is not the answer |
| `--registry` | GitLab: `harbor-public`, `harbor-private` or `ghcr` |
| `--main-to-prod` | GitLab: `main` deploys to prod |
| `--no-scan`, `--no-dependabot`, `--no-deploy` | GitHub: do not write that file |
| `--ignore-unfixed` | GitHub: see [Vulnerability scan](deploy.md#vulnerability-scan) |
| `--no-lfs` | do not pull the Git LFS files |
| `--force` | with `--yes`, replace a file that is different |
| `--dry-run` | print the files and write nothing |

With `--yes`, the exit code is 0 if each file is written or already
correct. It is 1 if a file is different and `--force` is not set, and 2
for an error.

## After the command

The command prints the steps that it cannot do for you. The usual steps
are these:

1. If the app is new, ask ENAC-IT for the overlay of the app in
   [enack8s-app-config](https://github.com/EPFL-ENAC/enack8s-app-config#readme).
2. On GitLab, protect each branch that deploys and the `v*` tags, and set
   Auto DevOps to off.
3. Commit the files and push to a branch that deploys.
4. Make sure that the pipeline is green.

The [Continuous Deployment](https://enac-it-wiki.epfl.ch/Continuous%20Deployment/)
page of the wiki gives the full GitLab setup.
