# deploy.yml reference

The reusable workflow that builds, scans, pushes and deploys an app. The
[README](../README.md) has the quick start; this page has every input, one
recipe per feature with a repository that uses it, and how the jobs fit
together.

## Inputs

| Input | Default | What it does |
| --- | --- | --- |
| `org` | required | org folder in the Argo repos (`<org>/<repo>/overlays/<env>`) |
| `repo` | required | app folder in the Argo repos, usually the repository name |
| `build_context` | `'["./"]'` | JSON array of directories holding a `Dockerfile`; one image each, up to 9. See [Several images](#several-images) |
| `image_name` | `repo` | image name for the root context only (`.` or `./`) |
| `chart_only` | `false` | build no image: publish the chart of `helm_chart_path` and write only its version into the overlays. For a repository with a chart and no `Dockerfile`. `org` and `repo` name the overlays to update, which can be those of another app |
| `registries` | | JSON array of registries and the Argo repos each one feeds. See [Several registries](#several-registries) |
| `registry`, `registry_path`, `registry_username` | `ghcr.io`, `""`, `github.actor` | single-registry form, used when `registries` is empty |
| `argo_repository` | `'["EPFL-ENAC/enack8s-app-config"]'` | Argo repos for the single-registry form |
| `build_args` | | extra `KEY=VALUE` build args, one per line, for every image. See [Build args](#build-args) |
| `build_args_script` | | shell run from the repo root in each build job; every stdout line is a build arg. For values that need the checkout (a version file, the commit date) |
| `reuse_unchanged_images` | `true` | re-tag the image already deployed on this branch when its inputs did not change; `false` rebuilds on every push. See [Reusing unchanged images](#reusing-unchanged-images) |
| `rescan_reused_images` | `true` | Trivy-scan a reused image too; set `false` only when [`registry-scan.yml`](registry-scan.md) covers the project. No effect when `skip_vulnerability_scan` is `true` |
| `build_key_paths` | | repo paths outside the contexts that must also trigger a rebuild, one per line |
| `skip_vulnerability_scan` | `false` | Trivy scans every image and a HIGH or CRITICAL finding blocks the rollout; `true` deploys without the scan. See [Vulnerability scan](#vulnerability-scan) |
| `scan_ignore_unfixed` | `false` | `true` lets the scan pass on a finding that has no fixed version yet. Use it only with [`registry-scan.yml`](registry-scan.md), which reports those findings |
| `helm_chart_path` | | chart directory to package and push. See [Publishing a Helm chart](#publishing-a-helm-chart) |
| `helm_chart_render_args` | | one smoke `helm template` per line, the line appended as arguments |
| `helm_chart_name`, `helm_chart_version` | | chart coordinates sent to the Argo repos; `helm_chart_version` is ignored when `helm_chart_path` is set |
| `create_pull_request` | `false` | on a tag, open a PR in the Argo repos instead of committing `prod` on `main` |
| `lfs`, `submodules` | `false` | `git lfs pull` after checkout, from GitHub's LFS store or the server in `.lfsconfig` (see [LFS and submodules](#lfs-and-submodules)); `true` or `recursive` for submodules |

Secrets:

| Secret | | |
| --- | --- | --- |
| `token` | required | dispatches to the Argo repos. `CD_TOKEN` is an org secret for EPFL-ENAC repositories; other orgs get it from ENAC-IT with the hosting agreement ([how to create or renew it](https://enac-it-wiki.epfl.ch/CD%20Token/)) |
| `private_key` | | SSH key passed as the `SSH_PRIVATE_KEY` build arg. See [Private dependencies](#private-dependencies) |
| `registry_token`, `registry_token_2` | | credentials of the first and second non-ghcr registry |

What a push deploys: `dev`, `test` and `stage` update the overlay of the
same name; a tag `v1.2.3` updates `prod`; any other branch builds and pushes
but touches no overlay.

## Recipes

Each recipe links a repository that uses it: real, current, and reviewed.

### One image

A `Dockerfile` at the repository root. The image is
`ghcr.io/<owner>/<org>/<repo>:<sha>`, for example
`ghcr.io/epfl-enac/epfl-luts/app-test:<sha>`.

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
    uses: EPFL-ENAC/epfl-enac-build-push-deploy-action/.github/workflows/deploy.yml@v5.1.0
    secrets:
      token: ${{ secrets.CD_TOKEN }}
    with:
      org: epfl-luts
      repo: app-test
      image_name: custom-api # optional: ghcr.io/epfl-enac/epfl-luts/custom-api instead of .../app-test
```

`image_name` in use:
[eesd-mmsdb](https://github.com/EPFL-ENAC/eesd-mmsdb/blob/HEAD/.github/workflows/deploy.yml),
[eso-opas](https://github.com/EPFL-ENAC/eso-opas/blob/HEAD/.github/workflows/deploy.yml).

### Several images

One directory per image, each with its `Dockerfile`. The image name is the
last path segment of the context, and the path becomes
`ghcr.io/<owner>/<org>/<repo>/<name>`; `image_name` does not apply.

```yml
    with:
      org: ethz-alice
      repo: arema
      build_context: '["./modules/auth", "./modules/organization", "./modules/projects", "./modules/router"]'
```

gives `ghcr.io/epfl-enac/ethz-alice/arema/auth:<sha>`, `.../organization`,
`.../projects` and `.../router`. In use:
[ALICE-ETHZ-AREMA](https://github.com/EPFL-ENAC/ALICE-ETHZ-AREMA/blob/HEAD/.github/workflows/deploy.yml),
[EML-Water-Portal](https://github.com/EPFL-ENAC/EML-Water-Portal/blob/HEAD/.github/workflows/deploy.yml),
[AddLidar](https://github.com/EPFL-ENAC/AddLidar/blob/HEAD/.github/workflows/deploy.yml).

> CAUTION: If a context is nested, make sure that the overlay uses the
> last path segment as the image name. `./backend/lidar-api` gives the
> image `lidar-api`, not `backend`. The manifest update skips an image
> name that the overlay does not list, and the run stays green.

The manifest update fails only when no image name matches. If some images
deploy and one does not, compare its name with the `images` entries of
your overlay. Then rename the overlay entry or move the directory.

### Several registries

Each image is built once, pushed to ghcr.io, then copied byte-identical
(same digest) to every other registry, and each registry's Argo repos get
the dispatch.

```yml
    secrets:
      token: ${{ secrets.CD_TOKEN }}
      registry_token: ${{ secrets.CUSTOM_REGISTRY_TOKEN }}
    with:
      org: epfl-luts
      repo: app-test
      build_context: '["./backend", "./frontend"]'
      registries: |
        [
          {"registry": "ghcr.io",
           "argo_repositories": ["EPFL-ENAC/enack8s-app-config"]},
          {"registry": "registry.example.com", "registry_path": "my-project",
           "registry_username": "deploy-bot",
           "argo_repositories": ["EPFL-ENAC/openshift-app-config"]}
        ]
```

| Field | Required | Meaning |
| --- | --- | --- |
| `registry` | yes | hostname |
| `registry_path` | no | path prefix for the image names |
| `registry_username` | no | login user, default `github.actor` |
| `argo_repositories` | no | Argo repos to update for this registry |

ghcr.io logs in with `GITHUB_TOKEN`; the first non-ghcr registry uses
`registry_token`, the second `registry_token_2`. In use (ghcr + quay-its,
enack8s + OpenShift):
[enac-ai-reviewer](https://github.com/EPFL-ENAC/enac-ai-reviewer/blob/HEAD/.github/workflows/deploy.yml).

### Private dependencies

A build that needs a private repository gets an SSH key as the
`SSH_PRIVATE_KEY` build arg. In use:
[lasur-ws](https://github.com/EPFL-ENAC/lasur-ws/blob/HEAD/.github/workflows/deploy.yml).

1. `ssh-keygen -t ed25519 -C "github-actions@github.com"` with no passphrase.
2. Add the public key as a **deploy key** of the private repository.
3. Store the private key, base64 on one line (`base64 -w 0`), as
   `SSH_PRIVATE_KEY` in your repository's Actions secrets, and pass it:

```yml
    secrets:
      token: ${{ secrets.CD_TOKEN }}
      private_key: ${{ secrets.SSH_PRIVATE_KEY }}
```

```dockerfile
RUN apt-get update && apt-get install -y openssh-client git
ARG SSH_PRIVATE_KEY
RUN mkdir -p /root/.ssh && \
    echo "${SSH_PRIVATE_KEY}" | base64 -d > /root/.ssh/id_ed25519 && \
    chmod 600 /root/.ssh/id_ed25519 && \
    echo "StrictHostKeyChecking no" >> /root/.ssh/config
# ... the steps that need the private repository ...
RUN rm -rf /root/.ssh/
```

A build arg persists in the image history: remove the key in the same stage,
or use a multi-stage build so the final image never held it.

### Build args

`build_args` reaches every Dockerfile in the matrix; one that declares no
matching `ARG` ignores it with a Docker warning. The usual one is the deploy
SHA, so a frontend can tag its error-tracker events with the exact release:

```yml
    with:
      build_context: '["./frontend", "./backend"]'
      build_args: |
        GIT_SHA=${{ github.sha }}
```

```dockerfile
ARG GIT_SHA=dev
ENV VITE_APP_VERSION=$GIT_SHA
```

```ts
Sentry.init({ release: `my-app@${import.meta.env.VITE_APP_VERSION}` })
```

For a value that needs the checkout, `build_args_script` runs in the build
job and every stdout line becomes a build arg. Derive it from the commit,
not the clock: the images build in parallel and must agree.

```yml
      build_args_script: sh scripts/app-version.sh
```

In use, with the script shared with the GitLab pipeline:
[co2-calculator](https://github.com/EPFL-ENAC/co2-calculator/blob/HEAD/scripts/app-version.sh).
Never pass credentials as build args: they stay readable in the image config
and layers.

A reused image keeps the build args of the commit that built it. With
`GIT_SHA=${{ github.sha }}`, an image whose context did not change reports
the SHA of its last build, which is the code that it runs. See
[Reusing unchanged images](#reusing-unchanged-images).

### Reusing unchanged images

On by default since v5.0.0. Every built image
carries the label `enac.build.key`: a sha256 over the git tree of its
context plus every path in `build_key_paths`. On the next push to the same
branch, an image whose key matches the one on `<image>:<branch>` is not
rebuilt: its digest is re-tagged with the new sha in about a second,
rescanned with today's Trivy DB (see [Vulnerability scan](#vulnerability-scan)),
and distributed as usual. The chart follows the same rule through an
`enac.build.key` annotation in `Chart.yaml`: unchanged, it keeps the version
already published for the branch, so the overlay line does not move. When
nothing changed at all, no dispatch is sent.

```yaml
    with:
      build_context: '["./frontend", "./backend", "./docs"]'
      build_key_paths: package.json
```

To rebuild on every push, as before v5.0.0, set
`reuse_unchanged_images: false`. Use the same line for one run to force a
rebuild, for example to get a base image that was patched upstream.

- A reused image keeps the build args it was built with: a version stamp
  read from a file outside the contexts (a root `package.json`) must be in
  `build_key_paths`, or a bump does not rebuild.
- Tag pipelines always rebuild. An image built before v3.6.0 carries no
  label, so its first push rebuilds it once.
- When every image is reused and the chart is unchanged, no dispatch is
  sent. A full re-run of that workflow then deploys nothing. To deploy
  again, re-run the failed run in the Argo repository, or set
  `reuse_unchanged_images: false` for one run.
- The overlay must reference images by digest. The `update_manifest`
  workflows of enack8s-app-config and openshift-app-config write digests.
- The run summary lists every image and the chart with the decision and
  both keys; the job is named `build <image>` or `reuse <image>`.
- The GitLab [build-push-deploy](https://gitlab.epfl.ch/EPFL-ENAC/build-push-deploy)
  component uses the same formula and label, so both paths recognise each
  other's images.

In use, through the GitLab component:
[co2-calculator](https://github.com/EPFL-ENAC/co2-calculator/blob/HEAD/.gitlab-ci.yml).

### Vulnerability scan

On by default since v5.0.0. Trivy scans each image for HIGH and CRITICAL
vulnerabilities. If Trivy reports one, the build job fails. The image is
then not copied to the other registries, it does not get the branch or
release tag, and the manifest update does not run.

A reused image is scanned too, with the Trivy database of the day. A
vulnerability that was published after the build thus blocks the next push.
`rescan_reused_images: false` stops that scan. Use it only if
[`registry-scan.yml`](registry-scan.md) scans your deployed tags.

If the scan blocks a rollout, you have these options:

| Situation | What to do |
| --- | --- |
| A fixed version exists | update the package or the base image, then push |
| The base image was patched under the same tag, and the image is reused | set `reuse_unchanged_images: false` for one run to rebuild |
| No fix exists, and you accept the risk | add the CVE ID to a `.trivyignore` file at the repository root |
| No fix exists for many findings, and [`registry-scan.yml`](registry-scan.md) runs each week | set `scan_ignore_unfixed: true` |
| You must deploy now | set `skip_vulnerability_scan: true`, and remove it after the fix |

> CAUTION: Do not set `scan_ignore_unfixed: true` without the weekly scan.
> The deploy then passes on a finding that has no fix, and nothing reports
> it.

With `scan_ignore_unfixed: true`, the deploy stops only on a finding that
you can fix. The weekly scan reports each finding, with or without a fix,
as a code scanning alert.

The scan reads `.trivyignore` and `trivy.yaml` from the repository root,
for a built image and for a reused image.

In use:
[alicelandings](https://github.com/EPFL-ENAC/alicelandings/blob/HEAD/.github/workflows/deploy.yml),
[lasur-ws](https://github.com/EPFL-ENAC/lasur-ws/blob/HEAD/.github/workflows/deploy.yml).

### Publishing a Helm chart

```yaml
    with:
      build_context: '["./frontend", "./backend"]'
      helm_chart_name: my-app
      helm_chart_path: ./helm
      helm_chart_render_args: |
        --set backend.existingSecret.name=ci-existing-secret
        --set backend.existingSecret.enabled=false --set backend.secrets.JWT_HMAC_KEY=x
```

The chart is rendered once per line of `helm_chart_render_args` (all must
succeed), packaged and pushed. A SemVer tag `vX.Y.Z[-pre]` publishes chart
`X.Y.Z[-pre]` with `appVersion` set to the tag, so the chart names the app
release it holds. Another tag publishes `1.0.<run number>` with a warning;
`stage` publishes `1.0.<run number>-rc`, other branches `-dev`. The chart is
pushed to `oci://ghcr.io/<repository>/helm`. The job runs
beside the image builds; only the manifest update waits for it, and
receives the version as `helm_chart_version`. In use:
[co2-calculator](https://github.com/EPFL-ENAC/co2-calculator/blob/HEAD/helm).

### LFS and submodules

```yml
    with:
      lfs: true
      submodules: recursive
```

`lfs: true` runs `git lfs pull` **after** checkout. Where the files come from
depends on the repository's `.lfsconfig`:

| `.lfsconfig` | LFS store | Secrets |
| --- | --- | --- |
| none | **GitHub's** LFS store (`github.com/<repo>.git/info/lfs`) | none: checkout's token |
| `url = "https://enac-it-git-lfs.epfl.ch/api/<org>/<repo>"` | **ENAC-IT's** [Git LFS server](https://enac-it-wiki.epfl.ch/Git%20LFS%20server%20%40ENAC-IT/) | none: grant `id-token: write` to the calling job |

For ENAC-IT's server, grant `id-token: write` to the calling job. The build
job then asks GitHub for a token that says which repository and ref the run
belongs to (OIDC), and sends it to the server. No secret is needed:

```yml
jobs:
  deploy:
    permissions:
      contents: read
      packages: write
      id-token: write
    uses: EPFL-ENAC/epfl-enac-build-push-deploy-action/.github/workflows/deploy.yml@v5.1.0
    with:
      lfs: true
```

The token lives 5 minutes. It covers the pull and a `build_args_script` that
reuses the LFS header immediately after. With this token, the job writes the
LFS files of its own repository from `main`, `dev` or `stage`. It reads the
LFS files of every repository of the same organization, so a site can pull
the photos of its data repository. The rules are in
[enac-lfs-proxy](https://github.com/EPFL-ENAC/enac-lfs-proxy#-tokens-oidc).

Without `id-token: write`, the job stops with an error naming the server.
A fork pull request gets no token. git-lfs talks
HTTP/1.1 to a self-hosted server. ENAC-IT's load balancer, HTTP/2 by default,
closes an HTTP/2 connection after about 1,000 frames from the client. git-lfs's
Go client sends a flow-control frame every ~4 KB, so over HTTP/2 its downloads
break after a few MB with "LFS: unexpected EOF"
([enack8s-core-config#23](https://github.com/EPFL-ENAC/enack8s-core-config/issues/23)).
On your own machine, set it once:

```bash
git config --global http.https://enac-it-git-lfs.epfl.ch/.version HTTP/1.1
```

> **Before this version**, `lfs: true` was `actions/checkout`'s own option. It
> fetches LFS before the working tree exists, so it never reads `.lfsconfig`
> and **always asked GitHub's store**: repositories on ENAC-IT's server failed
> with 404 "Object does not exist on the server".

#### No standard way to serve LFS files (yet)

Repositories that keep files in LFS ship them in very different ways. Until
we settle on one, this is the range in use, from build time to by hand:

| How the files reach users | Example | LFS store | How |
| --- | --- | --- | --- |
| **In the image**, pulled at build | [hobel-iaqdb](https://github.com/EPFL-ENAC/hobel-iaqdb) | GitHub's | `lfs: true`, no `.lfsconfig` |
| **In the image**, pulled at build | [eesd-modern-masonry-walls-db](https://github.com/EPFL-ENAC/eesd-modern-masonry-walls-db) (specimen photos, served by nginx) | ENAC-IT's | `lfs: true` + `id-token: write` |
| **At runtime**, by the app | [eesd-mmsdb](https://github.com/EPFL-ENAC/eesd-mmsdb) | ENAC-IT's | the deploy skips LFS (`GIT_LFS_SKIP_SMUDGE: 1`); the backend downloads objects with `LFS_USERNAME` / `LFS_PASSWORD` (`backend/api/config.py`). An app that reads at runtime can use the read-only Keycloak client `lfs:EPFL-ENAC` instead: see the [wiki](https://enac-it-wiki.epfl.ch/Git%20LFS%20server%20%40ENAC-IT/) |
| **On S3**, uploaded by hand | [sxl-recrete-atlas](https://github.com/EPFL-ENAC/sxl-recrete-atlas) | ENAC-IT's | `make cdn` pushes `public/images` (with WebP versions) to an `s3.epfl.ch` bucket with `s3cmd`; the image carries none |
| **Not served**: LFS holds inputs only | [bluecity-viz](https://github.com/EPFL-ENAC/bluecity-viz) (processing data; the data it ships are plain git files), backup-gbdi (an archive, no CI) | ENAC-IT's | no `lfs` |

Each has its trade-off: image size and build-time download (in the image),
credentials in the running app (runtime), a manual step that can drift
from the repository (S3).

In use:

- GitHub's store, files in the image:
  [hobel-iaqdb](https://github.com/EPFL-ENAC/hobel-iaqdb/blob/dev/.github/workflows/deploy.yml).
- ENAC-IT's server, files in the image:
  [eesd-modern-masonry-walls-db](https://github.com/EPFL-ENAC/eesd-modern-masonry-walls-db/blob/dev/.github/workflows/deploy.yml)
  (specimen photos).
- ENAC-IT's server, files **not** in the image, so no `lfs: true`:
  eesd-mmsdb (its deploy sets `GIT_LFS_SKIP_SMUDGE: 1`; the backend reads
  the server at runtime), bluecity-viz, sxl-recrete-atlas (images on S3).

LFS files inside submodules are not pulled. `submodules: true` was used by
tech4dev-hosm until it
[replaced its submodule with a released tarball](https://github.com/EPFL-ENAC/tech4dev-hosm/commit/67b35a7f1561d52cdeadb66f51bb38d39f7b941b)
(2026-05-05); its parent commit shows the setup.

## How it works

```
define-matrix ─┬─ build <image> (one job per build context, in parallel) ─┐
               └─ publish-chart (optional) ───────────────────────────────┴─ update-manifest
```

1. **define-matrix** (~5 s): computes the build contexts, the registry
   targets and the Argo repos. It also computes each image's build key and,
   with reuse on, reads the key of the image currently tagged with this
   branch on ghcr.
2. **build \<image\>**, one job per context, in parallel: builds with
   BuildKit and pushes `:sha` to ghcr.io with the key as a label, or re-tags
   the existing digest; scans with Trivy (unless `skip_vulnerability_scan`); copies the sha tag to every other
   registry with [crane](https://github.com/google/go-containerregistry/blob/main/cmd/crane/README.md);
   applies the branch or release tags; uploads the image data.
3. **publish-chart** (with `helm_chart_path`): renders, packages and pushes
   the chart, or keeps the published version when the chart is unchanged.
4. **update-manifest**: one dispatch per Argo repo with the digests, tags
   and chart version; the receiver runs
   [`scripts/update-manifest.sh`](update-manifest.md). Skipped when
   everything was reused.

ghcr.io is the source of truth; every other registry holds an exact copy of
the scanned image.

### Layer cache

Layers are cached on ghcr next to the image, under `<image>:buildcache`
(`type=registry, mode=max`), so a dependency install layer (npm, uv, pip) is
reused as long as the lockfile above it is unchanged. Keep per-commit
values (`ARG GIT_SHA`, version stamps) **below** the dependency install in
the Dockerfile: BuildKit folds ENV and ARG into the cache key of every later
RUN, and a value that changes on every commit above `npm ci` reinstalls
everything on every push. BuildKit cache mounts
(`RUN --mount=type=cache,...`) help local builds only; hosted runners start
empty.

Tools (crane, Trivy) are installed version-pinned with hardcoded checksums:
nothing runs from a live apt repo or a third-party action at run time.
