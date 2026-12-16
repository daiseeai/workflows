#!/usr/bin/env python3
"""Emit FFmpeg pin env assignments for CI (lockfile or break-glass override).

Prints KEY=value lines for $GITHUB_ENV (value is everything after the first =).
Do not `source` this output in bash — values may contain spaces; the composite
action loads them with a line parser instead.

Shared by daiseeai/workflows fetch-ffmpeg-pin composite action.
Canonical lockfile lives in daiseeai/deploy.devops (ffmpeg.lock.json).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Bucket name, build id, version segment — keep S3 keys and shell usage boring.
SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _require_sha256(name: str, value: str) -> str:
    if not SHA256_RE.fullmatch(value):
        raise SystemExit(f"{name} must be 64 lowercase hex chars, got: {value!r}")
    return value


def _require_safe_token(name: str, value: str) -> str:
    if not SAFE_TOKEN_RE.fullmatch(value):
        raise SystemExit(
            f"{name} must match {SAFE_TOKEN_RE.pattern}, got: {value!r}"
        )
    return value


def from_lockfile(path: Path) -> dict[str, str]:
    pin = json.loads(path.read_text())
    for key in ("s3_bucket", "build", "version", "sha256"):
        if key not in pin:
            raise SystemExit(f"{path} missing key: {key}")
    sha = pin["sha256"]
    for arch in ("amd64", "arm64"):
        if arch not in sha:
            raise SystemExit(f"{path} missing sha256.{arch}")
    return {
        "FFMPEG_S3_BUCKET": _require_safe_token("s3_bucket", str(pin["s3_bucket"])),
        "FFMPEG_BUILD": _require_safe_token("build", str(pin["build"])),
        "FFMPEG_VERSION": _require_safe_token("version", str(pin["version"])),
        "FFMPEG_SHA256_AMD64": _require_sha256(
            "sha256.amd64", str(sha["amd64"]).lower()
        ),
        "FFMPEG_SHA256_ARM64": _require_sha256(
            "sha256.arm64", str(sha["arm64"]).lower()
        ),
        "FFMPEG_PIN_SOURCE": "lockfile",
    }


def from_override_env() -> dict[str, str]:
    reason = os.environ.get("FFMPEG_PIN_OVERRIDE_REASON", "").strip()
    if not reason:
        raise SystemExit(
            "ffmpeg_pin_override requires ffmpeg_pin_override_reason "
            "(incident URL or short why)"
        )
    if "\n" in reason or "\r" in reason:
        raise SystemExit(
            "ffmpeg_pin_override_reason must be a single line (no newlines)"
        )

    mapping = {
        "FFMPEG_S3_BUCKET": ("FFMPEG_OVERRIDE_S3_BUCKET", "FFMPEG_S3_BUCKET"),
        "FFMPEG_BUILD": ("FFMPEG_OVERRIDE_BUILD", "FFMPEG_BUILD"),
        "FFMPEG_VERSION": ("FFMPEG_OVERRIDE_VERSION", "FFMPEG_VERSION"),
        "FFMPEG_SHA256_AMD64": (
            "FFMPEG_OVERRIDE_SHA256_AMD64",
            "FFMPEG_SHA256_AMD64",
        ),
        "FFMPEG_SHA256_ARM64": (
            "FFMPEG_OVERRIDE_SHA256_ARM64",
            "FFMPEG_SHA256_ARM64",
        ),
    }
    out: dict[str, str] = {}
    for dest, (src, org_var) in mapping.items():
        value = os.environ.get(src, "").strip()
        if not value:
            raise SystemExit(
                f"set org Actions variable {org_var} for override (missing env {src})"
            )
        out[dest] = value
    out["FFMPEG_S3_BUCKET"] = _require_safe_token(
        "FFMPEG_S3_BUCKET", out["FFMPEG_S3_BUCKET"]
    )
    out["FFMPEG_BUILD"] = _require_safe_token("FFMPEG_BUILD", out["FFMPEG_BUILD"])
    out["FFMPEG_VERSION"] = _require_safe_token(
        "FFMPEG_VERSION", out["FFMPEG_VERSION"]
    )
    out["FFMPEG_SHA256_AMD64"] = _require_sha256(
        "FFMPEG_SHA256_AMD64", out["FFMPEG_SHA256_AMD64"].lower()
    )
    out["FFMPEG_SHA256_ARM64"] = _require_sha256(
        "FFMPEG_SHA256_ARM64", out["FFMPEG_SHA256_ARM64"].lower()
    )
    out["FFMPEG_PIN_SOURCE"] = "override"
    # Reason stays in the step env for the Actions warning; do not emit it here
    # (avoids GITHUB_ENV noise and shell-load footguns with spaces).
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lockfile",
        type=Path,
        default=Path("ffmpeg.lock.json"),
        help="Path to ffmpeg.lock.json (ignored with --override)",
    )
    parser.add_argument(
        "--override",
        action="store_true",
        help="Break-glass: read pin from FFMPEG_OVERRIDE_* env (org Actions vars)",
    )
    args = parser.parse_args()

    pin = from_override_env() if args.override else from_lockfile(args.lockfile)
    for key, value in pin.items():
        if "\n" in value or "\r" in value:
            raise SystemExit(f"{key} must be a single line, got: {value!r}")
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
