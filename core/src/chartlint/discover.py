"""Choose which files to check: glob patterns over a list of paths or the working tree.

In CI the list is the pull request's changed files, which the PR's author controls. So
listed paths are treated as untrusted strings: they never reach a shell, absolute paths
and ``..`` are ignored, and the reader (``chartlint.cli``) refuses symbolic links and
files over the size limit.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath

DEFAULT_INCLUDE = ("**/*.vl.json", "**/*.py")

#: Directories the working-tree walk never enters: dependencies, caches, and dot-folders.
SKIP_DIRS = frozenset({"node_modules", "venv", "__pycache__", "site-packages", "dist", "build"})

_MATPLOTLIB_IMPORT = re.compile(rb"^[ \t]*(?:import|from)[ \t]+matplotlib\b", re.MULTILINE)


@cache
def glob_regex(pattern: str) -> re.Pattern[str]:
    """``*`` and ``?`` stay within one folder, ``**/`` spans any number of folders.

    Patterns are matched against forward-slash paths relative to the root, so
    ``**/*.py`` matches ``a.py`` and ``src/charts/a.py``. Everything else is literal.
    """
    pattern = pattern.strip().removeprefix("./")
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:[^/]*/)*")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out), re.DOTALL)


def matches(path: str, patterns: Iterable[str]) -> bool:
    return any(glob_regex(p).fullmatch(path) for p in patterns if p.strip())


def read_path_list(text: str) -> list[str]:
    """One path per line. A line in double quotes is a JSON string, so any name fits.

    ``gh api ... --jq '.filename | @json'`` writes this format, which keeps names with
    newlines or other odd characters intact.
    """
    paths: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith('"'):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, str):
                paths.append(value)
        else:
            paths.append(line)
    return paths


def _relative(path: str) -> str | None:
    """A clean relative path, or None for one that could point outside the root."""
    posix = PurePosixPath(path.replace("\\", "/"))
    if posix.is_absolute() or not posix.parts or ".." in posix.parts or ":" in posix.parts[0]:
        return None
    return posix.as_posix()


def _walk(root: Path) -> list[str]:
    found: list[str] = []
    for folder, dirs, files in os.walk(root):  # never follows directory symlinks
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        base = Path(folder).relative_to(root)
        found.extend((base / name).as_posix() for name in files)
    return found


@dataclass(frozen=True)
class Selection:
    paths: tuple[str, ...]
    over_limit: int  # matching files left out by ``max_files``


def select(
    root: Path, include: Sequence[str], listed: Sequence[str] | None, *, max_files: int
) -> Selection:
    """The files to check, sorted: ``listed`` (or, without a list, the working tree)
    filtered by ``include``, capped at ``max_files``."""
    candidates = _walk(root) if listed is None else [p for p in map(_relative, listed) if p]
    chosen = sorted({p for p in candidates if matches(p, include)})
    return Selection(tuple(chosen[:max_files]), max(0, len(chosen) - max_files))


def imports_matplotlib(head: bytes) -> bool:
    """Whether a .py file looks like a chart script, judged from its first bytes."""
    return _MATPLOTLIB_IMPORT.search(head) is not None
