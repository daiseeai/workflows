"""Resolve a validated FFmpeg pin and one platform's download without AWS access."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
from pathlib import Path

# Docker architecture -> upstream filename component.
ARCHIVES = {"amd64": "linux64", "arm64": "linuxarm64"}
NATIVE_ARCH = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
SHA256_RE = re.compile(r"[0-9a-f]{64}")
SAFE_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]+")


def resolve_arch(docker_platform: str) -> str:
    if not docker_platform:
        machine = platform.machine().lower()
        if machine not in NATIVE_ARCH:
            raise SystemExit(f"unsupported arch: {machine}")
        return NATIVE_ARCH[machine]

    os_name, _, arch = docker_platform.partition("/")
    if os_name != "linux" or arch not in ARCHIVES:
        choices = ", ".join(f"linux/{name}" for name in ARCHIVES)
        raise SystemExit(f"unsupported docker-platform: {docker_platform} (use {choices})")
    return arch


def from_override_env() -> dict:
    reason = os.environ.get("FFMPEG_PIN_OVERRIDE_REASON", "")
    if not reason.strip():
        raise SystemExit(
            "ffmpeg_pin_override requires ffmpeg_pin_override_reason (incident URL or short why)"
        )
    if "\n" in reason or "\r" in reason:
        raise SystemExit("ffmpeg_pin_override_reason must be a single line (no newlines)")

    def required(field: str) -> str:
        key = f"FFMPEG_OVERRIDE_{field}"
        value = os.environ.get(key, "")
        if not value.strip():
            raise SystemExit(
                f"set org Actions variable FFMPEG_{field} for override (missing env {key})"
            )
        return value

    return {
        "s3_bucket": required("S3_BUCKET"),
        "build": required("BUILD"),
        "release": required("RELEASE"),
        "s3_prefix": required("S3_PREFIX"),
        "version": required("VERSION"),
        "sha256": {arch: required(f"SHA256_{arch.upper()}") for arch in ARCHIVES},
    }


def validate_pin(pin: dict) -> None:
    if not isinstance(pin, dict):
        raise SystemExit("FFmpeg pin must be a JSON object")
    for key in ("s3_bucket", "build", "version", "release", "s3_prefix", "sha256"):
        if key not in pin:
            raise SystemExit(f"missing key: {key}")
    for key in ("s3_bucket", "build", "version"):
        value = pin[key]
        if not isinstance(value, str) or not SAFE_TOKEN_RE.fullmatch(value):
            raise SystemExit(f"{key} must match {SAFE_TOKEN_RE.pattern}, got: {value!r}")

    release = pin["release"]
    if not isinstance(release, str) or not re.fullmatch(
        r"autobuild-[0-9]{4}(?:-[0-9]{2}){4}", release
    ):
        raise SystemExit("release must be a dated autobuild-YYYY-MM-DD-HH-MM tag")
    prefix = pin["s3_prefix"]
    directory = f"{pin['build']}/{release}/"
    if (
        pin["build"] in (".", "..")
        or not isinstance(prefix, str)
        or not re.fullmatch(re.escape(directory) + r"[0-9a-f]{32}", prefix)
    ):
        raise SystemExit("s3_prefix must match the pinned build, dated release and upload ID")

    # Check every digest, even when fetching only one architecture.
    hashes = pin["sha256"]
    for arch in ARCHIVES:
        if not isinstance(hashes, dict) or arch not in hashes:
            raise SystemExit(f"missing sha256.{arch}")
        value = hashes[arch]
        if not isinstance(value, str) or not SHA256_RE.fullmatch(value.lower()):
            raise SystemExit(f"sha256.{arch} must be 64 hex chars, got: {value!r}")


def resolve_artifact(pin: dict, docker_platform: str) -> dict[str, str]:
    validate_pin(pin)
    arch = resolve_arch(docker_platform)
    build = pin["build"]
    prefix = pin["s3_prefix"]
    root = f"ffmpeg-{build}-{ARCHIVES[arch]}-gpl-{pin['version']}"
    return {
        "platform": f"linux/{arch}",
        "root": root,
        "sha256": pin["sha256"][arch].lower(),
        "uri": f"s3://{pin['s3_bucket']}/{prefix}/{root}.tar.xz",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lockfile", type=Path, default=Path("ffmpeg.lock.json"))
    parser.add_argument("--override", action="store_true", help="Use FFMPEG_OVERRIDE_* variables")
    parser.add_argument(
        "--platform", default="", help="Docker target (defaults to native architecture)"
    )
    parser.add_argument(
        "--metadata-file", type=Path, help="Write target, archive root and SHA-256 for Docker"
    )
    args = parser.parse_args()

    pin = from_override_env() if args.override else json.loads(args.lockfile.read_text())
    artifact = resolve_artifact(pin, args.platform)
    if args.metadata_file:
        metadata = {key: artifact[key] for key in ("platform", "root", "sha256")}
        args.metadata_file.parent.mkdir(parents=True, exist_ok=True)
        args.metadata_file.write_text(json.dumps(metadata) + "\n")

    # Only validated tokens and derived values enter the action's line protocol.
    print(f"FFMPEG_S3_BUCKET={pin['s3_bucket']}")
    print(f"FFMPEG_BUILD={pin['build']}")
    print(f"FFMPEG_VERSION={pin['version']}")
    for arch in ARCHIVES:
        print(f"FFMPEG_SHA256_{arch.upper()}={pin['sha256'][arch].lower()}")
    print(f"FFMPEG_PIN_SOURCE={'override' if args.override else 'lockfile'}")
    print(f"DOCKER_PLATFORM={artifact['platform']}")
    print(f"FFMPEG_SHA256={artifact['sha256']}")
    print(f"FFMPEG_S3_URI={artifact['uri']}")


if __name__ == "__main__":
    main()
