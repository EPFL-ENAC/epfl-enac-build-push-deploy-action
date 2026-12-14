# Changelog

All notable changes to EPFL ENAC-IT Continuous Deployment Action will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [5.2.1] - 2026-12-14

### Changed

- `setup-enac-ci` moved to its own repository, [EPFL-ENAC/setup-enac-ci](https://gitlab.epfl.ch/EPFL-ENAC/setup-enac-ci) on gitlab.epfl.ch, because it writes pipelines for GitLab and for GitHub. The install line is `uv tool install git+https://gitlab.epfl.ch/EPFL-ENAC/setup-enac-ci`. The workflows do not change.
- `setup-enac-ci` 1.0.0 takes `dependabot.yml` from the code of [dependabot-squash](https://github.com/EPFL-ENAC/dependabot-squash), so the two commands write the same file.

### Removed

- The `setup-enac-ci` package (`src/`, `tests/`, `pyproject.toml`, `docs/setup.md`). The install line of v5.2.0, with the address of this repository, does not work after this release. If you installed the command with that line, run `uv tool uninstall setup-enac-ci`, then use the new install line.

## [5.2.0] - 2026-12-14

### Added

- `setup-enac-ci`, an installable command: `uv tool install git+https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action`, then `setup-enac-ci` in a repository. It replaces `scripts/init.py`. See `docs/setup.md`.
- `setup-enac-ci` also sets up a repository on gitlab.epfl.ch. It writes a `.gitlab-ci.yml` that includes the build-push-deploy component, with the registry choice of the wiki (Harbor public, Harbor private, ghcr) and the `main` to prod override. With more than one image, it adds `<org>/<repo>` to the registry prefix.
- The files that `setup-enac-ci` writes pin the newest release of the same major version, read from the tags at run time.

### Removed

- `scripts/init.py`. The `uv run <URL>` line of v5.1.0 continues to work, because it pins the tag.

## [5.1.0] - 2026-12-14

### Added

- `scripts/init.py`, a setup script for a new caller. It reads the repository (Dockerfiles, Helm chart, Git LFS, dependency files), asks for the org and the branches, and writes `deploy.yml`, `registry-scan.yml` and `dependabot.yml`. It shows a diff and asks before it changes a file that exists. Run it with `uv run <raw URL of the script>`. `--yes --org <org>` runs it with no question. See the README quick start.
- `deploy.yml` input `scan_ignore_unfixed` (default `false`). With `true`, the scan passes on a HIGH or CRITICAL finding that has no fixed version yet (Trivy `--ignore-unfixed`). It is for a caller that runs `registry-scan.yml`, which reports those findings as alerts. A caller without the input runs as before.
- `deploy.yml` input `chart_only` (default `false`). With `true`, no image is built: the workflow publishes the chart of `helm_chart_path` and writes only the chart version into the overlays. It is for a repository that holds a chart and no `Dockerfile`. `org` and `repo` name the overlays to update, so such a repository can update the overlays of another app. A caller without `chart_only` runs as before. Same input as `build-push-deploy` 0.5.0 on GitLab.

## [5.0.0] - 2026-12-14

Callers: read [Upgrading to v5](docs/migrating-to-v5.md).

### Changed

- **Breaking**: `deploy.yml` runs the Trivy scan by default (`skip_vulnerability_scan` defaults to `false`). A HIGH or CRITICAL finding fails the build job, and nothing is deployed. The default was `true` since 3.0.4, but the README said that a push scans the image. To deploy without the scan, set `skip_vulnerability_scan: true`.
- **Breaking**: `deploy.yml` reuses an unchanged image by default (`reuse_unchanged_images` defaults to `true`). An image whose build context and `build_key_paths` did not change since the last push on the branch is re-tagged, not rebuilt. It keeps the build args of the commit that built it. To rebuild on every push, set `reuse_unchanged_images: false`.
- A reused image is scanned again on each push. `rescan_reused_images` was already `true` by default, but it had no effect without the scan.
- The scan of a reused image reads `.trivyignore` and `trivy.yaml` from the repository, as the scan of a built image does. Before, that job had no checkout, so the scan ignored the two files.
- `docs/architecture.md` described the 3.0 pipeline (a push job, the GitHub Actions cache). It now gives the reasons behind the current design and links to `docs/deploy.md` for the sequence of the jobs.

### Added

- `docs/migrating-to-v5.md`: what changes for a caller, how to keep the v4 behavior, how to prepare for the scan and for image reuse.
- `docs/deploy.md`: a "Vulnerability scan" section. It lists the options for a rollout that the scan blocks.
- `docs/deploy.md`: a caution for nested build contexts. The image name is the last path segment, and the manifest update skips a name that the overlay does not list.

### Fixed

- `example_workflow.yml` used `deploy.yml@v3`, a ref that does not exist. It now pins a release tag, and the README links to it.

### Removed

- The root `action.yml`, with `event.json` and the `make run` target. The file had no `using:` key and called a reusable workflow from a step, so it never worked. No EPFL-ENAC repository used it.

## [4.3.0] - 2026-12-09

### Added

- `deploy.yml` pulls from ENAC-IT's Git LFS server without a secret. The calling job grants `id-token: write`. The build job then asks GitHub for a token with the audience `enac-lfs` (OIDC) and sends it as the LFS password. The server (enac-lfs-proxy) accepts it to read every LFS repository of the caller's organization, and to write the caller's own repository from `main`, `dev` or `stage`.

### Changed

- The build job of `deploy.yml` no longer sets its own `permissions`. It takes those of the calling job, because a fixed list with `id-token: write` fails every caller that does not grant it. A caller that grants only `contents: read` and `packages: write` gets the same as before. A caller that grants more, or sets no `permissions`, now passes that to the build job.

### Removed

- The `lfs_username` and `lfs_password` secrets of `deploy.yml`. They held the full-access token of ENAC-IT's LFS server, which can read and write every repository. A caller that still passes them gets an error from GitHub at start: remove them and grant `id-token: write`. Only eesd-modern-masonry-walls-db passed them, and EPFL-ENAC/eesd-modern-masonry-walls-db#127 moves it to the token.

## [4.2.0] - 2026-11-18

### Added

- `mirror-to-gitlab.yml` mirrors tags. When the caller runs on a tag push (`github.ref_type == 'tag'`), it pushes `refs/tags/<tag>` to GitLab instead of creating a branch named after the tag. The tag is pushed as itself, so an annotated tag stays annotated, and never with `--force`: the same tag on the same commit is a no-op, on another commit the job fails. The `branch` input is ignored on a tag push. Branch pushes are unchanged. To mirror release tags, add `tags: ["v*.*.*"]` to the caller's `on.push` and, on the GitLab project, allow the deploy key to create protected tags.

## [4.1.0] - 2026-11-18

### Changed

- `deploy.yml` publishes the Helm chart of a SemVer tag (`vX.Y.Z` or `X.Y.Z`, optional `-prerelease`) as `X.Y.Z[-prerelease]`, with `appVersion` set to the tag, instead of `1.0.<run_number>`. A chart version now names the app release it holds. A tag that is not SemVer keeps `1.0.<run_number>` and logs a warning. Branch builds are unchanged. The rule lives inline in the "Chart version" step, between `chart-version-rule` markers, and `scripts/test-chart-version.sh` runs it from there through `make test`. Callers pinning a release chart as `1.0.N` must move the pin to the app version on their next tag.

## [4.0.1] - 2026-11-16

### Changed

- Trivy 0.72.0 to 0.76.2 in `deploy.yml` and `registry-scan.yml` (same checksummed tarball install). 0.72.0 warned "This OS version is not on the EOL list" on every Alpine 3.24 image; 0.76.2 knows 3.24. Findings and the SARIF run properties are unchanged. No caller change.

## [4.0.0] - 2026-11-16

### Changed

- **Breaking**: `registry-scan.yml` reports findings as code scanning alerts, not issues. It uploads Trivy SARIF per image and slot (`release`, `dev`, `stage`), and GitHub closes an alert when a later scan no longer reports it. Callers must replace `issues: write` with `security-events: write` and `actions: read`. Private repositories need GitHub Code Security. Issues opened by the old version stay open: close them by hand.
- `registry-scan.yml` hardening: Trivy runs outside the caller checkout (a caller `.trivyignore` cannot close an alert), scans vulnerabilities only, picks the newest final `vX.Y.Z` tag as the release (not `-rc` tags), and fails on a malformed `images` input. It installs Trivy from the same checksummed tarball as `deploy.yml`.
- `registry-scan.yml` alerts are traceable: each message names the workflow ref and commit, the Trivy version and DB date, the scanned image digest, and the run.

## [3.11.0] - 2026-10-07

### Added

- **Self-hosted Git LFS servers** (`lfs: true` with a `.lfsconfig` URL, e.g. ENAC-IT's): LFS files are now pulled after checkout, so `.lfsconfig` is read, with the new optional `lfs_username` / `lfs_password` secrets. Before, `actions/checkout` fetched LFS before the working tree existed and always asked GitHub's LFS store (404 for objects kept elsewhere). git-lfs talks HTTP/1.1 to a self-hosted server and sends the auth scheme as `Basic`: through ENAC-IT's load balancer (HTTP/2 by default) its HTTP/2 client gets parallel downloads cut mid-file, and the server rejects lowercase `basic`. The LFS docs now list the ways repositories serve LFS files today. Repositories on GitHub's LFS store need no change.

### Changed

- README rewritten as an entry point: the three workflows, a quick start, the documentation map, compatibility. The reference material moved unchanged to `docs/deploy.md`, `docs/update-manifest.md` (payload, receiver behaviour, compatibility guarantees), `docs/mirror-to-gitlab.md` and `docs/registry-scan.md`.

## [3.10.0] - 2026-09-23

### Added

- `mirror-to-gitlab.yml`, a reusable workflow that pushes the calling branch to a GitLab project after every change, for apps whose branch deploys from gitlab.epfl.ch. Deploy key as a secret, host key pinned, `actions/checkout` pinned by commit.
- A documentation map at the top of the README linking the GitLab-side docs.

## [3.9.0] - 2026-09-22

### Added

- `scripts/update-manifest.sh`: the one writer of the Argo overlays. The `update_manifest` workflows of enack8s-app-config and openshift-app-config, and the GitLab `build-push-deploy` component, run it pinned by commit SHA, so a GitHub and a GitLab deploy edit an overlay the same way. `make test` runs it against a fake GitHub API.

### Changed

- A payload whose images match nothing in the overlay now fails the `update_manifest` run instead of committing nothing and looking deployed.

## [3.8.0] - 2026-09-18

### Changed

- With `reuse_unchanged_images`, the Helm chart is reused too: an unchanged chart directory keeps the version already published for the branch (matched through an `enac.build.key` annotation in Chart.yaml) instead of a new `1.0.<run>` number. Before, every run bumped the chart version, which was the only line that changed in the overlay when all images were reused, and enough to make Argo sync and run the chart hooks for identical pods.
- `update-manifest` skips the dispatch when every image was reused and the chart is unchanged. The run summary says so.

## [3.7.0] - 2026-09-18

### Changed

- The reuse decision is visible from the run page: the build job is named `build <image>` or `reuse <image>`, and the run summary carries a table with the decision, its reason and both build keys per image.
- `update-manifest` is a single job that dispatches to every Argo repo in turn, instead of one job per repo. A second runner for a one-curl job waited up to 38s in the queue on busy mornings (co2-calculator runs 1755 and 1756); the payload is unchanged.

## [3.6.0] - 2026-09-18

### Added

- `reuse_unchanged_images` (opt-in): an image whose build context (plus `build_key_paths`) is unchanged since the last push on the branch is re-tagged instead of rebuilt. Built images carry an `enac.build.key` label for the comparison; tag builds always rebuild. Reused images are rescanned with the current DB unless `rescan_reused_images: false`. Default behaviour for existing callers is unchanged.
- README architecture and caching sections rewritten for the 3.4 to 3.6 flow (build jobs distribute, chart job, no push jobs).

## [3.5.0] - 2026-09-17

### Added

- `build_args_script`: a script run in each build job whose stdout lines become build args. Lets callers drop a separate version job in front of `deploy` (~10s of job boundaries per run).

### Changed

- Trivy scans the image from a docker archive written by the build (`outputs: type=docker`) instead of pulling it back from ghcr: 9 to 11s less on a 94MB image, nothing on small ones.

## [3.4.0] - 2026-09-17

### Changed

- The copy to the other registries and the tagging now run at the end of each build job, after the vulnerability scan, instead of in a separate `push` job per (image × registry). Same crane copy, same digest everywhere; what goes away is one runner boot, three logins and a crane download per copy, 13 to 17s of wall time per run.
- Build jobs are named `build <image>`.

## [3.3.0] - 2026-09-17

### Added

- `helm_chart_path` / `helm_chart_render_args`: the workflow packages and pushes the Helm chart itself in a `publish-chart` job that runs alongside the image builds. Only `update-manifest` waits for it, so callers no longer need their own chart job in front of `deploy`.

## [3.2.0] - 2026-09-17

### Changed

- Build layer cache moved from the GitHub Actions cache to a `:buildcache` tag on ghcr (`type=registry,mode=max`): faster export, no 10GB per-repo eviction.
- Buildx builder is no longer removed in post-cleanup (`cleanup: false`), ~8s per build job.
- Trivy installed from the release tarball instead of the `.deb`, ~3s per build job.
- Provenance attestation and build-record upload disabled: nothing consumed them.
- Actions bumped to Node 24 majors: checkout v7, setup-buildx v4, login v4, build-push v7, metadata v6, upload-artifact v7, download-artifact v8.

## [3.1.0] - 2026-07-14

### Changed
- **Same digest on every registry** - The `build` job now pushes the image once to ghcr.io (`:sha` tag); the `push` job copies it byte-for-byte to each configured registry with [crane](https://github.com/google/go-containerregistry) instead of rebuilding from the GHA layer cache. All registries receive the identical digest, and what Trivy scanned is exactly what gets deployed. Note: ghcr.io now always receives the `:sha` image, even for custom-registry-only configurations.
- **Pinned security tooling** - Trivy (0.72.0) and crane (v0.21.7) are installed as version-pinned binaries with hardcoded SHA256 checksums, replacing the `aquasecurity/trivy-action` and third-party setup actions.

### Added
- **Reusable scheduled registry scan** - New `registry-scan.yml` reusable workflow: weekly Trivy scan of already-published ghcr images (newest `v*` tag + `dev`/`stage`), filing one deduplicated GitHub issue per vulnerable tag+digest in the calling repo. See README.

## [3.0.7] - 2026-05-08

### Added
- **Custom Docker build args** - New `build_args` input to forward extra `KEY=VALUE` pairs (one per line) to every image in the build matrix. Appended to the built-in `SSH_PRIVATE_KEY` arg; unconsumed args produce a harmless Docker warning. Typical use case: baking `GIT_SHA=${{ github.sha }}` into frontend bundles for Sentry/GlitchTip release tagging. See README for a co2-calculator example.

## [3.0.6] - 2026-05-05

### Added
- **Git submodules support** - Enable submodules checkout with `submodules` input (default: false)

## [3.0.5] - 2026-04-17

### Changed
- Make curl fail on non-200 responses
- Remove source_ref to stay under 10-line limit

## [3.0.4] - 2026-04-17

### Fixed
- Skip vulnerability scan by default

## [3.0.3] - 2026-04-17

### Fixed
- Use last known working Trivy 0.35

## [3.0.2] - 2026-04-17

### Fixed
- Use trivy-action@latest in deploy workflow

## [3.0.1] - 2026-04-17

### Added
- Source context to update-manifest dispatch payload

## [3.0.0] - 2026-04-17

### Overview
Major evolution from v2.0.0 to v3.0.0 with significant new features including multi-registry support, vulnerability scanning, enhanced caching, and improved deployment flexibility.

### Multi-Registry Support
- **Enhanced multi-registry support** - Push same images to multiple registries (e.g., ghcr.io + custom registry)
- **Custom registry push** - Support for pushing to custom registries with configurable credentials
- **Multiple destinations** - Deploy to different ArgoCD manifest repos per registry

### Build Performance
- **GHA layer caching** - Enable GitHub Actions cache (`type=gha, mode=max`) for instant rebuilds from cached layers
- Caches all layers including intermediate build stages (npm, uv, pip installations)

### Security
- **Vulnerability scanning** - Integrated Trivy vulnerability scanning in build pipeline
- **Skip scan option** - Configurable `skip_vulnerability_scan` input (default: false)

### Deployment Enhancements
- **Source context** - Added source context to update-manifest dispatch payload
- **Helm version forwarding** - Support for forwarding helm versions in CICD
- **Dev/develop branch support** - Allow deployment from dev or develop branches
- **Create PR option** - Configurable `create_pull_request` option for manifest updates

### Multi-Image Support
- **Multiple build contexts** - Support for up to 9 build contexts/images per repository
- **Automatic image naming** - Derive image names from last path segment of build context
- **Custom image names** - `image_name` input to override default naming for root context

### Private Repository Support
- **SSH private key** - Added `private_key` option for building from private dependencies
- **Git LFS support** - Enable Git LFS support via `lfs` input

### Changed
- Updated deploy action version to v2.7.0

### Documentation
- Enhanced README with multi-registry examples
- Added upgrade guide (v2.2.0 → v2.4.0)
- Clarified image naming conventions
- Updated private repo section with detailed SSH key setup

## [2.12.0]

### Fixed
- Use Trivy v0.35.0

## [2.11.0]

### Fixed
- Use latest Trivy image

## [2.10.0]

### Changed
- Allow skipping security scan via configuration

## [2.9.0]

### Added
- Vulnerability scan integration in deploy workflow

## [2.8.0]

### Added
- Forward helm version in CICD

## [2.7.0]

### Changed
- Update deploy action version to v2.7.0

## [2.6.0]

### Added
- Push to custom registry support

## [2.5.0]

### Added
- Allow multiple destinations in deploy

## [2.4.1]

### Documentation
- Add image_name input documentation (root context override)

## [2.4.0]

### Added
- Git LFS support in checkout action

## [2.3.0]

### Added
- Private key option as Docker build arg for private repository access

## [2.2.0]

### Added
- Create pull request option in deploy workflow

## [2.1.0]

### Added
- Allow dev or develop branch in deploy workflow

## [2.0.0]

### Added
- Initial release

## Migration Guide

Users on v2.x can upgrade to v3.0.7 by updating the action reference:
```yaml
uses: EPFL-ENAC/epfl-enac-build-push-deploy-action/.github/workflows/deploy.yml@v3.0.7
```

No breaking changes - migration from v2.x to v3.0.0 is backward compatible.

[3.0.7]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.6...v3.0.7
[3.0.6]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.5...v3.0.6
[3.0.5]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.4...v3.0.5
[3.0.4]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.3...v3.0.4
[3.0.3]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.2...v3.0.3
[3.0.2]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.1...v3.0.2
[3.0.1]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v3.0.0...v3.0.1
[3.0.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.12.0...v3.0.0
[2.12.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.11.0...v2.12.0
[2.11.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.10.0...v2.11.0
[2.10.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.9.0...v2.10.0
[2.9.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.8.0...v2.9.0
[2.8.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.7.0...v2.8.0
[2.7.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.6.0...v2.7.0
[2.6.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.4.1...v2.5.0
[2.4.1]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.4.0...v2.4.1
[2.4.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/EPFL-ENAC/epfl-enac-build-push-deploy-action/releases/tag/v2.0.0
