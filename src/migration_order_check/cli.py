"""Text and JSON reports with automation-friendly exit codes."""

import argparse
import json
import sys

from . import __version__
from .core import AuditError, MAX_VERSION, audit_directory


def _start(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("start must be a positive integer") from error
    if not 1 <= result <= MAX_VERSION:
        raise argparse.ArgumentTypeError(f"start must be from 1 to {MAX_VERSION}")
    return result


def render_text(report: dict) -> str:
    lines = [f"{report['sql_file_count']} SQL file(s), {report['migration_count']} valid migration name(s)."]
    for issue in report["issues"]:
        kind = issue["kind"]
        files = ", ".join(json.dumps(name, ensure_ascii=True) for name in issue["files"])
        if kind == "missing_versions":
            lines.append(f"missing_versions: {issue['start']}..{issue['end']}")
        elif "version" in issue:
            lines.append(f"{kind} {issue['version']}: {files}")
        elif files:
            lines.append(f"{kind}: {files}")
        else:
            lines.append(kind)
    lines.append("Migration sequence is clean." if report["ok"] else f"{len(report['issues'])} issue(s) found.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check numbered SQL migration files without executing SQL.")
    parser.add_argument("directory", help="directory containing numbered SQL files")
    parser.add_argument("--start", type=_start, default=1, metavar="N", help="first expected version (default: 1)")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="report format (default: text)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)
    try:
        report = audit_directory(args.directory, args.start)
    except AuditError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.format == "json" else render_text(report))
    return 0 if report["ok"] else 1
