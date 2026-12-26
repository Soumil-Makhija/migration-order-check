# Migration Order Check

Catch missing migration versions, duplicate numbers and empty SQL files before
shipping a migration directory. This read-only CLI checks filenames and file
contents locally. It never executes SQL or connects to a database. Requires
Python 3.11 or newer; no runtime dependencies.

## Install and try

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/migration-order-check examples/clean --format json
```

On Windows, use `.venv\Scripts\python.exe` and
`.venv\Scripts\migration-order-check.exe`. After installation, the module command
`python -m migration_order_check` accepts the same arguments.

The clean example exits **0** and reports:

```json
{
  "schema_version": 1,
  "ok": true,
  "sql_file_count": 2,
  "migration_count": 2,
  "start_version": 1,
  "issues": []
}
```

For a human-readable report, omit `--format json`:

```sh
migration-order-check examples/clean
migration-order-check examples/broken --format json
```

The broken example exits **1**: version 2 is missing, `0003_add_labels.sql` and
`3_duplicate.sql` both claim version 3, and `0004_empty.sql` is empty. Exit **2** means invalid arguments, an I/O error, an input limit or
invalid UTF-8; the command cannot complete the check.

## Naming and version rules

Migration filenames must match:

```text
[0-9]{1,9}_[A-Za-z0-9][A-Za-z0-9_-]*\.sql
```

The numeric version must be positive. Padding is optional, so `3_change.sql` and
`0003_change.sql` refer to the same version and cannot coexist. Descriptions use
ASCII letters, digits, underscores and hyphens; the extension must be lowercase.

Versions start at 1 by default. For a directory whose retained history begins
elsewhere, select its first expected version:

```sh
migration-order-check migrations --start 42
```

`--start` accepts 1 through 999999999. Earlier files produce `below_start` issues.
Missing versions are checked from the selected start through the greatest valid
version found. Consecutive missing numbers form one inclusive range, so a large
gap does not produce millions of report entries. The tool does not expect a
version after the greatest one present. A directory without SQL candidates
produces `no_migrations` and exits 1.

## What gets checked

Only direct children whose suffix is `.sql`, ignoring extension case, are
candidates. A filename ending in `.SQL` is therefore checked and reported as
`invalid_name`. Other suffixes are ignored, and subdirectories are not searched.
Candidate symlinks and nonregular files are refused with exit 2.

SQL files must be UTF-8; an initial UTF-8 BOM is accepted. Empty files and files
containing only whitespace produce `empty_sql`. Comments-only SQL counts as
nonempty: there is no SQL syntax or comment parsing.

The limits are 10,000 directory entries, 1,000 SQL candidates, 1 MiB per SQL file
and 10 MiB of SQL input in total. Use a stable local directory; concurrent changes
are not guaranteed to form a consistent snapshot.

## JSON reports

Schema version 1 reports `ok`, `sql_file_count`, `migration_count`,
`start_version` and `issues`. `migration_count` counts candidates with valid
migration names, including duplicates. Each issue has `kind` and `files`:

| Kind | Additional fields | Meaning |
| --- | --- | --- |
| `duplicate_version` | `version` | Several files use the same numeric version. |
| `missing_versions` | `start`, `end` | An inclusive range is absent. |
| `below_start` | `version` | A file precedes the selected baseline. |
| `empty_sql` | — | A file has no non-whitespace content. |
| `invalid_name` | — | A SQL candidate does not follow the naming rule. |
| `no_migrations` | — | No SQL candidates were found. |

Reports identify filenames and versions; they do not contain SQL source text.
This tool checks directory consistency. It does not track applied migrations,
compare historical contents, validate database compatibility or replace a
migration runner.

## Development

```sh
python -m pip install .
python -m unittest discover -s tests -v
python scripts/smoke_install.py
python -m pip check
```

GitHub Actions checks installation and tests on Ubuntu and Windows with Python
3.11 and 3.14. Source-only tests can use `PYTHONPATH=src`.
