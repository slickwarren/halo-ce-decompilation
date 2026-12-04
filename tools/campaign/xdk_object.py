#!/usr/bin/env python3
"""Extract Microsoft's original objects from the XDK libraries in xbox/lib.

The SDK units (libcmt, xapilib, dsound, xnet, d3d8, d3dx8, xkbd) were linked
from these .lib archives, so each archive holds an independent copy of the
object we are trying to reproduce, with its real relocations and symbol names.
The XDK here is 3823.1 (August 2001); compare a member with the split target
before relying on it.

Usage:
  .venv/bin/python tools/campaign/xdk_object.py libcmt --list [fprint]
  .venv/bin/python tools/campaign/xdk_object.py libcmt fprintf stream
      -> scratch/xdk/libcmt/fprintf.obj, scratch/xdk/libcmt/stream.obj
Then inspect with `objdump -dr <obj>` or `tinfo.py --object <obj>`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path, PureWindowsPath

REPO_ROOT = Path(__file__).resolve().parents[2]


def find_library(name: str) -> Path:
    wanted = name.lower().removesuffix(".lib") + ".lib"
    for path in (REPO_ROOT / "xbox" / "lib").iterdir():
        if path.name.lower() == wanted:
            return path
    raise SystemExit(f"no {wanted} in {REPO_ROOT / 'xbox' / 'lib'}")


def members(library: Path):
    """Yield (member path inside the archive, bytes) for each object member."""
    data = library.read_bytes()
    if data[:8] != b"!<arch>\n":
        raise SystemExit(f"{library} is not an archive")
    position, long_names = 8, b""
    while position + 60 <= len(data):
        header = data[position:position + 60]
        name = header[:16].decode("latin-1").strip()
        size = int(header[48:58])
        body = data[position + 60:position + 60 + size]
        position += 60 + size + (size & 1)
        if name == "//":
            long_names = body
        elif name == "/":
            continue  # linker members
        elif name.startswith("/") and name[1:].isdigit():
            start = int(name[1:])
            end = long_names.find(b"\0", start)
            yield long_names[start:end].decode("latin-1"), body
        else:
            yield name.rstrip("/"), body


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("library", help="XDK library name, e.g. libcmt or xapilib")
    parser.add_argument("names", nargs="*", help="object names without .obj, e.g. fprintf")
    parser.add_argument("--list", action="store_true", help="list members (filtered by names)")
    parser.add_argument("--out", type=Path, default=None, help="output folder")
    args = parser.parse_intermixed_args()

    library = find_library(args.library)
    out = args.out or REPO_ROOT / "scratch" / "xdk" / library.stem.lower()
    wanted = {n.lower().removesuffix(".obj") for n in args.names}
    found: dict[str, int] = {}
    for member, body in members(library):
        stem = PureWindowsPath(member).stem.lower()
        if args.list:
            if not wanted or any(w in stem for w in wanted):
                print(member)
            continue
        if stem in wanted:
            out.mkdir(parents=True, exist_ok=True)
            count = found.get(stem, 0)
            target = out / (f"{stem}.obj" if count == 0 else f"{stem}.{count}.obj")
            target.write_bytes(body)
            found[stem] = count + 1
            print(f"{member} -> {target.relative_to(REPO_ROOT) if target.is_relative_to(REPO_ROOT) else target}")
    missing = wanted - set(found)
    if missing and not args.list:
        print(f"not in {library.name}: {', '.join(sorted(missing))}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
