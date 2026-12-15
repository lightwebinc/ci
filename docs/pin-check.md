# pin-check

The engine links the applications as Go modules, so one version of each shared
sibling module serves all of them. A member whose `go.mod` pins an older
version of a sibling than the engine requires runs inside the engine on a
version its own CI never built. `pin-check` fails a member's release while it
is in that state.

## What it compares

| rule | detail |
|---|---|
| inputs | the caller's `go.mod` and the engine's `go.mod` at `main` (fetched over HTTPS; the engine repository is public) |
| modules compared | those under `github.com/lightwebinc/` that both files require, direct or indirect |
| fails when | the caller's version is lower than the engine's, in semantic version order (a pre-release or pseudo-version sorts below its release) |
| never fails for | a module the engine does not require, a module outside the prefix, a version equal to or above the engine's |
| exempt | the engine itself (same module path) |
| exit status | 0 coherent, 1 behind, 2 a file could not be read or a version is not semantic |

`replace` directives are not read: the check is about what a consumer of the
released module resolves, and a consumer does not see them.

The result is a table in the job log and the job summary:

```
| module | this repository | engine | status |
|---|---|---|---|
| github.com/lightwebinc/bcommon | v0.50.0 | v0.50.0 | ok |
| github.com/lightwebinc/borg | v0.10.0 | v0.12.1 | BEHIND |
```

## Use

It is a composite action, so the script travels with the ref the caller pins.
Add a job to the release workflow and make the first build job need it:

```yaml
jobs:
  pins:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha> # vN
        with:
          persist-credentials: false
      - uses: lightwebinc/ci/pin-check@<sha> # vX.Y.Z

  build:
    needs: pins
```

| input | default | meaning |
|---|---|---|
| `go-mod` | `go.mod` | path of the file to check |
| `engine-repository` | `lightwebinc/overlay-engine` | where the versions are set |
| `engine-ref` | `main` | branch, tag or commit to compare against |
| `prefix` | `github.com/lightwebinc/` | modules under this path are compared |

## When the engine moves first

A member that raises a sibling pin before the engine does passes: it is ahead,
not behind. Once the engine requires the newer version, every member still on
the older one fails its next release until its pin catches up.

## Run it by hand

```sh
curl -fsSL -o /tmp/engine.go.mod https://raw.githubusercontent.com/lightwebinc/overlay-engine/main/go.mod
python3 pin-check/pin_check.py go.mod /tmp/engine.go.mod
python3 pin-check/test_pin_check.py
```
