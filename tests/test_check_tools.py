"""Check that missing build tools stop make with install advice."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CheckToolsTests(unittest.TestCase):
    def run_check(self, tools, *groups, latexmk_exit=0):
        with tempfile.TemporaryDirectory() as folder:
            for tool in tools:
                exit_code = latexmk_exit if tool == "latexmk" else 0
                path = Path(folder) / tool
                path.write_text(f"#!/bin/sh\nexit {exit_code}\n")
                path.chmod(0o755)
            env = dict(os.environ, PATH=folder)
            return subprocess.run([sys.executable, str(ROOT / "scripts/check_tools.py"), *groups],
                                  env=env, text=True, capture_output=True)

    @unittest.skipIf(os.name == "nt", "fake tools are POSIX shell scripts")
    def test_missing_tools_fail_with_advice_and_present_tools_pass(self):
        latex = ("pdflatex", "bibtex", "latexmk")
        result = self.run_check(latex[:2], "latex")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Missing latexmk", result.stderr)
        # An install command where this system has one, otherwise the README.
        self.assertRegex(result.stderr, r"\n  (.* install |See README)")
        self.assertEqual(self.run_check(latex, "latex").returncode, 0)
        broken = self.run_check(latex, "latex", latexmk_exit=1)
        self.assertEqual(broken.returncode, 1)
        self.assertIn("Missing perl", broken.stderr)
        self.assertEqual(self.run_check(latex, "latex", "poppler").returncode, 1)
        self.assertEqual(self.run_check(("pdfinfo", "pdftotext"), "poppler").returncode, 0)
        self.assertEqual(self.run_check((), "unknown").returncode, 2)


if __name__ == "__main__":
    unittest.main()
