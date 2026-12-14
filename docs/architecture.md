# Architecture of deploy.yml

This page gives the reasons behind the design of `deploy.yml`. Read it
before you change the workflow. The sequence of the jobs is in
[How it works](deploy.md#how-it-works), and the payload that the Argo
repositories receive is in [update-manifest](update-manifest.md).

## Goals

- Build each image one time, for any number of registries.
- Give each registry its own Argo repositories.
- Keep a caller with only `org` and `repo` valid.
- Keep the time from a push to the manifest update short.

## Decisions

| Decision | Reason |
| --- | --- |
| ghcr.io is the source of truth. `crane copy` sends the same digest to the other registries. | A second build can give a different image. A copy gives the image that was scanned. |
| The build job copies and tags its own image. There is no push job. | A job for each image and registry cost 6 to 13 s of runner start and logins for a copy of 1 to 7 s. |
| The layer cache is a `<image>:buildcache` tag on ghcr (`type=registry`, `mode=max`). | The GitHub Actions cache has a limit of 10 GB for each repository and removes old entries. |
| Trivy scans a docker archive that the build writes. | A pull of the image from ghcr cost 9 to 11 s for a 94 MB image. |
| An unchanged image is re-tagged, not rebuilt. The key is a hash of the git tree of its context and of `build_key_paths`. | A push that changes one directory does not rebuild the others, and the overlay does not move for them. |
| A reused image is scanned again. | A CVE that was published after the build must stop the deploy, as it does for a new build. |
| `update-manifest` is one job for all the Argo repositories. | A dispatch is one `curl`. A second runner waited up to 38 s in the queue. |
| crane and Trivy are installed from a pinned version with a checksum. | An apt repository or an action at `latest` runs code that can change each day, as root. |
| The build job sets no `permissions`. | It takes those of the calling job. A fixed list with `id-token: write` fails each caller that does not grant it. |

## Data between the jobs

`define-matrix` writes one entry for each build context. Each entry holds
its registry targets, its build key and the reuse decision. Each build job
then uploads one JSON file for each registry:

```json
{
  "name": "ghcr.io/epfl-enac/org/repo/backend",
  "digest": "sha256:abc123...",
  "ref_name": "dev",
  "registry": "ghcr.io",
  "push_id": "r1_c1"
}
```

`update-manifest` downloads the files. For each Argo repository, it sends
the images of the registry that feeds that repository.

## Registry credentials

| Registry | Secret |
| --- | --- |
| `ghcr.io` | `GITHUB_TOKEN`, automatic |
| first registry that is not ghcr.io | `registry_token` |
| second registry that is not ghcr.io | `registry_token_2` |

## Limits

- A maximum of 9 build contexts.
- A maximum of 2 registries that are not ghcr.io, because there are two
  secrets.
- If `registries` is empty, the workflow builds one entry from `registry`,
  `registry_path`, `registry_username` and `argo_repository`.

To change the workflow, edit `.github/workflows/deploy.yml`, then run
`make test`.
