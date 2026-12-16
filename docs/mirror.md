# Base image mirror

Builds pull their upstream base images (Go, Node, Ubuntu, tool images) from
`ghcr.io/lightwebinc/mirror/<name>:<tag>`, not from Docker Hub.

## Why

Docker Hub rate-limits and sometimes refuses GitHub's hosted runners. On
2026-12-16 every pull from a hosted runner was refused (401, then 429), and
releases stopped at their first `FROM`. With the copies in GitHub Packages, a
Docker Hub problem delays a copy, never a build.

## How it works

- `mirror/images.txt` lists the images, named as on Docker Hub.
- `.github/workflows/mirror.yml` copies each one, every platform, daily, on a
  change to the list, and on demand (`workflow_dispatch`).
- The source is `mirror.gcr.io` (Google's Docker Hub cache) first and Docker
  Hub second.
- The copy keeps the platform manifests unchanged. It adds one index
  annotation, `org.opencontainers.image.source`, which links the package to
  this repository. The index digest therefore differs from Docker Hub's;
  the per-platform digests match.
- A new package may start private: after its first copy, make it public in
  the organization's package settings, or the public repositories' builds
  cannot pull it.

## Using it

```dockerfile
FROM ghcr.io/lightwebinc/mirror/golang:1.27-alpine@sha256:<digest> AS builder
```

Pin the mirror's digest. Renovate follows the mirror tag and moves the digest
when the daily copy picks up a new upstream build.

## Adding an image

Add its line to `mirror/images.txt`; the push to `main` runs the copy. Then
point the Dockerfile at the mirror.
