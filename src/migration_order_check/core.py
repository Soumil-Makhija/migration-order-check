"""Read-only checks for numbered SQL migration directories."""

import os
from pathlib import Path
import re
import stat

MAX_ENTRIES = 10_000
MAX_FILES = 1000
MAX_BYTES = 1_048_576
MAX_TOTAL_BYTES = 10_485_760
MAX_VERSION = 999_999_999
_NAME = re.compile(r"([0-9]{1,9})_[A-Za-z0-9][A-Za-z0-9_-]*\.sql", re.ASCII)


class AuditError(ValueError):
    """Invalid arguments, unsupported input, or an incomplete directory read."""


def audit_directory(path: str | Path, start: int = 1) -> dict:
    """Audit stable direct-child SQL files and return a JSON-compatible report."""
    if type(start) is not int or not 1 <= start <= MAX_VERSION:
        raise AuditError(f"start must be an integer from 1 to {MAX_VERSION}")
    directory = Path(path)
    candidates = []
    try:
        with os.scandir(directory) as entries:
            for count, entry in enumerate(entries, 1):
                if count > MAX_ENTRIES:
                    raise AuditError(f"directory exceeds {MAX_ENTRIES} entries")
                if Path(entry.name).suffix.lower() != ".sql":
                    continue
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    raise AuditError("SQL candidates must be regular files, without symlinks")
                candidates.append(entry.name)
                if len(candidates) > MAX_FILES:
                    raise AuditError(f"directory exceeds {MAX_FILES} SQL files")
    except OSError as error:
        raise AuditError("cannot read migration directory") from error

    issues = []
    versions = {}
    total_bytes = 0
    for filename in sorted(candidates):
        # The second regular-file check catches changes since directory enumeration.
        # Stable input is required; this is not a concurrent-writer snapshot.
        candidate = directory / filename
        try:
            metadata = candidate.lstat()
            if not stat.S_ISREG(metadata.st_mode):
                raise AuditError("SQL candidates must remain regular files")
            with candidate.open("rb") as stream:
                content = stream.read(MAX_BYTES + 1)
        except OSError as error:
            raise AuditError("cannot read a SQL candidate") from error
        if len(content) > MAX_BYTES:
            raise AuditError(f"SQL file exceeds {MAX_BYTES} bytes")
        total_bytes += len(content)
        if total_bytes > MAX_TOTAL_BYTES:
            raise AuditError(f"SQL files exceed {MAX_TOTAL_BYTES} total bytes")
        try:
            sql = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise AuditError("SQL files must use UTF-8 encoding") from error
        if not sql.strip():
            issues.append({"kind": "empty_sql", "files": [filename]})
        match = _NAME.fullmatch(filename)
        if not match or int(match[1]) == 0:
            issues.append({"kind": "invalid_name", "files": [filename]})
            continue
        version = int(match[1])
        versions.setdefault(version, []).append(filename)
        if version < start:
            issues.append({"kind": "below_start", "files": [filename], "version": version})

    if not candidates:
        issues.append({"kind": "no_migrations", "files": []})
    for version, filenames in sorted(versions.items()):
        if len(filenames) > 1:
            issues.append({"kind": "duplicate_version", "files": filenames, "version": version})
    expected = start
    for version in sorted(version for version in versions if version >= start):
        if version > expected:
            issues.append({"kind": "missing_versions", "files": [], "start": expected, "end": version - 1})
        expected = version + 1
    return {
        "schema_version": 1,
        "ok": not issues,
        "sql_file_count": len(candidates),
        "migration_count": sum(len(filenames) for filenames in versions.values()),
        "start_version": start,
        "issues": issues,
    }
