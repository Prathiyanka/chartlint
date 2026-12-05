# The ChartLint GitHub Action

The action checks the charts a pull request changes and comments with what's misleading
and how to fix it. It reads charts without running them: Vega-Lite `.json` specs, and
matplotlib scripts through the same static parser as the web app.

## Setup

```yaml
# .github/workflows/chartlint.yml
name: ChartLint
on: pull_request # never pull_request_target (see below)

permissions:
  contents: read
  pull-requests: write # for the comment; without it you still get annotations

jobs:
  chartlint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: Prathiyanka/chartlint@v1
        with:
          paths: |
            charts/**/*.vl.json
            notebooks/**/*.py
```

## Inputs

| Input | Default | What it does |
|---|---|---|
| `paths` | `**/*.vl.json` and `**/*.py` | Glob patterns, one per line. `*` stays in one folder, `**/` spans folders. `.py` files that don't import matplotlib are skipped. |
| `fail-on` | `high` | Fail the check on issues at least this severe: `high` (serious), `medium` (moderate or serious, stricter), `low`, or `never`. Every issue is reported either way. |
| `changed-only` | `true` | On pull requests, check only the files the pull request changes. Otherwise, every matching file in the checkout. |
| `comment` | `true` | Post the report as a pull request comment and update it on each push. |
| `max-files` | `50` | Check at most this many files; the rest are listed as not checked. |
| `max-file-size` | `1000000` | Skip larger chart files (bytes), with a note. |
| `github-token` | `github.token` | Lists the pull request's files and writes the comment. |

Outputs: `report` (the Markdown report's path) and `status` (`0` passed, `1` an issue
reached `fail-on`, `2` the action couldn't run).

## What you get

- **One comment per pull request**, updated in place: a verdict and score per chart,
  numbered notes with severity, and the automatic fix for each. Files it couldn't read,
  or skipped for size, are listed under "Not checked" instead of failing the run.
- **Annotations** on the changed files: serious issues as errors, moderate ones as
  warnings, the rest as notices.
- **The job summary** repeats the report, which is how fork pull requests see it.

## Security

The action treats everything in a pull request as hostile, because on a public repository
anyone can open one.

- **It never runs the pull request's code.** matplotlib scripts are parsed with Python's
  `ast` module and literal evaluation only. Code it can't read without running (loops,
  file reads, computed values) is reported with its line number, not executed.
- **Use `on: pull_request`, never `pull_request_target`.** `pull_request_target` runs
  with a write token and secrets even for pull requests from forks, which is how CI gets
  hijacked. With `pull_request`, forks get a read-only token: the comment step can't post,
  so the action falls back to annotations and the job summary. The action warns if it
  sees `pull_request_target`.
- **Pull request data never becomes shell code.** File names, titles and inputs reach the
  action's scripts only through environment variables, never as `${{ }}` text inside a
  `run:` script, where GitHub would paste them in before the shell runs. A test fails on
  any expression in a run script, and the self-test workflow creates chart files named
  `$(touch pwned).vl.json`, `` `touch pwned`.vl.json ``, with quotes, a newline, and a
  leading `--`, then checks nothing ran.
- **Python can't import from the checkout.** `python -m` normally puts the working folder
  (the pull request's files) first on `sys.path`, so a pull request adding `pip.py` or
  `pydantic/` could run code. The action runs Python in safe-path mode.
- **The comment can't be turned against anyone.** File names go in code spans. All other
  text is escaped so it can't `@mention` people, cross-reference issues, link URLs, inject
  HTML, or reverse itself with bidirectional-override characters. This was checked against
  GitHub's own Markdown renderer.
- **Annotations can't smuggle workflow commands.** Their text is encoded, so a chart title
  containing a newline and `::set-output` stays text.
- **It edits only its own comment,** found by a hidden marker *and* its author.
- **Symbolic links aren't followed,** so a pull request can't point a "chart" at a file
  outside the repository. Absolute paths and `..` are ignored.
- **Size limits:** `max-files` and `max-file-size`, and deeply nested input is reported as
  unreadable instead of crashing.
- **Pinned dependencies:** `actions/setup-python` is pinned to a commit, and Python
  packages install from wheels with hashes exported from `uv.lock`.

## Maintaining it

- `action/requirements.txt` is generated; CI fails if it drifts from `uv.lock`:
  `uv export --package chartlint --no-dev --no-emit-project --no-emit-workspace --no-header --format requirements.txt --frozen -o action/requirements.txt`
- `.github/workflows/action-selftest.yml` runs the action from this checkout on
  `action/fixtures/` and the hostile files; `action/selftest.py` checks the report.
- `.github/workflows/chartlint.yml` runs it on this repository's own pull requests.
- Releases: tag `v1.x.y`, then move `v1` to it.
