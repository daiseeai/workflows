# THIS REPO IS PUBLIC AND SHOULD NOT CONTAIN ANY SENSITIVE INFORMATION
This is a public repo, please do not add any sensitive information to this repo.
Only generic worflows and scripts should be added to this repo.

See link below why this is the case:

https://docs.github.com/en/actions/using-workflows/reusing-workflows#limitations

## Workflows

Reusable workflows under `.github/workflows/`.

## Composite actions

| Action | Purpose |
| --- | --- |
| [`fetch-ffmpeg-pin`](.github/actions/fetch-ffmpeg-pin) | Resolve canonical `ffmpeg.lock.json` from `deploy.devops` (or break-glass override), download from devops S3, verify SHA-256 |

Pin action refs to a commit SHA from consuming repos (same as reusable workflows).

[resolve-ffmpeg-image](.github/actions/resolve-ffmpeg-image) supplies the approved multi-platform digest to application builds. Run `python3 -m unittest discover -s tests` to test both actions offline.
