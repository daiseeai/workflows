import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ACTIONS = Path(__file__).resolve().parents[1] / ".github/actions"
FETCH = ACTIONS / "fetch-ffmpeg-pin"
resolve_artifact = runpy.run_path(str(FETCH / "resolve_ffmpeg_pin.py"))["resolve_artifact"]
RESOLVE = ACTIONS / "resolve-ffmpeg-image/resolve.py"


class FFmpegTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = {a: hashlib.sha256(a.encode()).hexdigest() for a in ("amd64", "arm64")}
        self.pin = {
            "s3_bucket": "archives",
            "build": "n10.1-example",
            "version": "10.1",
            "sha256": self.sha,
        }
        aws = self.root / "aws"
        aws.write_text("""#!/bin/bash
set -eu
[[ "$1 $2" == 's3 cp' && "$3" == "$EXPECTED_URI" ]] || exit 42
printf %s "$PAYLOAD" > "$4"
""")
        aws.chmod(0o755)

    def test_explicit_platform_resolves_archive_and_checksum(self):
        for arch, upstream in (("amd64", "linux64"), ("arm64", "linuxarm64")):
            with self.subTest(arch=arch), patch("platform.machine", side_effect=AssertionError):
                target = f"linux/{arch}"
                root = f"ffmpeg-n10.1-example-{upstream}-gpl-10.1"
                self.assertEqual(
                    resolve_artifact(self.pin, target),
                    {
                        "platform": target,
                        "root": root,
                        "uri": f"s3://archives/n10.1-example/{root}.tar.xz",
                        "sha256": self.sha[arch],
                    },
                )

    def test_native_architecture_aliases(self):
        for machine, arch in (
            ("x86_64", "amd64"),
            ("AMD64", "amd64"),
            ("aarch64", "arm64"),
            ("arm64", "arm64"),
        ):
            with self.subTest(machine=machine), patch("platform.machine", return_value=machine):
                self.assertEqual(
                    resolve_artifact(self.pin, ""), resolve_artifact(self.pin, f"linux/{arch}")
                )
        with (
            patch("platform.machine", return_value="s390x"),
            self.assertRaisesRegex(SystemExit, "unsupported arch"),
        ):
            resolve_artifact(self.pin, "")

    def test_invalid_target_and_unselected_digest(self):
        for target in ("amd64", "darwin/arm64", "linux/arm64/v8", "linux/386"):
            with (
                self.subTest(target=target),
                self.assertRaisesRegex(SystemExit, "unsupported docker-platform"),
            ):
                resolve_artifact(self.pin, target)
        self.pin["sha256"]["arm64"] = "bad"
        with self.assertRaisesRegex(SystemExit, "sha256.arm64"):
            resolve_artifact(self.pin, "linux/amd64")

    def fetch(self, arch="amd64", **extra):
        self.root.joinpath("pin.json").write_text(json.dumps(self.pin))
        key_arch = "linux64" if arch == "amd64" else "linuxarm64"
        env = {
            "PATH": f"{self.root}:{os.environ['PATH']}",
            "GITHUB_ACTION_PATH": str(FETCH),
            "LOCAL_LOCKFILE": "pin.json",
            "GITHUB_ENV": "env",
            "GITHUB_OUTPUT": "outputs",
            "ARCHIVE_NAME": f"archives/{arch}/ffmpeg.tar.xz",
            "DOCKER_PLATFORM_INPUT": f"linux/{arch}",
            "FFMPEG_PIN_OVERRIDE": "false",
            "PAYLOAD": arch,
            "EXPECTED_URI": f"s3://archives/n10.1-example/ffmpeg-n10.1-example-{key_arch}-gpl-10.1.tar.xz",
        }
        return subprocess.run(
            ["bash", str(FETCH / "fetch.sh")],
            cwd=self.root,
            env={**env, **extra},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_local_lock(self):
        for arch in self.sha:
            metadata = self.root / "archives" / arch / "artifact.json"
            result = self.fetch(arch, METADATA_FILE=str(metadata))
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = resolve_artifact(self.pin, f"linux/{arch}")
            uri = expected.pop("uri")
            self.assertEqual(json.loads(metadata.read_text()), expected)
            outputs = dict(
                line.split("=", 1) for line in (self.root / "outputs").read_text().splitlines()
            )
            env = dict(line.split("=", 1) for line in (self.root / "env").read_text().splitlines())
            self.assertEqual(outputs["docker-platform"], f"linux/{arch}")
            self.assertEqual(outputs["ffmpeg-sha256"], self.sha[arch])
            self.assertEqual(env["DOCKER_PLATFORM"], outputs["docker-platform"])
            self.assertEqual(env["FFMPEG_SHA256"], outputs["ffmpeg-sha256"])
            self.assertEqual(env["FFMPEG_S3_URI"], uri)

    def test_fail_closed(self):
        self.assertIn("unsupported docker-platform", self.fetch("386").stderr)
        self.assertNotEqual(self.fetch(PAYLOAD="broken").returncode, 0)
        with patch.dict(self.pin, build="bad\nvalue"):
            self.assertIn("must match", self.fetch().stderr)
        del self.pin["sha256"]["arm64"]
        self.assertIn("missing sha256.arm64", self.fetch().stderr)
        self.assertFalse((self.root / "env").exists())
        self.assertFalse((self.root / "outputs").exists())

    def test_override(self):
        self.pin = {}
        override = {
            "FFMPEG_PIN_OVERRIDE": "true",
            "FFMPEG_OVERRIDE_BUILD": "n10.1-example",
            "FFMPEG_OVERRIDE_S3_BUCKET": "archives",
            "FFMPEG_OVERRIDE_VERSION": "10.1",
            "FFMPEG_OVERRIDE_SHA256_AMD64": self.sha["amd64"],
            "FFMPEG_OVERRIDE_SHA256_ARM64": self.sha["arm64"],
        }
        self.assertIn("requires", self.fetch(**override).stderr)
        result = self.fetch("arm64", **override, FFMPEG_PIN_OVERRIDE_REASON="urgent maintenance")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ffmpeg-pin-source=override", (self.root / "outputs").read_text())
        self.assertIn(f"ffmpeg-sha256={self.sha['arm64']}", (self.root / "outputs").read_text())

    def test_image_pin(self):
        path = self.root / "image.json"
        pin = {
            "pin_source": "lockfile",
            "image": "ghcr.io/daiseeai/ffmpeg",
            "version": "10.1",
            "build": "n10.1-example",
            "digest": "sha256:" + "a" * 64,
            "source_commit": "b" * 40,
        }

        def resolve(**changes):
            path.write_text(json.dumps({**pin, **changes}))
            return subprocess.run(
                [sys.executable, str(RESOLVE), str(path)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertIn(f"image={pin['image']}@{pin['digest']}", resolve().stdout)
        for invalid in (
            {"image": "other"},
            {"digest": "latest"},
            {"build": "a\nb"},
            {"source_commit": "main"},
            {"pin_source": "bad"},
            {"version": None},
        ):
            result = resolve(**invalid)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
