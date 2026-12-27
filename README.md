# ci

Shared CI for the lightwebinc repositories: reusable GitHub Actions workflows
and the Dagger pipeline package for the Go services. Each tool and action is
pinned here once, so a version bump is one change in this repository and an
ordinary dependency update everywhere else.

![Repositories call the shared workflows in ci and Go services import its pipeline package; ci provides Go, release and lint workflows](docs/figures/shared-ci.svg)

## Reusable workflows

Call them from a job with `uses:`, pinned to a commit SHA with the release in a
comment:

```yaml
jobs:
  ci:
    uses: lightwebinc/ci/.github/workflows/go-dagger.yml@<sha> # vX.Y.Z
```

| workflow | what it runs |
|---|---|
| `go-dagger.yml` | one make target of the repo's Dagger pipeline (`ci`, `ci-vuln`, ...) with the shared module checked out as a sibling |
| `go-host.yml` | host-Go build, vet, race tests (`test-timeout`, default 10m), optional gofmt, tidy, cross-OS build, golangci-lint and license checks |
| `govulncheck.yml` | govulncheck on the host toolchain |
| `codeql-go.yml` | CodeQL for Go (skips on private repositories) |
| `gh-release.yml` | GitHub release with generated notes for a tag |
| `image-publish.yml` | build the Dockerfile at git tag `v<tag>` and push to GHCR with provenance and an SBOM, then sign the digest with cosign (`dry-run` builds only); see below |
| `helm-lint.yml` | `helm lint`, then render the defaults, every `ci/*.yaml` scenario (with optional `.expect` assertions and `.args` extra flags) and every `examples/*.yaml`; every `ci/reject/*.yaml` must fail to render |
| `helm-release.yml` | package a chart and push it to the OCI registry (`dry-run` packages only) |
| `ansible-lint.yml` | yamllint and ansible-lint |
| `terraform.yml` | terraform init, validate and fmt per directory, plus a trivy config scan |
| `workflow-lint.yml` | actionlint (with shellcheck) and zizmor over the caller's workflows; a zizmor finding of medium severity or above fails |

Base images: builds pull Go, Node and the other upstream images from
`ghcr.io/lightwebinc/mirror/`, copied daily by `mirror.yml`
([docs/mirror.md](docs/mirror.md)).

## Actions

| action | what it does |
|---|---|
| `pin-check` | fails a release when the caller's `go.mod` pins a sibling module below the version the engine requires; see [docs/pin-check.md](docs/pin-check.md) |

This repository's own workflows (not for callers):

| workflow | what it runs |
|---|---|
| `self-test.yml` | `workflow-lint.yml` over this repository, build + vet of `gopipe`, and the tests of the license generator and `pin-check` |
| `release.yml` | on a `v*.*.*` tag, calls `gh-release.yml` |
| `scorecard.yml` | OpenSSF Scorecard, weekly and on branch protection changes |

`go-host.yml` fetches a caller's private Go modules when given
`private-modules` (comma-separated repository names) and the
`private-modules-app-id` / `private-modules-app-key` secrets of a GitHub App
installed on those repositories with Contents read. Each job mints its own
token, read-only and limited to the listed repositories, which is revoked when
the job ends; GOPRIVATE names only those modules, so public modules still come
through the proxy and the checksum database.

The job that calls `image-publish.yml` MUST grant `id-token: write`, whatever
`sign` is set to and on a dry run too. A reusable workflow cannot hold a
permission its caller did not grant, so without it the run is refused at
startup:

```yaml
jobs:
  publish:
    permissions:
      contents: read
      packages: write
      id-token: write
    uses: lightwebinc/ci/.github/workflows/image-publish.yml@<sha> # vX.Y.Z
    with:
      tag: ${{ inputs.tag }}
```

Its defaults are the cautious ones, and a caller opts in to the rest:

| input | default | set it when |
|---|---|---|
| `latest` | `false` | the release should also move the `latest` tag |
| `platforms` | `linux/amd64` | the Dockerfile cross-compiles (`FROM --platform=$BUILDPLATFORM` build stage, `GOOS`/`GOARCH` from `TARGETOS`/`TARGETARCH`): then `linux/amd64,linux/arm64` builds natively, with no emulator |
| `sign` | `true` | `false` in a private repository, see below |

A keyless signature is recorded in the public Sigstore transparency log, and
its certificate names the calling repository and its workflow. A private
repository should set `sign: false` unless it accepts those names being
public. Provenance and the SBOM stay in the registry and are attached either
way.

[docs/verify-images.md](docs/verify-images.md) shows how to verify a
published image and read its provenance and SBOM.

Every workflow takes a `runs-on` input (runner labels as JSON) so a private
repository can keep its jobs on self-hosted runners. With `self-hosted` among
the labels, `go-host.yml`, `govulncheck.yml` and `codeql-go.yml` leave the
Actions cache of `setup-go` off: the Go caches stay on the runner's disk. Triggers, schedules,
permissions and anything specific to one repository stay in the calling
workflow. Inputs and their defaults are documented at the top of
each file.

## Dagger pipeline package

`gopipe` is the whole pipeline; a repository's `ci/main.go` holds only its
configuration:

```go
package main

import "github.com/lightwebinc/ci/gopipe"

func main() { gopipe.Main(gopipe.Config{Repo: "shard-manifest"}) }
```

Subcommands and flags are listed in the package documentation
(`go doc github.com/lightwebinc/ci/gopipe`).

## Releases

Tags are plain semver (`v0.1.0`). Callers move to a new release through their
dependency updates: workflow refs as GitHub Actions updates, `gopipe` as a Go
module update in `ci/go.mod`.

## License generator

`scripts/gen-third-party-licenses.py` writes a repository's
`LICENSE-THIRD-PARTY` from what its Go packages link (`go list -deps`) or what
its npm package installs (`npm ls --omit=dev`, and `--omit=peer` for a
library, whose peers are the installer's own): every dependency's
license texts, and the `NOTICE` file of each one that ships one. `--check`
fails when the file on disk is stale.

This is the only copy. A repository keeps a short
`scripts/gen-third-party-licenses.py` of its own that downloads this file at a
pinned commit, verifies its SHA-256, caches it under `~/.cache/lightwebinc-ci/`
and runs it, so `make` targets and CI steps call the same path they always
did. To move every repository to a newer generator, change the commit and the
digest in that file and regenerate. `LICENCES_GEN=<path>` runs a local copy
instead, for work on the generator itself.

## License

Apache 2.0, see [LICENSE](LICENSE).
