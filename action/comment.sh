#!/usr/bin/env bash
# Post or update ChartLint's pull request comment. Called by action.yml.
#
# Inputs (environment): GH_TOKEN, REPO, PR_NUMBER, and REPORT, the Markdown file (empty
# when no chart files matched). The comment is found by its hidden marker *and* its
# author, so ChartLint only ever edits a comment it wrote itself.
set -euo pipefail

marker='<!-- chartlint-report -->'

# A GITHUB_TOKEN can't read /user; its comments are written as github-actions[bot].
if ! me=$(gh api user --jq .login 2>/dev/null); then
  me='github-actions[bot]'
fi

# No `| head` here: with pipefail, gh dying of SIGPIPE would lose the id we found.
ids=$(ME="$me" MARKER="$marker" gh api --paginate \
  "repos/$REPO/issues/$PR_NUMBER/comments" \
  --jq '.[] | select(.user.login == env.ME and (.body | startswith(env.MARKER))) | .id') || ids=''
existing=${ids%%$'\n'*}

body="$RUNNER_TEMP/chartlint-comment.md"
if [ -n "${REPORT:-}" ] && [ -s "$REPORT" ]; then
  cp "$REPORT" "$body"
elif [ -n "$existing" ]; then
  printf '%s\n### ChartLint\n\nNo chart files in this pull request any more.\n' "$marker" > "$body"
else
  echo "No chart files matched; not commenting."
  exit 0
fi

if [ -n "$existing" ]; then
  request=(-X PATCH "repos/$REPO/issues/comments/$existing")
else
  request=(-X POST "repos/$REPO/issues/$PR_NUMBER/comments")
fi

if gh api "${request[@]}" -F "body=@$body" --silent; then
  if [ -n "$existing" ]; then echo "Updated the ChartLint comment."; else echo "Posted the ChartLint comment."; fi
else
  # Pull requests from forks get a read-only token. The annotations and the job summary
  # still show every issue, so this isn't a failure.
  echo "::notice title=ChartLint::Couldn't comment on the pull request (the token is probably read-only, as it is for forks). The job summary and annotations have the full report."
fi
