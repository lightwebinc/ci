#!/usr/bin/env python3
"""Tests for pin_check.py."""
import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pin_check  # noqa: E402

ENGINE = """module github.com/lightwebinc/overlay-engine

go 1.27.4

require (
	github.com/example/other v1.0.0
	github.com/lightwebinc/bcommon v0.50.0
	github.com/lightwebinc/borg v0.12.1 // a comment
	github.com/lightwebinc/bweb v0.16.1
)

require github.com/lightwebinc/bstore v0.47.0 // indirect
"""


def member(*requires, name="bdns"):
    lines = "\n".join("\t" + r for r in requires)
    return "module github.com/lightwebinc/%s\n\nrequire (\n%s\n)\n" % (name, lines)


class Parse(unittest.TestCase):
    def test_block_single_line_and_comments(self):
        mod, req = pin_check.parse_gomod(ENGINE)
        self.assertEqual(mod, "github.com/lightwebinc/overlay-engine")
        self.assertEqual(req["github.com/lightwebinc/borg"], "v0.12.1")
        self.assertEqual(req["github.com/lightwebinc/bstore"], "v0.47.0")
        self.assertEqual(len(req), 5)

    def test_replace_and_other_blocks_are_not_requires(self):
        text = "module m\n\nreplace (\n\ta v1.0.0 => ../a\n)\n\nexclude b v1.0.0\n"
        self.assertEqual(pin_check.parse_gomod(text), ("m", {}))


class Versions(unittest.TestCase):
    def test_precedence(self):
        order = [
            "v0.9.9",
            "v0.10.0-0.20260101000000-abcdefabcdef",
            "v0.10.0-alpha",
            "v0.10.0-alpha.1",
            "v0.10.0-rc.2",
            "v0.10.0-rc.10",
            "v0.10.0",
            "v0.10.1-0.20260101000000-abcdefabcdef",
            "v0.10.1",
            "v0.12.0",
            "v1.0.0",
            "v2.0.0+incompatible",
        ]
        keys = [pin_check.version_key(v) for v in order]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(set(keys)), len(keys))

    def test_build_metadata_is_ignored(self):
        self.assertEqual(pin_check.version_key("v1.2.3+a"), pin_check.version_key("v1.2.3"))

    def test_not_semver(self):
        with self.assertRaises(ValueError):
            pin_check.version_key("main")


class Compare(unittest.TestCase):
    def rows(self, text):
        rows, exempt = pin_check.compare(text, ENGINE)
        self.assertFalse(exempt)
        return {r[0].rsplit("/", 1)[1]: r[3] for r in rows}

    def test_behind_equal_and_ahead(self):
        got = self.rows(member(
            "github.com/lightwebinc/bcommon v0.50.0",
            "github.com/lightwebinc/borg v0.10.0",
            "github.com/lightwebinc/bweb v0.17.0",
        ))
        self.assertEqual(got, {"bcommon": False, "borg": True, "bweb": False})

    def test_numeric_not_lexical(self):
        self.assertEqual(self.rows(member("github.com/lightwebinc/borg v0.9.9")), {"borg": True})

    def test_module_the_engine_does_not_require_is_skipped(self):
        got = self.rows(member(
            "github.com/lightwebinc/bcommon/devkit v0.0.1",
            "github.com/lightwebinc/unknown v0.0.1",
        ))
        self.assertEqual(got, {})

    def test_module_outside_the_prefix_is_skipped(self):
        self.assertEqual(self.rows(member("github.com/example/other v0.1.0")), {})

    def test_indirect_requires_count(self):
        got = self.rows(member("github.com/lightwebinc/bstore v0.46.0 // indirect"))
        self.assertEqual(got, {"bstore": True})

    def test_engine_is_exempt(self):
        self.assertEqual(pin_check.compare(ENGINE, ENGINE), ([], True))


class Main(unittest.TestCase):
    def run_main(self, member_text, engine_text=ENGINE):
        with tempfile.TemporaryDirectory() as d:
            m, e, s = (os.path.join(d, n) for n in ("member.mod", "engine.mod", "summary.md"))
            with open(m, "w", encoding="utf-8") as f:
                f.write(member_text)
            with open(e, "w", encoding="utf-8") as f:
                f.write(engine_text)
            old = os.environ.get("GITHUB_STEP_SUMMARY")
            os.environ["GITHUB_STEP_SUMMARY"] = s
            out, err = io.StringIO(), io.StringIO()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = pin_check.main([m, e])
            finally:
                if old is None:
                    del os.environ["GITHUB_STEP_SUMMARY"]
                else:
                    os.environ["GITHUB_STEP_SUMMARY"] = old
            summary = open(s, encoding="utf-8").read() if os.path.exists(s) else ""
            return code, out.getvalue(), summary

    def test_behind_fails_with_a_table(self):
        code, out, summary = self.run_main(member(
            "github.com/lightwebinc/bcommon v0.50.0",
            "github.com/lightwebinc/borg v0.10.0",
        ))
        self.assertEqual(code, 1)
        self.assertIn("| github.com/lightwebinc/borg | v0.10.0 | v0.12.1 | BEHIND |", out)
        self.assertIn("| github.com/lightwebinc/bcommon | v0.50.0 | v0.50.0 | ok |", out)
        self.assertIn("BEHIND", summary)

    def test_coherent_passes(self):
        code, out, _ = self.run_main(member("github.com/lightwebinc/borg v0.12.2"))
        self.assertEqual(code, 0)
        self.assertNotIn("BEHIND", out)

    def test_nothing_shared_passes(self):
        self.assertEqual(self.run_main(member("github.com/example/other v0.0.1"))[0], 0)

    def test_engine_passes(self):
        self.assertEqual(self.run_main(ENGINE)[0], 0)

    def test_unreadable_engine_is_an_error_not_a_pass(self):
        # A fetch that returned an error page must not read as "nothing shared".
        code, _, _ = self.run_main(member("github.com/lightwebinc/borg v0.1.0"), "404: Not Found\n")
        self.assertEqual(code, 2)

    def test_bad_version_is_an_error(self):
        code, _, _ = self.run_main(member("github.com/lightwebinc/borg main"))
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
