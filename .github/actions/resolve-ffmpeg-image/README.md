# Resolve the approved FFmpeg image

Pass a read-only `ssh-key` to check out the approved image lock from
`deploy.devops` main. Use the `image` output as the Docker build argument
for a binary stage. The caller needs GHCR read access. Missing locks,
tags, other registries and invalid digests fail before the Docker build.

The additional outputs are `build`, `version` and `source-commit`.
