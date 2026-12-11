#!/usr/bin/env bash
# Write the release job summary from the download/publish step outcomes.
set -euo pipefail
{
  printf '## Master release\n\n| Stage | Result |\n| --- | --- |\n'
  printf '| Download validated assets | %s |\n' "$DOWNLOAD_RESULT"
  printf '| Publish release | %s |\n\n' "$PUBLISH_RESULT"
  if [ "$PUBLISH_RESULT" = success ]; then
    printf '✅ [%s](%s/%s/releases/tag/%s) — %s.\n' \
      "$VERSION" "$GITHUB_SERVER_URL" "$GITHUB_REPOSITORY" "$VERSION" "$RELEASE_ACTION"
  else
    printf '❌ Release was not published. See this job’s logs.\n'
  fi
} >> "$GITHUB_STEP_SUMMARY"
