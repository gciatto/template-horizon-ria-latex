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
# The target SHA fixes the tag to exactly the source that was built.
gh release create "$VERSION" dist/* \
  --target "$COMMIT_SHA" \
  --title "$VERSION" \
  --notes "Horizon Europe RIA template built at UTC version $VERSION from commit $COMMIT_SHA. Includes source, Part A and B PDFs with and without guidance, validation reports and SHA-256 hashes."
echo "action=published" >> "$GITHUB_OUTPUT"
