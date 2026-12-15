#!/usr/bin/env python3
"""Fail when a module's pins of its sibling modules trail the engine's.

The engine links the applications as Go modules and picks one version of each
shared sibling for all of them. A member that pins an older version of a
sibling than the engine requires runs inside the engine on a version its own
CI never built. This check compares the two go.mod files and fails a release
in that state.

Only modules under the prefix that BOTH files require are compared. A module
the engine does not require is never a failure, and the engine itself is
exempt.

usage: pin_check.py MEMBER_GO_MOD ENGINE_GO_MOD [--prefix github.com/lightwebinc/]
exit:  0 coherent, 1 behind, 2 a file or version could not be read
"""
import argparse
import os
import re
import sys

PREFIX = "github.com/lightwebinc/"
SEMVER = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def parse_gomod(text):
    """Return (module path, {required module: version}) of a go.mod."""
    module, requires, block = "", {}, False
    for raw in text.splitlines():
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        fields = line.split()
        if block:
            if fields[0] == ")":
                block = False
            elif len(fields) >= 2:
                requires[fields[0].strip('"')] = fields[1]
        elif fields[0] == "module" and len(fields) >= 2:
            module = fields[1].strip('"')
        elif fields[0] == "require":
            if len(fields) >= 2 and fields[1] == "(":
                block = True
            elif len(fields) >= 3:
                requires[fields[1].strip('"')] = fields[2]
    return module, requires


def version_key(version):
    """Sort key of a Go module version, in semver precedence order."""
    m = SEMVER.match(version)
    if not m:
        raise ValueError("not a semantic version: %r" % version)
    release = tuple(int(m.group(i)) for i in (1, 2, 3))
    if m.group(4) is None:
        # A release sorts after every pre-release of the same version.
        return release + ((1,),)
    pre = []
    for ident in m.group(4).split("."):
        # Numeric identifiers sort before alphanumeric ones, and by value.
        pre.append((0, int(ident), "") if ident.isdigit() else (1, 0, ident))
    return release + ((0, tuple(pre)),)


def compare(member_text, engine_text, prefix=PREFIX):
    """Return (rows, exempt). Each row: (module, member, engine, behind)."""
    member_mod, member_req = parse_gomod(member_text)
    engine_mod, engine_req = parse_gomod(engine_text)
    if member_mod and member_mod == engine_mod:
        return [], True
    rows = []
    for mod in sorted(member_req):
        if not mod.startswith(prefix) or mod not in engine_req:
            continue
        have, want = member_req[mod], engine_req[mod]
        rows.append((mod, have, want, version_key(have) < version_key(want)))
    return rows, False


def table(rows):
    out = ["| module | this repository | engine | status |", "|---|---|---|---|"]
    for mod, have, want, behind in rows:
        out.append("| %s | %s | %s | %s |" % (mod, have, want, "BEHIND" if behind else "ok"))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("member")
    ap.add_argument("engine")
    ap.add_argument("--prefix", default=PREFIX)
    args = ap.parse_args(argv)
    try:
        with open(args.member, encoding="utf-8") as f:
            member = f.read()
        with open(args.engine, encoding="utf-8") as f:
            engine = f.read()
        if not parse_gomod(engine)[0]:
            raise ValueError("%s has no module line" % args.engine)
        rows, exempt = compare(member, engine, args.prefix)
    except (OSError, ValueError) as e:
        print("pin-check: %s" % e, file=sys.stderr)
        return 2
    if exempt:
        report = "pin-check: this is the engine; nothing to compare."
    elif not rows:
        report = "pin-check: no sibling module is required by both; nothing to compare."
    else:
        report = table(rows)
    behind = [r for r in rows if r[3]]
    if behind:
        report += (
            "\n\npin-check: %d sibling pin(s) trail the engine. Raise them in go.mod"
            " to at least the engine's version, then release." % len(behind)
        )
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("### Sibling pins against the engine\n\n" + report + "\n")
    return 1 if behind else 0


if __name__ == "__main__":
    sys.exit(main())
