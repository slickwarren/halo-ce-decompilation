"""Host-neutral build paths and compiler invocation for repository tools.

The ninja build keeps objects under ``build/<version>/{base,split}/`` and, on
hosts other than Windows, runs the Windows compiler through a wrapper (wibo or
wine) recorded in ``build.ninja``. Older tools assumed ``build/{base,split}/``
and a Windows host that can execute ``CL.Exe`` directly. These helpers answer
both questions from the generated build files instead:

* ``object_path`` reads ``objdiff.json`` for a unit's target (split) or base
  object, falling back to the single ``build/*/<tree>/`` match and then to the
  legacy unversioned layout.
* ``compiler_command`` returns the wrapper tokens from the ``cl`` rule followed
  by the compiler, honouring ``HALO_CL`` (compiler) and ``HALO_WRAPPER``
  (wrapper; set it to an empty string for none).
* ``path_arg`` spells an absolute host path so the Windows compiler does not
  mistake it for a ``/option`` (``/tmp/x.c`` becomes ``Z:/tmp/x.c``).

Only the standard library is used, so tools can import this either as
``tools.build_env`` or, after putting ``tools`` on ``sys.path``, as
``build_env``.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Dict, List, Optional, Union

REPO_ROOT = Path(__file__).resolve().parents[1]
IS_WINDOWS = os.name == "nt"

PathLike = Union[str, Path]

_TREE_KEYS = {"split": "target_path", "base": "base_path"}
_COMPILER_NAME = "cl.exe"


def _root(root: Optional[PathLike]) -> Path:
    return Path(root) if root is not None else REPO_ROOT


def _clean(path: str) -> str:
    return path.replace("\\", "/")


def ninja_logical_text(root: Optional[PathLike] = None) -> str:
    """Return build.ninja with ``$``-newline continuations joined."""

    text = (_root(root) / "build.ninja").read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\$\r?\n[ \t]*", "", text)


def _command_tokens(command: str) -> List[str]:
    tokens = re.findall(r'"[^"]*"|\S+', command)
    return [token[1:-1] if token.startswith('"') and token.endswith('"') else token
            for token in tokens]


def ninja_rule_command(rule: str, root: Optional[PathLike] = None) -> Optional[str]:
    """Return the ``command`` of a ninja rule, or None when it is absent."""

    try:
        text = ninja_logical_text(root)
    except FileNotFoundError:
        return None
    match = re.search(
        r"(?m)^rule " + re.escape(rule) + r"\n((?:[ \t]+.*\n?)*)", text)
    if not match:
        return None
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("command = "):
            return line[len("command = "):]
    return None


def _resolve_tool(token: str, root: Path) -> str:
    candidate = root / _clean(token)
    if not Path(token).is_absolute() and candidate.exists():
        return str(candidate)
    return token


def ninja_compiler_split(root: Optional[PathLike] = None) -> Optional[tuple]:
    """Split the ``cl`` rule into (wrapper tokens, compiler token).

    Returns None when build.ninja or its ``cl`` rule is missing, or when no
    token names ``CL.Exe``.
    """

    command = ninja_rule_command("cl", root)
    if command is None:
        return None
    tokens = _command_tokens(command)
    for index, token in enumerate(tokens):
        if _clean(token).rsplit("/", 1)[-1].lower() == _COMPILER_NAME:
            return tokens[:index], token
    return None


def compiler_path(root: Optional[PathLike] = None) -> Path:
    """Return the compiler: ``HALO_CL`` or the repository's XDK ``CL.Exe``."""

    override = os.environ.get("HALO_CL")
    if override:
        return Path(override)
    return _root(root) / "xbox" / "bin" / "vc7" / "CL.Exe"


def compiler_wrapper(root: Optional[PathLike] = None) -> List[str]:
    """Return the tokens that run a Windows tool on this host.

    ``HALO_WRAPPER`` wins when set. Otherwise the wrapper is whatever precedes
    the compiler in build.ninja's ``cl`` rule. Without build.ninja, Windows
    needs none, and other hosts use ``build/tools/wibo`` when it exists or
    ``wine``.
    """

    base = _root(root)
    override = os.environ.get("HALO_WRAPPER")
    if override is not None:
        return shlex.split(override)
    split = ninja_compiler_split(base)
    if split is not None:
        return [_resolve_tool(token, base) for token in split[0]]
    if IS_WINDOWS:
        return []
    wibo = base / "build" / "tools" / "wibo"
    return [str(wibo)] if wibo.is_file() else ["wine"]


def compiler_command(root: Optional[PathLike] = None,
                     compiler: Optional[PathLike] = None) -> List[str]:
    """Return argv that runs the VC7 compiler on this host."""

    executable = Path(compiler) if compiler is not None else compiler_path(root)
    return compiler_wrapper(root) + [str(executable)]


def windows_tool_command(tool: PathLike, root: Optional[PathLike] = None) -> List[str]:
    """Return argv that runs another Windows executable (ml.exe, link.exe)."""

    return compiler_wrapper(root) + [str(tool)]


def path_arg(path: PathLike) -> str:
    """Spell a path for a Windows tool's command line on this host.

    Absolute POSIX paths begin with ``/``, which the Microsoft tools read as an
    option prefix; wibo and wine both map ``Z:`` to the host root.
    """

    text = str(path)
    if not IS_WINDOWS and text.startswith("/"):
        return "Z:" + text
    return text


_OBJDIFF_CACHE: Dict[str, tuple] = {}


def objdiff_units(root: Optional[PathLike] = None) -> Dict[str, dict]:
    """Return objdiff.json units keyed by unit name (empty when absent)."""

    path = _root(root) / "objdiff.json"
    try:
        mtime = path.stat().st_mtime_ns
    except FileNotFoundError:
        return {}
    cached = _OBJDIFF_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    units = {_clean(unit["name"]): unit for unit in data.get("units", [])}
    _OBJDIFF_CACHE[str(path)] = (mtime, units)
    return units


def _strip_obj_suffix(unit: str) -> str:
    unit = _clean(unit)
    return unit[:-4] if unit.lower().endswith(".obj") else unit


def object_path(tree: str, unit: str, root: Optional[PathLike] = None) -> Path:
    """Return a unit's ``split`` (target) or ``base`` (rebuilt) object path."""

    if tree not in _TREE_KEYS:
        raise ValueError(f"tree must be 'split' or 'base', not {tree!r}")
    base = _root(root)
    unit = _strip_obj_suffix(unit)
    entry = objdiff_units(base).get(unit)
    if entry and entry.get(_TREE_KEYS[tree]):
        return base / _clean(entry[_TREE_KEYS[tree]])
    matches = sorted(base.glob(f"build/*/{tree}/{unit}.obj"))
    if len(matches) == 1:
        return matches[0]
    return base / "build" / tree / Path(str(Path(*unit.split("/"))) + ".obj")


def unit_cflags(unit: str, root: Optional[PathLike] = None) -> List[str]:
    """Return the compiler flags ninja uses for a unit's base object.

    ``/I"dir"`` tokens are returned as ``/Idir``. Raises KeyError when the
    unit has no ``cl`` build edge.
    """

    base = _root(root)
    unit = _strip_obj_suffix(unit)
    obj = object_path("base", unit, base)
    try:
        relative = obj.relative_to(base).as_posix()
    except ValueError:
        relative = obj.as_posix()
    escaped = relative.replace("$", "$$").replace(" ", "$ ").replace(":", "$:")
    pattern = r"[/\\]".join(re.escape(part) for part in escaped.split("/"))
    text = ninja_logical_text(base)
    match = re.search(r"(?m)^build " + pattern + r": cl .*\n((?:[ \t]+.*\n?)*)", text)
    if not match:
        raise KeyError(f"no cl build edge for {unit} in build.ninja")
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("cflags = "):
            flags = line[len("cflags = "):]
            break
    else:
        raise KeyError(f"no cflags for {unit} in build.ninja")
    tokens = re.findall(r'/I"[^"]+"|\S+', flags)
    return [("/I" + token[3:-1]) if token.startswith('/I"') else token
            for token in tokens]
