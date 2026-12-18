#!/bin/bash
# Background pusher: commits corpus/ledger on the tools branch and pushes the last
# integrator-validated tip of claude/pdf-hardening. Run: harness/pusher.sh [interval_s]
H="$(cd "$(dirname "$0")/.." && pwd)"; IV="${1:-1200}"
push() { for i in 1 2 4 8; do git -C "$H" push "$@" && return 0; sleep $((i*5)); done; return 1; }
while true; do
  cd "$H"
  git add -A corpus reports workflow harness README.md .gitignore 2>/dev/null
  # never commit files over 20 MB
  git diff --cached --name-only -z | while IFS= read -r -d '' f; do
    [ -f "$f" ] && [ "$(stat -c %s "$f")" -gt 20000000 ] && git reset -q -- "$f" && echo "skip big $f"; done
  git diff --cached --quiet || git commit -q -m "Corpus and ledger snapshot $(date -u +%FT%TZ)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01JSbkCKCpwSceHUJBi3aSaP"
  push -u origin claude/pdf-hardening-tools
  TIP=$(cat "$H/integ-validated-tip" 2>/dev/null)
  [ -n "$TIP" ] && push origin "$TIP:refs/heads/claude/pdf-hardening"
  echo "$(date -u +%T) pushed tools=$(git rev-parse --short HEAD) integ=${TIP:0:8}"
  [ "$IV" = 0 ] && break; sleep "$IV"
done
