# Fetch a verified FFmpeg source archive

The publisher configures AWS read access to the archive bucket and calls
this action once per platform. Give the two calls different output paths.
Use the outputs from each step for its checksum. The second invocation
replaces the platform-specific environment values.

```yaml
- uses: daiseeai/workflows/.github/actions/fetch-ffmpeg-pin@<commit>
  with:
    local-lockfile: ffmpeg.lock.json
    docker-platform: linux/arm64
    archive-name: docker/ffmpeg/archives/arm64/ffmpeg.tar.xz
```

Without a local lockfile the action checks out the canonical pin using
`ssh-key`. A publisher can set `override: true` with a single-line
`override-reason` and environment variables `FFMPEG_OVERRIDE_S3_BUCKET`,
`FFMPEG_OVERRIDE_BUILD`, `FFMPEG_OVERRIDE_VERSION`, `FFMPEG_OVERRIDE_SHA256_AMD64`
and `FFMPEG_OVERRIDE_SHA256_ARM64`. Both paths verify the downloaded bytes.

Application builds should use [resolve-ffmpeg-image](../resolve-ffmpeg-image).
