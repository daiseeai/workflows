# Fetch a verified FFmpeg source archive

The publisher configures AWS read access to the archive bucket and calls
this action once per platform. Give the two calls different output paths.
Use the outputs from each step for its checksum. The second invocation
replaces the platform-specific environment values.

For PR checks, set `validate-only: true`, `local-lockfile` and the target
platform. This runs the same resolver without AWS, remote checkout, metadata
files or exported outputs. Archive verification still runs during publication.

```yaml
- uses: daiseeai/workflows/.github/actions/fetch-ffmpeg-pin@<commit>
  with:
    local-lockfile: ffmpeg.lock.json
    docker-platform: linux/arm64
    archive-name: docker/ffmpeg/archives/arm64/ffmpeg.tar.xz
    metadata-file: docker/ffmpeg/archives/arm64/artifact.json
```

The Python resolver selects the Docker platform, upstream archive name,
S3 URI and expected checksum. An empty `docker-platform` uses the runner's
native architecture. An explicit target takes precedence, including during
cross-platform builds. The optional `metadata-file` holds the resolved
`platform`, archive directory `root` and `sha256` for Docker to check again.
The fetch step exposes `FFMPEG_S3_URI` alongside the existing environment
values after verification succeeds.

Source locks and emergency overrides require both `release` (a dated
`autobuild-YYYY-MM-DD-HH-MM` tag) and `s3_prefix` in the form
`<build>/<release>/<upload ID>` without a trailing slash.
The resolver checks the build and release against the lock and requires a
32-character lowercase hexadecimal upload ID. Only the S3 directory changes.
The archive filename and unpacked directory still use the upstream build
name. Missing or inconsistent fields fail before any S3 download.
Retries of the same release use distinct IDs. Copy both values from the
same verified upload as the archive hashes.

To inspect a pin offline, run the resolver from this directory.

```bash
python3 resolve_ffmpeg_pin.py --lockfile /path/to/ffmpeg.lock.json --platform linux/arm64
```

Without a local lockfile the action checks out the canonical pin using
`ssh-key`. A publisher can set `override: true` with a single-line
`override-reason` and environment variables `FFMPEG_OVERRIDE_S3_BUCKET`,
`FFMPEG_OVERRIDE_BUILD`, `FFMPEG_OVERRIDE_VERSION`, `FFMPEG_OVERRIDE_RELEASE`,
`FFMPEG_OVERRIDE_S3_PREFIX`, `FFMPEG_OVERRIDE_SHA256_AMD64`
and `FFMPEG_OVERRIDE_SHA256_ARM64`. Both paths verify the downloaded bytes.

Application builds should use [resolve-ffmpeg-image](../resolve-ffmpeg-image).
