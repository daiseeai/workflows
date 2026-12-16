# fetch-ffmpeg-pin

Composite action: resolve the **canonical** `ffmpeg.lock.json` from
[`daiseeai/deploy.devops`](https://github.com/daiseeai/deploy.devops) (or
break-glass org Actions variables), download the matching archive from the
devops FFmpeg S3 bucket, verify SHA-256, and export pin fields to
`$GITHUB_ENV` for `docker build --build-arg`.

## Prerequisites

1. AWS credentials with `s3:GetObject` / `s3:ListBucket` on the archives bucket
   (typically `aws-actions/configure-aws-credentials` assuming the devops
   GitHub deploy role) **before** this action.
2. `ssh-key: ${{ secrets.BUILD_SSH_KEY }}` so the action can checkout private
   `daiseeai/deploy.devops` (skipped when using override). The lockfile is
   checked out to `.ffmpeg-pin/` under `GITHUB_WORKSPACE` (`actions/checkout`
   rejects paths outside the workspace such as `runner.temp`).
3. For override: job env must set `FFMPEG_OVERRIDE_S3_BUCKET`,
   `FFMPEG_OVERRIDE_BUILD`, `FFMPEG_OVERRIDE_VERSION`,
   `FFMPEG_OVERRIDE_SHA256_AMD64`, `FFMPEG_OVERRIDE_SHA256_ARM64` (usually from
   org Actions variables).

## Example

```yaml
- uses: aws-actions/configure-aws-credentials@v4
  with:
    role-to-assume: ${{ vars.DEVOPS_AWS_ROLE_TO_ASSUME }}
    aws-region: ${{ vars.DEVOPS_AWS_REGION }}

- uses: daiseeai/workflows/.github/actions/fetch-ffmpeg-pin@<pin-sha>
  with:
    working-directory: call-upload
    ssh-key: ${{ secrets.BUILD_SSH_KEY }}
    override: ${{ inputs.ffmpeg_pin_override == true }}
    override-reason: ${{ inputs.ffmpeg_pin_override_reason }}
```

Pin the action to a commit SHA (same practice as other workflows in this repo).

Image repos do **not** own a day-to-day lockfile. Bump the pin in
`deploy.devops` (`ffmpeg.lock.json`); see that repo’s `FFMPEG_PIN.md`.

## Lockfile schema

Owned by `daiseeai/deploy.devops` at repo-root `ffmpeg.lock.json`:

```json
{
  "s3_bucket": "devops-ffmpeg-archives-…",
  "build": "n9.1-…",
  "version": "9.1",
  "sha256": {
    "amd64": "64 hex chars",
    "arm64": "64 hex chars"
  }
}
```
