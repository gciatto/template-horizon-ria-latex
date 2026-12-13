#!/usr/bin/env bash
# Publish dist/* as release $VERSION at $COMMIT_SHA. Needs GH_TOKEN and GH_REPO.
set -euo pipefail
# Existing releases are never edited or overwritten, including reruns.
if gh release view "$VERSION" >/dev/null 2>&1; then
  echo "Release $VERSION already exists; keeping its existing assets."
  echo "action=preserved existing release" >> "$GITHUB_OUTPUT"
  exit 0
fi
if gh api --silent "repos/$GH_REPO/git/ref/tags/$VERSION" 2>/dev/null; then
  echo "Tag $VERSION already exists without a release; refusing to reuse it."
  exit 1
fi
# The notes are the build's check summary: every check, problem, warning and unfinished item.
notes=$(mktemp)
{
  printf 'Horizon Europe RIA template built at UTC version %s from commit %s. ' "$VERSION" "$COMMIT_SHA"
  printf 'Includes source, Part A and B PDFs with and without guidance, validation reports and SHA-256 hashes.\n\n'
  cat "dist/he-ria26-$VERSION-checks.md" 2>/dev/null || printf '⚠️ **No check summary was packaged with this release.**\n'
} > "$notes"
# The target SHA fixes the tag to exactly the source that was built.
gh release create "$VERSION" dist/* \
  --target "$COMMIT_SHA" \
  --title "$VERSION" \
  --notes-file "$notes"
echo "action=published" >> "$GITHUB_OUTPUT"
