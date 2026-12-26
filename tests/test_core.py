"""Migration file rules, gap arithmetic, and bounded read-only scanning."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from migration_order_check.core import AuditError, audit_directory


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write(self, name, content=b"SELECT 1;\n"):
        path = self.root / name
        path.write_bytes(content)
        return path

    def issues(self, report, kind):
        return [issue for issue in report["issues"] if issue["kind"] == kind]

    def test_contiguous_migrations_and_report_schema(self):
        self.write("2_add-index.sql")
        self.write("001_initial_schema.sql")
        self.write("3_Backfill_2.sql")
        self.assertEqual(audit_directory(self.root), {
            "schema_version": 1,
            "ok": True,
            "sql_file_count": 3,
            "migration_count": 3,
            "start_version": 1,
            "issues": [],
        })

    def test_no_sql_and_no_recursion(self):
        self.write("README.md")
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "1_hidden.sql").write_bytes(b"SELECT 1;")
        report = audit_directory(self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["sql_file_count"], 0)
        self.assertEqual(report["migration_count"], 0)
        self.assertEqual(report["issues"], [{"kind": "no_migrations", "files": []}])

    def test_duplicate_numeric_versions_ignore_zero_padding(self):
        names = ["0001_b.sql", "1_a.sql", "01_c.sql"]
        for name in names:
            self.write(name)
        report = audit_directory(self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["migration_count"], 3)
        self.assertEqual(self.issues(report, "duplicate_version"), [{
            "kind": "duplicate_version", "files": sorted(names), "version": 1,
        }])
        self.assertEqual(self.issues(report, "missing_versions"), [])

    def test_invalid_names_include_uppercase_sql_suffix(self):
        names = ["0_zero.sql", "000_zero.sql", "1000000000_large.sql", "1.sql",
                 "1_.sql", "1_-name.sql", "01_bad.name.sql", "1_sp ace.sql",
                 "1_é.sql", "1_upper.SQL", ".hidden.sql", "plain.sql"]
        for name in names:
            self.write(name)
        self.write("1_valid-name_2.sql")
        report = audit_directory(self.root)
        self.assertFalse(report["ok"])
        self.assertEqual(report["sql_file_count"], len(names) + 1)
        self.assertEqual(report["migration_count"], 1)
        self.assertEqual(sorted(issue["files"][0]
                                for issue in self.issues(report, "invalid_name")),
                         sorted(names))

    def test_gap_ranges_include_missing_baseline(self):
        self.write("3_first.sql")
        self.write("7_second.sql")
        self.write("8_third.sql")
        report = audit_directory(self.root)
        self.assertEqual(sorted((issue["start"], issue["end"], issue["files"])
                                for issue in self.issues(report, "missing_versions")),
                         [(1, 2, []), (4, 6, [])])

    def test_huge_sparse_version_produces_one_bounded_gap(self):
        self.write("999999999_last.sql")
        report = audit_directory(self.root)
        self.assertEqual(self.issues(report, "missing_versions"), [{
            "kind": "missing_versions", "files": [], "start": 1, "end": 999999998,
        }])
        self.assertEqual(len(report["issues"]), 1)

    def test_custom_baseline_and_below_start(self):
        self.write("1_old.sql")
        self.write("100_baseline.sql")
        self.write("102_next.sql")
        report = audit_directory(self.root, start=100)
        self.assertEqual(report["start_version"], 100)
        self.assertEqual(self.issues(report, "below_start"), [{
            "kind": "below_start", "files": ["1_old.sql"], "version": 1,
        }])
        self.assertEqual(self.issues(report, "missing_versions"), [{
            "kind": "missing_versions", "files": [], "start": 101, "end": 101,
        }])

    def test_start_boundaries_and_invalid_values(self):
        self.write("999999999_max.sql")
        self.assertTrue(audit_directory(self.root, start=999999999)["ok"])
        for value in [0, -1, 1000000000, True, False, 1.0, "1", None]:
            with self.subTest(value=value):
                with self.assertRaises(AuditError):
                    audit_directory(self.root, start=value)

    def test_empty_whitespace_bom_and_comment_only(self):
        self.write("1_empty.sql", b"")
        self.write("2_whitespace.sql", b" \t\r\n")
        self.write("3_bom.sql", b"\xef\xbb\xbf \n")
        self.write("4_comment.sql", b"-- A comment is content; SQL is not parsed.\n")
        self.write("5_unicode.sql", "-- café\n".encode("utf-8-sig"))
        report = audit_directory(self.root)
        self.assertEqual(report["migration_count"], 5)
        self.assertEqual(sorted(issue["files"][0]
                                for issue in self.issues(report, "empty_sql")),
                         ["1_empty.sql", "2_whitespace.sql", "3_bom.sql"])

    def test_invalid_utf8_is_audit_error_even_with_invalid_name(self):
        self.write("plain.sql", b"\xff\xfe")
        with self.assertRaises(AuditError):
            audit_directory(self.root)

    def test_missing_path_file_path_and_sql_directory_are_errors(self):
        for path in [self.root / "missing", self.write("regular.txt")]:
            with self.subTest(path=path):
                with self.assertRaises(AuditError):
                    audit_directory(path)
        (self.root / "1_directory.sql").mkdir()
        with self.assertRaises(AuditError):
            audit_directory(self.root)

    def test_sql_symlink_is_rejected(self):
        target = self.write("target.txt")
        link = self.root / "1_link.sql"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaises(AuditError):
            audit_directory(self.root)

    def test_direct_entry_limit_counts_ignored_entries(self):
        self.write("1_first.sql")
        self.write("notes.txt")
        with patch("migration_order_check.core.MAX_ENTRIES", 2):
            self.assertTrue(audit_directory(self.root)["ok"])
            (self.root / "ignored-directory").mkdir()
            with self.assertRaises(AuditError):
                audit_directory(self.root)

    def test_sql_file_limit_counts_invalid_names(self):
        self.write("1_first.sql")
        self.write("invalid.sql")
        with patch("migration_order_check.core.MAX_FILES", 2):
            self.assertEqual(audit_directory(self.root)["sql_file_count"], 2)
            self.write("2_second.sql")
            with self.assertRaises(AuditError):
                audit_directory(self.root)

    def test_per_file_byte_limit_accepts_exact_limit(self):
        self.write("1_first.sql", b"abcd")
        with patch("migration_order_check.core.MAX_BYTES", 4):
            self.assertTrue(audit_directory(self.root)["ok"])
            self.write("1_first.sql", b"abcde")
            with self.assertRaises(AuditError):
                audit_directory(self.root)

    def test_total_byte_limit_counts_all_sql_candidates(self):
        self.write("1_first.sql", b"ab")
        self.write("invalid.sql", b"cd")
        with patch("migration_order_check.core.MAX_TOTAL_BYTES", 4):
            self.assertEqual(audit_directory(self.root)["sql_file_count"], 2)
            self.write("2_second.sql", b"e")
            with self.assertRaises(AuditError):
                audit_directory(self.root)

    def test_audit_preserves_inputs_and_is_deterministic(self):
        for name, content in [("003_third.sql", b"SELECT 3;"),
                              ("1_first.sql", b"SELECT 1;"),
                              ("01_duplicate.sql", b" \n"),
                              ("NOTES.txt", b"leave me alone")]:
            self.write(name, content)
        before = {path.name: (path.read_bytes(), path.stat().st_mtime_ns)
                  for path in self.root.iterdir()}
        first = audit_directory(self.root)
        self.assertEqual(audit_directory(self.root), first)
        after = {path.name: (path.read_bytes(), path.stat().st_mtime_ns)
                 for path in self.root.iterdir()}
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
