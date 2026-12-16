"""Validate the promoted FFmpeg image before emitting GitHub Actions outputs."""
import json
import re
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


if __name__ == "__main__":
    for key, value in resolve(json.loads(Path(sys.argv[1]).read_text())).items():
        print(f"{key}={value}")
