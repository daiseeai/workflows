#!/usr/bin/env bash
set -euo pipefail

resolve=(python3 "$GITHUB_ACTION_PATH/resolve_ffmpeg_pin.py" --platform "${DOCKER_PLATFORM_INPUT:-}")
if [[ "${VALIDATE_ONLY:-false}" == true ]]; then
  [[ "$FFMPEG_PIN_OVERRIDE" == false ]] || { echo "Validation requires a local lock" >&2; exit 1; }
  "${resolve[@]}" --lockfile "${LOCAL_LOCKFILE:?Set local-lockfile for validation}" >/dev/null
  exit 0
fi
if [[ "$FFMPEG_PIN_OVERRIDE" == true ]]; then
  resolve+=(--override)
else
  resolve+=(--lockfile "${LOCAL_LOCKFILE:-${GITHUB_WORKSPACE:?}/${LOCKDIR:?}/${LOCKFILE_PATH:?}}")
fi
if [[ -n "${METADATA_FILE:-}" ]]; then
  resolve+=(--metadata-file "$METADATA_FILE")
fi

# Read the resolver's validated fields without evaluating shell expressions.
pin=$("${resolve[@]}")
while IFS='=' read -r key value; do
  case "$key" in
    FFMPEG_S3_BUCKET|FFMPEG_BUILD|FFMPEG_VERSION|FFMPEG_SHA256_*|FFMPEG_PIN_SOURCE|DOCKER_PLATFORM|FFMPEG_SHA256|FFMPEG_S3_URI)
      export "$key=$value"
      ;;
    *) echo "unexpected pin key: $key" >&2; exit 1 ;;
  esac
done <<< "$pin"

if [[ "$FFMPEG_PIN_SOURCE" == override ]]; then
  echo "::warning::BREAK-GLASS FFmpeg pin override from org variables. Reason: $FFMPEG_PIN_OVERRIDE_REASON. Land a deploy.devops lockfile PR before the next normal build."
fi

mkdir -p "$(dirname -- "$ARCHIVE_NAME")"
aws s3 cp "$FFMPEG_S3_URI" "$ARCHIVE_NAME"
printf '%s  %s\n' "$FFMPEG_SHA256" "$ARCHIVE_NAME" | sha256sum -c -

printf '%s\n' "$pin" >> "$GITHUB_ENV"
{
  echo "docker-platform=$DOCKER_PLATFORM"
  echo "ffmpeg-build=$FFMPEG_BUILD"
  echo "ffmpeg-version=$FFMPEG_VERSION"
  echo "ffmpeg-sha256=$FFMPEG_SHA256"
  echo "ffmpeg-pin-source=$FFMPEG_PIN_SOURCE"
  echo "archive-path=$ARCHIVE_NAME"
} >> "$GITHUB_OUTPUT"

echo "FFmpeg pin source=$FFMPEG_PIN_SOURCE build=$FFMPEG_BUILD version=$FFMPEG_VERSION platform=$DOCKER_PLATFORM"
