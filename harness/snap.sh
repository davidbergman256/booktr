#!/bin/bash
# snap.sh NAME -> extracts committed tip of claude/pdf-hardening into $HARDEN_DIR/snaps/NAME; prints "DIR SHA"
# HARDEN_DIR: work dir containing harness/ and corpus/ (default: parent of this script). BOOKTR_REPO: the git checkout.
set -e
H="$(cd "$(dirname "$0")" && pwd)"; HD="${HARDEN_DIR:-$(dirname "$H")}"; REPO="${BOOKTR_REPO:?set BOOKTR_REPO}"
DEST="$HD/snaps/$1"; rm -rf "$DEST"; mkdir -p "$DEST"
SHA=$(git -C "$REPO" rev-parse claude/pdf-hardening)
git -C "$REPO" archive "$SHA" src tests | tar -x -C "$DEST"
echo "$DEST $SHA"
