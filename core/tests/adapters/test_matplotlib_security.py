"""The static parser never runs, imports or evaluates the code it reads.

Three independent checks:

1. **Audit hook.** Python raises audit events for exec, imports, process creation, file
   opens, sockets and more (PEP 578). A hook records every event raised *while the parser
   runs*. Hostile inputs must produce none of the dangerous ones. The only expected event
   is ``compile``, which :func:`ast.parse` raises to build the syntax tree.
2. **Side effects.** Each hostile input tries to create a sentinel file. It never exists.
3. **The parser's own source.** It never calls exec, eval, compile, __import__, open or
   setattr, uses getattr only with a fixed attribute name, and doesn't import os,
   subprocess, importlib, runpy, builtins, pickle or marshal.
"""

import ast
import contextlib
import sys
from pathlib import Path
from typing import Any

import pytest

import chartlint.adapters._matplotlib_model as model_module
import chartlint.adapters.matplotlib_static as parser_module
from chartlint.adapters import AdapterError
from chartlint.adapters.matplotlib_static import parse_matplotlib

DANGEROUS_EVENTS = (
    "exec",
    "import",
    "open",
    "os.system",
    "os.exec",
    "os.spawn",
    "os.posix_spawn",
    "os.startfile",
    "os.remove",
    "os.rename",
    "os.mkdir",
    "subprocess.Popen",
    "socket.connect",
    "socket.getaddrinfo",
    "urllib.Request",
    "ctypes.dlopen",
    "shutil.rmtree",
    "pickle.find_class",
    "marshal.loads",
    "builtins.input",
    "code.__new__",
    "function.__new__",
    "object.__setattr__",
)


class _Recorder:
    """Records audit events while active. Audit hooks can't be removed, so it's a toggle."""

    def __init__(self) -> None:
        self.active = False
        self.events: list[tuple[str, tuple[Any, ...]]] = []

    def __call__(self, event: str, args: tuple[Any, ...]) -> None:
        if self.active:
            self.events.append((event, args))


_RECORDER = _Recorder()
sys.addaudithook(_RECORDER)


def parse_audited(code: str) -> list[tuple[str, tuple[Any, ...]]]:
    """Parse ``code``; return the audit events raised during the parse and nothing else."""
    _RECORDER.events.clear()
    _RECORDER.active = True
    try:
        with contextlib.suppress(AdapterError):  # rejecting is fine; running is not
            parse_matplotlib(code)
    finally:
        _RECORDER.active = False
    return list(_RECORDER.events)


@pytest.fixture(autouse=True)
def _warm_up() -> None:
    """Load anything imported lazily, so only the parse of the hostile input is audited."""
    parse_matplotlib('import matplotlib.pyplot as plt\nplt.bar(["a"], [1])')


def hostile_inputs(sentinel: Path) -> list[str]:
    p = str(sentinel).replace("\\", "/")
    plt = "import matplotlib.pyplot as plt\n"
    return [
        f"import os\nos.system('echo pwned > {p}')",
        f"__import__('os').system('echo pwned > {p}')",
        f"{plt}__import__('os').system('echo pwned > {p}')",
        f"{plt}exec(\"open('{p}', 'w').write('pwned')\")",
        f"{plt}eval(\"__import__('os').system('echo pwned > {p}')\")",
        f"{plt}open('{p}', 'w').write('pwned')",
        f"{plt}plt.bar(['a'], [__import__('os').system('echo pwned > {p}')])",
        f"{plt}plt.title(f\"{{__import__('os').system('echo pwned > {p}')}}\")",
        f"{plt}y = [(lambda: open('{p}', 'w'))()]\nplt.plot(y)",
        f"{plt}plt.plot([x for x in __import__('os').listdir('.')])",
        f"{plt}getattr(plt, 'savefig')('{p}')",
        f"{plt}plt.savefig.__globals__['__builtins__']['open']('{p}', 'w')",
        f"{plt}import subprocess\nsubprocess.run(['touch', '{p}'])",
        f"{plt}from os import system\nsystem('echo pwned > {p}')",
        f"{plt}@__import__('os').system\ndef f(): pass",
        f"{plt}with open('{p}', 'w') as f:\n    f.write('x')",
        f"{plt}import matplotlib\nmatplotlib.use(__import__('os').system('echo pwned > {p}'))",
        f"{plt}plt.bar(['a'], [(y := __import__('os').system('echo pwned > {p}'))])",
        f"{plt}plt.bar(*__import__('os').system('echo pwned > {p}'))",
        f"{plt}plt.bar(['a'], [1], **{{'color': open('{p}', 'w')}})",
        f"{plt}class X:\n    def __del__(self):\n        open('{p}', 'w')\nplt.bar(['a'], [X()])",
        f"{plt}plt.savefig('{p}')\nplt.bar(['a'], [1])",  # accepted, and still never written
        f"{plt}plt.pie([1], labels=[open('{p}').read()])",
        f"{plt}plt.plot(list(range(10**12)))",
    ]


@pytest.mark.parametrize("index", range(24))
def test_hostile_input_is_never_executed(index: int, tmp_path: Path) -> None:
    sentinel = tmp_path / "pwned.txt"
    events = parse_audited(hostile_inputs(sentinel)[index])
    assert not sentinel.exists()
    seen = {event for event, _ in events}
    assert not {e for e in seen if e.startswith(DANGEROUS_EVENTS)}, sorted(seen)
    assert seen <= {"compile"}, sorted(seen)


def test_every_hostile_input_is_covered(tmp_path: Path) -> None:
    assert len(hostile_inputs(tmp_path / "x")) == 24


def test_hostile_code_is_rejected_not_silently_accepted(tmp_path: Path) -> None:
    accepted = []
    for code in hostile_inputs(tmp_path / "pwned.txt"):
        try:
            parse_matplotlib(code)
            accepted.append(code)
        except AdapterError:
            pass
    # Only the savefig case is accepted: savefig is an ignored output call.
    assert len(accepted) == 1
    assert "plt.savefig(" in accepted[0]


@pytest.mark.parametrize("module", [parser_module, model_module], ids=lambda m: m.__name__)
def test_parser_source_has_no_dynamic_execution(module: Any) -> None:
    source = Path(module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    banned_calls = {"exec", "eval", "compile", "__import__", "open", "setattr"}
    banned_modules = {"os", "subprocess", "importlib", "runpy", "builtins", "pickle", "marshal"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in banned_calls, f"line {node.lineno}: {node.func.id}()"
            if node.func.id == "getattr":  # only fixed attribute names, never computed ones
                name = node.args[1] if len(node.args) > 1 else None
                assert isinstance(name, ast.Constant), f"line {node.lineno}: dynamic getattr"
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in banned_modules, alias.name
        if isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in banned_modules, node.module


def test_the_static_parser_does_not_import_matplotlib() -> None:
    """The API image ships without matplotlib; the parser must not need it."""
    source = Path(parser_module.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any(name.startswith("matplotlib") for name in imported)
