#!/usr/bin/env python3
"""List units whose split target has a relocated call into its own function.

csplit copies relocations from config/2342/relocs.json into the split objects.
That file also lists the call from a __try body into the function's own
__finally block (the usual _lock_file/__try/__finally shape of CRT stdio code).
The compiler never emits a relocation for a call inside the same function:
Microsoft's own objects in xbox/lib/libcmt.lib have none, and neither does our
build. Such units can match every instruction and still fail the strict
relocation check, so they can't be marked Matching until relocs.json changes.

Recursive calls to the start of the function (offset 0) are real relocations
and are not reported.

Usage:
  .venv/bin/python tools/campaign/seh_finally_scan.py               # MISSING units
  .venv/bin/python tools/campaign/seh_finally_scan.py --all         # every unit
  .venv/bin/python tools/campaign/seh_finally_scan.py libs/libcmt/fprintf
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import build_env  # noqa: E402
from tools import coff_compare as cc  # noqa: E402

IMAGE_REL_I386_REL32 = 0x14


def unit_statuses(root: Path) -> dict[str, str]:
    config = json.loads((root / "config" / "config.json").read_text())
    statuses = {}
    for project in config["projects"]:
        for obj in project["objects"]:
            status = obj["status"]
            if not isinstance(status, str):
                status = json.dumps(status)
            statuses[obj["name"].rsplit(".", 1)[0]] = status
    return statuses


def internal_calls(path: Path) -> list[tuple[str, int, int]]:
    """Return (function, call site, target offset) for each mid-function call."""
    obj = cc.load(path)
    found = []
    for symbol in obj.get("symbols", []):
        name = symbol.get("name")
        if (not name or name.startswith(".") or symbol.get("section", 0) <= 0
                or symbol.get("value") != 0):
            continue
        try:
            info = cc.section_info(obj, name)
        except Exception:
            continue
        for relocation in info["relocations"]:
            target = relocation.get("target")
            if (relocation.get("type") == IMAGE_REL_I386_REL32
                    and isinstance(target, list) and target[0] == "internal"
                    and target[1] != 0):
                found.append((name, relocation["address"], target[1]))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("units", nargs="*", help="units to check, e.g. libs/libcmt/fprintf")
    parser.add_argument("--all", action="store_true", help="scan every unit, not only MISSING ones")
    args = parser.parse_args()

    statuses = unit_statuses(REPO_ROOT)
    if args.units:
        units = [u.rsplit(".", 1)[0] if u.endswith((".c", ".asm")) else u for u in args.units]
    elif args.all:
        units = sorted(statuses)
    else:
        units = sorted(u for u, s in statuses.items() if s == "MISSING")

    hits = 0
    for unit in units:
        path = build_env.object_path("split", unit, REPO_ROOT)
        if not path.is_file():
            if args.units:
                print(f"{unit}: no split object at {path}", file=sys.stderr)
            continue
        calls = internal_calls(path)
        if calls:
            hits += 1
            sites = ", ".join(f"{fn}+{site:#x} -> +{dest:#x}" for fn, site, dest in calls)
            print(f"{statuses.get(unit, '?'):12} {unit}  {sites}")
        elif args.units:
            print(f"{statuses.get(unit, '?'):12} {unit}  clear")
    if not args.units:
        print(f"{hits} affected unit(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
