"""Security rules for the GitHub Action (action.yml), checked on every commit.

GitHub expands ``${{ }}`` expressions into a run script's text *before* the shell sees it,
so an expression holding a pull request's data (a file name, a branch, a title) becomes
code. The action passes such values through environment variables instead; this test
fails if any run script contains an expression. It also requires third-party actions to be
pinned to a commit, and Python to run in safe-path mode so files in the pull request's
checkout can't shadow the modules it imports.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ACTION = REPO / "action.yml"


def _steps() -> list[str]:
    """The text of each step under ``runs.steps`` (a line-based split; action.yml is ours)."""
    text = ACTION.read_text(encoding="utf-8")
    body = text.split("\n  steps:\n", 1)[1]
    return [chunk for chunk in re.split(r"\n(?=    - )", "\n" + body) if chunk.strip()]


def _run_script(step: str) -> str:
    lines = step.splitlines()
    for i, line in enumerate(lines):
        match = re.match(r"^(\s*)run:\s*(.*)$", line)
        if not match:
            continue
        indent, inline = len(match.group(1)), match.group(2)
        if inline not in {"|", ">", "|-", ">-"}:
            return inline
        block = []
        for following in lines[i + 1 :]:
            if following.strip() and len(following) - len(following.lstrip()) <= indent:
                break
            block.append(following)
        return "\n".join(block)
    return ""


def test_steps_are_found() -> None:
    steps = _steps()
    assert len(steps) >= 6
    assert sum(1 for step in steps if _run_script(step)) >= 5


@pytest.mark.parametrize("step", _steps(), ids=lambda s: s.split("name: ", 1)[1].split("\n")[0])
def test_run_scripts_never_expand_expressions(step: str) -> None:
    assert "${{" not in _run_script(step), "pass values to run scripts through env: instead"


def test_actions_are_pinned_to_commits() -> None:
    uses = re.findall(r"uses:\s*(\S+)", ACTION.read_text(encoding="utf-8"))
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", ref), ref


def test_python_never_imports_from_the_checkout() -> None:
    for step in _steps():
        script = _run_script(step)
        if re.search(r"python\"?\s+(-\w\s+)*-m\b", script):
            assert "PYTHONSAFEPATH" in step or re.search(r"python\"?\s+-P\b", script), step


def test_comment_script_finds_its_comment_by_marker_and_author() -> None:
    from chartlint.github import MARKER

    script = (REPO / "action/comment.sh").read_text(encoding="utf-8")
    assert f"marker='{MARKER}'" in script
    assert "select(.user.login == env.ME and (.body | startswith(env.MARKER)))" in script
    assert "${{" not in script


def test_requirements_are_pinned_with_hashes() -> None:
    lines = (REPO / "action/requirements.txt").read_text(encoding="utf-8").splitlines()
    pins = [line for line in lines if "==" in line]
    assert any(line.startswith("pydantic==") for line in pins)
    for i, line in enumerate(lines):
        if "==" in line:
            assert "--hash=sha256:" in lines[i + 1], line


@pytest.mark.parametrize(
    "path", [ACTION, *sorted((REPO / ".github/workflows").glob("*.yml"))], ids=lambda p: p.name
)
def test_yaml_parses(path: Path) -> None:
    yaml = pytest.importorskip("yaml")  # installed with uvicorn[standard]; not a direct dependency
    assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8")), dict)
