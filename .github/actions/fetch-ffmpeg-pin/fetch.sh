#!/usr/bin/env bash
set -euo pipefail

resolve=(python3 "${GITHUB_ACTION_PATH}/resolve_ffmpeg_pin.py")
if [ "${FFMPEG_PIN_OVERRIDE}" = "true" ]; then
  resolve+=(--override)
else
  resolve+=(--lockfile "${LOCAL_LOCKFILE:-$LOCKFILE_PATH}")
fi

# Parse the validated output once, without shared files or shell evaluation.
pin=$("${resolve[@]}")
while IFS='=' read -r key value; do
  case "$key" in
    FFMPEG_S3_BUCKET|FFMPEG_BUILD|FFMPEG_VERSION|FFMPEG_SHA256_AMD64|FFMPEG_SHA256_ARM64|FFMPEG_PIN_SOURCE)
      export "$key=$value"
      ;;
    *) echo "unexpected pin key: $key"; exit 1 ;;
  esac
done <<< "$pin"

if [ "${FFMPEG_PIN_SOURCE}" = "override" ]; then
  echo "::warning::BREAK-GLASS FFmpeg pin override — using org Actions variables, instead of the source lockfile. Reason: ${FFMPEG_PIN_OVERRIDE_REASON}. Land a deploy.devops lockfile PR before the next normal build."
fi

platform="${DOCKER_PLATFORM_INPUT:-}"
if [ -z "$platform" ]; then
  case "$(uname -m)" in
    x86_64) platform=linux/amd64 ;;
    aarch64|arm64) platform=linux/arm64 ;;
    *)
      echo "unsupported arch: $(uname -m)"
      exit 1
      ;;
  esac
fi
case "$platform" in
  linux/amd64)
    arch=linux64
    sha256="$FFMPEG_SHA256_AMD64"
    ;;
  linux/arm64)
    arch=linuxarm64
    sha256="$FFMPEG_SHA256_ARM64"
    ;;
  *)
    echo "unsupported docker-platform: $platform (use linux/amd64 or linux/arm64)"
    exit 1
    ;;
esac

if ! echo "$sha256" | grep -Eq '^[0-9a-f]{64}$'; then
  echo "FFMPEG_SHA256 must be 64 lowercase hex chars, got: ${sha256}"
  exit 1
fi

key="${FFMPEG_BUILD}/ffmpeg-${FFMPEG_BUILD}-${arch}-gpl-${FFMPEG_VERSION}.tar.xz"
mkdir -p "$(dirname -- "$ARCHIVE_NAME")"
aws s3 cp "s3://${FFMPEG_S3_BUCKET}/${key}" "${ARCHIVE_NAME}"
echo "${sha256}  ${ARCHIVE_NAME}" | sha256sum -c -

{
  printf '%s\n' "$pin"
  echo "DOCKER_PLATFORM=${platform}"
  echo "FFMPEG_SHA256=${sha256}"
} >> "${GITHUB_ENV}"

{
  echo "docker-platform=${platform}"
  echo "ffmpeg-build=${FFMPEG_BUILD}"
  echo "ffmpeg-version=${FFMPEG_VERSION}"
  echo "ffmpeg-sha256=${sha256}"
  echo "ffmpeg-pin-source=${FFMPEG_PIN_SOURCE}"
  echo "archive-path=${ARCHIVE_NAME}"
} >> "${GITHUB_OUTPUT}"

echo "FFmpeg pin source=${FFMPEG_PIN_SOURCE} build=${FFMPEG_BUILD} version=${FFMPEG_VERSION} platform=${platform}"
