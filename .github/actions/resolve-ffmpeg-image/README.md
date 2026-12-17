# Resolve the approved FFmpeg image

Pass a read-only `ssh-key` to check out the approved image lock from
`deploy.devops` main. Use the `image` output as the Docker build argument
for a binary stage. The caller needs GHCR read access. Missing locks,
tags, other registries and invalid digests fail before the Docker build.

The action also outputs `build`, `version`, `pin-source` and two full Git SHAs.

- `source-commit` comes from the lockfile and identifies the publisher build.
- `lock-commit` identifies the exact `deploy.devops` checkout used for this
  resolution. A rollback can restore an earlier digest and publisher SHA
  while giving the application a new lock commit. Unrelated commits on
  `main` can also advance the checkout SHA.

Local validation accepts `local-lockfile: ffmpeg-image.lock.json` at the
checkout root. Both checkout modes compare the file with the committed bytes.

For promotions use `promotion: true` with a read-only `GH_TOKEN` on
`pull_request_target` against `deploy.devops` main. The action compares
the event SHAs and reads only a single regular lock blob via the API.
It never checks out the candidate. In this mode `lock-commit` is the
candidate SHA. Applications still resolve the approved checkout after merge.
