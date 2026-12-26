"""Exercise both installed entry points outside the checkout; no dependencies."""

import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


def main():
    console = Path(sysconfig.get_path("scripts")) / (
        "migration-order-check.exe" if os.name == "nt" else "migration-order-check"
    )
    if not console.is_file():
        raise RuntimeError(f"installed console command missing: {console}")
    commands = [[sys.executable, "-I", "-m", "migration_order_check"], [str(console)]]
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name in ("clean", "broken", "invalid"):
            (root / name).mkdir()
        (root / "clean" / "1_initial.sql").write_bytes(b"SELECT 1;\n")
        (root / "broken" / "1_first.sql").write_bytes(b"SELECT 1;")
        (root / "broken" / "0001_alias.sql").write_bytes(b" \n")
        (root / "broken" / "3_third.sql").write_bytes(b"SELECT 3;")
        (root / "invalid" / "1_bad.sql").write_bytes(b"\xffPRIVATE_SOURCE_MARKER")
        before = {str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
                  for path in root.rglob("*") if path.is_file()}
        for command in commands:
            for directory, expected in [("clean", 0), ("broken", 1), ("invalid", 2)]:
                result = subprocess.run(
                    [*command, str(root / directory), "--format", "json"],
                    cwd=root, env=environment, capture_output=True,
                    text=True, encoding="utf-8", timeout=15,
                )
                if result.returncode != expected:
                    raise RuntimeError(f"{command} {directory}: expected {expected}, "
                                       f"got {result.returncode}: {result.stderr}")
                if expected == 2:
                    if result.stdout or "UTF-8" not in result.stderr or "PRIVATE_SOURCE_MARKER" in result.stderr:
                        raise RuntimeError("invalid UTF-8 did not produce a source-free error")
                else:
                    report = json.loads(result.stdout)
                    if result.stderr or report["ok"] != (expected == 0):
                        raise RuntimeError("unexpected report or stderr")
                    if expected == 1 and {item["kind"] for item in report["issues"]} != {
                        "empty_sql", "duplicate_version", "missing_versions",
                    }:
                        raise RuntimeError("installed findings differ from expected fixture")
        after = {str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
                 for path in root.rglob("*") if path.is_file()}
        if after != before:
            raise RuntimeError("audit changed input files")
    print("6 installed CLI cases passed outside the checkout; inputs unchanged.")


if __name__ == "__main__":
    main()
