# Verifying a published image

Every image pushed by `image-publish.yml` (from the release that added
signing onward) has three things attached in the registry:

| what | made by | answers |
|---|---|---|
| cosign signature | keyless signing with the job's GitHub OIDC identity | was this digest pushed by the shared publish workflow, called from the repository I expect? |
| provenance | BuildKit, SLSA format, `mode=max` | which commit, Dockerfile, base images and build arguments produced it? |
| SBOM | BuildKit, SPDX | which packages and Go modules are inside? |

The signature is made over the digest of the image index. The index names
each platform image and its provenance and SBOM by digest, so one valid
signature covers all of them.

The examples use `ghcr.io/example-org/example-app`; put your image in its
place. `<owner>` is the organization that owns both the shared `ci`
repository and the calling repository.

## 1. Resolve the tag to a digest

A tag can move, a digest cannot. Verify and deploy by digest.

```sh
IMAGE=ghcr.io/example-org/example-app
DIGEST=$(docker buildx imagetools inspect "$IMAGE:1.2.3" --format '{{json .Manifest}}' | jq -r .digest)
```

The publish job also prints `image@digest` in its run summary.

## 2. Verify the signature

Needs cosign 3 or later.

```sh
cosign verify "$IMAGE@$DIGEST" \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity-regexp '^https://github\.com/<owner>/ci/\.github/workflows/image-publish\.yml@' \
  --certificate-github-workflow-repository <owner>/example-app
```

| flag | what it pins |
|---|---|
| `--certificate-oidc-issuer` | the signer authenticated as a GitHub Actions job |
| `--certificate-identity-regexp` | the job ran the shared `image-publish.yml`, not some other workflow. The part after `@` is the ref the caller pinned; tighten the pattern to one commit to accept a single release of the workflow |
| `--certificate-github-workflow-repository` | the run belonged to the repository that owns the image. Without it, any repository that calls the shared workflow would pass |

cosign exits non-zero when no signature matches. On success it prints the
certificate claims.

The commit and ref in the certificate (`githubWorkflowSha`,
`githubWorkflowRef`) are those of the run that was started in the calling
repository, normally the head of its default branch at that moment. They are
not necessarily the commit of the release tag the image was built from. The
signature proves who published the digest; for the source that was built,
read the provenance in step 3.

An image published with `sign: false` has no signature and fails this step.

## 3. Read the provenance and the SBOM

These are BuildKit attestations stored in the image index, so they are read
with `docker buildx imagetools` (not with `cosign verify-attestation`). Read
them by the digest that step 2 verified.

```sh
# provenance: source, build definition, resolved base images
docker buildx imagetools inspect "$IMAGE@$DIGEST" --format '{{json .Provenance}}'

# SBOM (SPDX JSON)
docker buildx imagetools inspect "$IMAGE@$DIGEST" --format '{{json .SBOM}}'
```

For a multi-platform image both are keyed by platform (`linux/amd64`,
`linux/arm64`).

The provenance is where the built source is recorded: the build ran on a
checkout of the release tag, and BuildKit notes that checkout's git remote
and commit in the provenance metadata (`vcs`), next to the Dockerfile, the
build arguments (`VERSION`) and the digests of the base images. Compare that
commit with the release tag in the repository.

An SBOM can go straight to a scanner, for example:

```sh
docker buildx imagetools inspect "$IMAGE@$DIGEST" \
  --format '{{json (index .SBOM "linux/amd64").SPDX}}' | grype
```

## What to expect in the registry

- The tag lists extra `unknown/unknown` entries next to the platforms: those
  are the attestation manifests, not broken images.
- cosign 3 stores the signature as a Sigstore bundle in a small OCI manifest
  whose `subject` is the image digest. On a registry with the OCI referrers
  API that manifest is found through the API. On a registry without it,
  cosign's registry library keeps an index of such manifests under a tag
  named after the image digest, `sha256-<hex>` (no `.sig` suffix; that was
  the older cosign format), and that tag shows up in the tag list. Which of
  the two GHCR does is to be confirmed on the first signed publish. Either
  way, deleting that manifest or tag removes the signature, not the image.
- The signature is recorded in the public Sigstore transparency log, with the
  repository and workflow names in the certificate.
