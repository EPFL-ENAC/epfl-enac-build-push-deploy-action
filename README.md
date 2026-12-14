# EPFL ENAC-IT Continuous Deployment

Reusable GitHub Actions workflows that take an app from a push to a running
pod on ENAC's clusters: build the images, scan them, push them to the
registries, publish the Helm chart, and point the Argo CD overlay at the new
digests. Works for EPFL-ENAC repositories and for other organizations'.

## The three workflows

| Workflow | Use it when | Docs |
| --- | --- | --- |
| **`deploy.yml`** | every push to `dev`, `test`, `stage` or a `v*` tag should deploy that environment | [reference](docs/deploy.md) |
| **`registry-scan.yml`** | you want a weekly Trivy scan of the images already deployed, with code scanning alerts per finding | [setup](docs/registry-scan.md) |
| **`mirror-to-gitlab.yml`** | a branch deploys from gitlab.epfl.ch and GitHub must push it there after every merge | [setup](docs/mirror-to-gitlab.md) |

## Quick start

Install the setup command one time. It needs
[uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv tool install git+https://gitlab.epfl.ch/EPFL-ENAC/setup-enac-ci
```

Then run it from the root of your repository:

```bash
setup-enac-ci
```

The command reads the repository (Dockerfiles, Helm chart, Git LFS,
dependency files) and asks for your org and the branches that deploy. It
shows each file and writes it after you confirm. It works for a repository
on GitHub and for a repository on gitlab.epfl.ch:

| Repository on | Files |
| --- | --- |
| GitHub | `deploy.yml`, `registry-scan.yml` (weekly scan of the deployed images) and `dependabot.yml` |
| gitlab.epfl.ch | `.gitlab-ci.yml`, with the [build-push-deploy](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy) component |

The command lives in its own repository. Its flags and its questions are in the
[README of setup-enac-ci](https://gitlab.epfl.ch/EPFL-ENAC/setup-enac-ci#readme).

To write the file by hand: a `Dockerfile` at the root of your repository,
and this file as `.github/workflows/deploy.yml`:

```yml
# https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action#readme
name: deploy

'on':
  push:
    branches: [dev, test, stage]
    tags: ['v*.*.*']

jobs:
  deploy:
    permissions:
      contents: read
      packages: write
    uses: EPFL-ENAC/epfl-enac-build-push-deploy-action/.github/workflows/deploy.yml@v5.2.1
    secrets:
      token: ${{ secrets.CD_TOKEN }}
    with:
      org: epfl-luts # your org
      repo: app-test # your app name, usually the repository name
```

A push to `dev` builds `ghcr.io/epfl-enac/epfl-luts/app-test:<sha>`, scans
it, and updates `epfl-luts/app-test/overlays/dev` in enack8s-app-config;
`test` and `stage` do the same for their overlay; a tag `v1.2.3` updates
`prod`. `CD_TOKEN` is already an org secret for EPFL-ENAC repositories. For
another organization, ENAC-IT creates one with the hosting agreement:
[Create or Renew a CD Token](https://enac-it-wiki.epfl.ch/CD%20Token/).

The scan is Trivy: a HIGH or CRITICAL finding stops the deploy. See
[Vulnerability scan](docs/deploy.md#vulnerability-scan) for what to do then.
On the next push, an image whose directory did not change is not rebuilt:
see [Reusing unchanged images](docs/deploy.md#reusing-unchanged-images).

Several images, other registries, private dependencies, build args, a Helm
chart: [docs/deploy.md](docs/deploy.md). A file to copy:
[example_workflow.yml](example_workflow.yml).

Large files in Git LFS: add `lfs: true`. For ENAC-IT's LFS server (a
`.lfsconfig` that points to `enac-it-git-lfs.epfl.ch`), also grant
`id-token: write` to the job. No LFS secret is needed:
[LFS and submodules](docs/deploy.md#lfs-and-submodules).

## Documentation map

| Read this | When |
| --- | --- |
| [setup-enac-ci](https://gitlab.epfl.ch/EPFL-ENAC/setup-enac-ci#readme) | writing the pipeline files of a new repository with one command, on GitHub or GitLab |
| [deploy.yml reference](docs/deploy.md) | inputs, secrets, multi-image, multi-registry, build args, reuse, scan, chart |
| [Upgrading to v5](docs/migrating-to-v5.md) | moving a caller from v4 to v5: the scan and image reuse are on by default |
| [update-manifest](docs/update-manifest.md) | what the Argo repos receive, what the receiver does, compatibility guarantees |
| [Mirroring a branch to GitLab](docs/mirror-to-gitlab.md) | setting up `mirror-to-gitlab.yml`: deploy key, protected branch, host key |
| [Scheduled registry scan](docs/registry-scan.md) | setting up `registry-scan.yml` |
| [Deploying from GitLab](https://github.com/EPFL-ENAC/enack8s-app-config/blob/main/docs/gitlab-ci.md) | how the GitHub and GitLab deploy paths fit together: runners, credentials, trust rules |
| [Migrate a deploy to GitLab](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy/-/blob/main/docs/migrate-from-github.md) | moving one branch of your app to gitlab.epfl.ch: before/after, what changes, the steps |
| [build-push-deploy component](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy) | the GitLab CI port of `deploy.yml` and [what it still lacks](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy/-/work_items/1) |
| [enack8s-app-config README](https://github.com/EPFL-ENAC/enack8s-app-config#readme) | onboarding an app on the cluster: overlays, secrets, namespaces |
| [Architecture](docs/architecture.md) | how the jobs fit together and why |

## Versions and compatibility

Pin a tag (`@v5.2.1`); see [CHANGELOG.md](CHANGELOG.md). Minor versions
add inputs and never change what an existing call does. A change of a
default is a major version. The manifest
payload is stable since v3.0, and the Argo repos accept every past form of
it: see [Compatibility](docs/update-manifest.md#compatibility). Upgrading
from 3.1.0 or earlier: [docs/migrating-from-3.1.md](docs/migrating-from-3.1.md).

v5.0.0 changes two defaults of `deploy.yml`: the Trivy scan runs, and an
unchanged image is reused. A caller that set neither input gets both. To
keep the v4 behavior, or to prepare a caller, read
[Upgrading to v5](docs/migrating-to-v5.md). v5.0.0 also removes the root
`action.yml`, which never worked.

v4.0.0 changes only `registry-scan.yml`: findings become code scanning
alerts, and its callers replace `issues: write` with
`security-events: write` and `actions: read`. Callers of `deploy.yml`
and `mirror-to-gitlab.yml` bump the tag with no other change.

v4.3.0 is the one minor version that removes inputs: the `lfs_username`
and `lfs_password` secrets of `deploy.yml`. A caller that passes them
removes them and grants `id-token: write` to its job. See
[CHANGELOG.md](CHANGELOG.md).
