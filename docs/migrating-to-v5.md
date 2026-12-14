# Upgrading a caller from v4 to v5

v5.0.0 changes two defaults of `deploy.yml`. This page gives the effect
of `@v5.0.0` on a caller. It also tells you how to keep the v4 behavior.
`registry-scan.yml` and `mirror-to-gitlab.yml` do not change.

## What changes

| Input | v4 default | v5 default | Effect on a caller that does not set it |
| --- | --- | --- | --- |
| `skip_vulnerability_scan` | `true` | `false` | Trivy scans each image. A HIGH or CRITICAL finding fails the build job, and nothing is deployed. |
| `reuse_unchanged_images` | `false` | `true` | An image whose build context did not change is re-tagged, not rebuilt. |

A caller that already sets the two inputs sees no change. The root
`action.yml` is removed. It never worked, and no EPFL-ENAC repository
used it.

## Keep the v4 behavior

Add these two lines to the `with:` block of your caller:

```yaml
    with:
      skip_vulnerability_scan: true
      reuse_unchanged_images: false
```

## Prepare for the scan

The scan can stop a deploy that was green in v4. Find the findings before
you move the pin.

1. Scan the image that is deployed now:

   ```bash
   trivy image --severity HIGH,CRITICAL ghcr.io/<owner>/<org>/<repo>:dev
   ```

2. If Trivy reports a finding with a fixed version, update the package or
   the base image.
3. If no fix exists and you accept the risk, add the CVE ID to a
   `.trivyignore` file at the repository root.

The scan has no option to ignore findings without a fix.
[Vulnerability scan](deploy.md#vulnerability-scan) lists the other options.

## Prepare for image reuse

Make sure that these three points are correct for your repository:

- If a build reads a file outside its context, list that file in
  `build_key_paths`. An example is a version in a root `package.json`.
- A reused image keeps its build args. With `GIT_SHA=${{ github.sha }}`,
  the image reports the commit that last changed its context.
- The overlay must reference images by digest. enack8s-app-config and
  openshift-app-config do.
- An unchanged chart keeps the version that it already has.
- If no image and no chart changed, the workflow sends no dispatch. A full
  re-run then deploys nothing. To deploy again, set
  `reuse_unchanged_images: false` for one run.

Each image built since v3.6.0 already carries the `enac.build.key` label.
Thus the first push with v5 can reuse an image.
[Reusing unchanged images](deploy.md#reusing-unchanged-images) gives the
rule and the run summary that shows each decision.

## Make sure that the upgrade works

1. Push a branch with the name `ci-test/<name>` and the new `uses:` ref.
   A new branch has no image, so this run builds and scans each image.
2. Push a second commit that changes one build context.
3. Read the run summary. It shows `build` for that image and `reuse` for
   the others.
4. If the scans and the builds are green, merge the change.

A branch with that name builds and scans, but it changes no overlay.
