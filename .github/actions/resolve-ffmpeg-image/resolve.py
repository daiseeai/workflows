"""Validate the promoted FFmpeg image before emitting GitHub Actions outputs."""

import json
import re
import subprocess
import sys
from pathlib import Path

IMAGE = "ghcr.io/daiseeai/ffmpeg"


def resolve(pin):
    fields = {
        "image": re.escape(IMAGE),
        "digest": r"sha256:[a-f0-9]{64}",
        "version": r"[0-9]+(?:\.[0-9]+)*",
        "build": r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}",
        "pin_source": r"lockfile|override",
        "source_commit": r"[0-9a-f]{40}",
    }
    for name, pattern in fields.items():
        value = pin.get(name)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise ValueError(f"invalid FFmpeg image lock field: {name}")
    return {
        "image": f"{IMAGE}@{pin['digest']}",
        "version": pin["version"],
        "build": pin["build"],
        "pin-source": pin["pin_source"],
        "source-commit": pin["source_commit"],
    }


def resolve_checkout(path: Path):
    # A missing nested checkout must never fall back to the application's HEAD.
    if not (path.parent / ".git").exists() or path.is_symlink():
        raise ValueError("Expected a lockfile at the root of the deploy.devops checkout")
    git = ["git", "-C", str(path.parent)]
    commit = subprocess.check_output([*git, "rev-parse", "--verify", "HEAD"], text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Invalid deploy.devops checkout SHA")
    contents = subprocess.check_output([*git, "show", f"{commit}:{path.name}"])
    if path.read_bytes() != contents:
        raise ValueError("FFmpeg image lock differs from the checked-out commit")
    return {**resolve(json.loads(contents)), "lock-commit": commit}


if __name__ == "__main__":
    for key, value in resolve_checkout(Path(sys.argv[1])).items():
        print(f"{key}={value}")
