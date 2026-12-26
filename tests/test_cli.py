"""Subprocess checks of reports, exit codes, and read-only behavior."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def run_cli(self, *arguments):
        return subprocess.run(
            [sys.executable, "-m", "migration_order_check", *map(str, arguments)],
            capture_output=True, text=True, encoding="utf-8", timeout=10,
        )

    def test_clean_json_text_and_input_unchanged(self):
        path = self.root / "1_initial.sql"
        path.write_bytes(b"SELECT 1;\n")
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        result = self.run_cli(self.root, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(json.loads(result.stdout)["ok"])
        text = self.run_cli(self.root, "--format", "text")
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("Migration sequence is clean.", text.stdout)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_findings_return_one_and_machine_readable_report(self):
        for name, content in [("1_first.sql", b"SELECT 1;"),
                              ("0001_alias.sql", b" \r\n"),
                              ("3_third.sql", b"SELECT 3;")]:
            (self.root / name).write_bytes(content)
        result = self.run_cli(self.root, "--format", "json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual({issue["kind"] for issue in report["issues"]},
                         {"empty_sql", "duplicate_version", "missing_versions"})

    def test_missing_directory_returns_two_without_report(self):
        result = self.run_cli(self.root / "missing", "--format", "json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("error:", result.stderr)

    def test_invalid_start_is_usage_error(self):
        result = self.run_cli(self.root, "--start", "0")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("start", result.stderr)

    def test_invalid_utf8_does_not_echo_source(self):
        (self.root / "1_private.sql").write_bytes(b"\xffPRIVATE_SOURCE_MARKER")
        result = self.run_cli(self.root, "--format", "json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("UTF-8", result.stderr)
        self.assertNotIn("PRIVATE_SOURCE_MARKER", result.stderr)


if __name__ == "__main__":
    unittest.main()
