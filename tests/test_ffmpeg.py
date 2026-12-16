import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ACTIONS = Path(__file__).resolve().parents[1] / ".github/actions"
FETCH = ACTIONS / "fetch-ffmpeg-pin"
RESOLVE = ACTIONS / "resolve-ffmpeg-image/resolve.py"


class FFmpegTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = {a: hashlib.sha256(a.encode()).hexdigest() for a in ("amd64", "arm64")}
        self.pin = dict(s3_bucket="archives", build="n10.1-example", version="10.1", sha256=self.sha)
        aws = self.root / "aws"
        aws.write_text("""#!/bin/bash
set -eu
[[ "$1 $2" == 's3 cp' && "$3" == "$EXPECTED_URI" ]] || exit 42
printf %s "$PAYLOAD" > "$4"
""")
        aws.chmod(0o755)

    def fetch(self, arch="amd64", **extra):
        self.root.joinpath("pin.json").write_text(json.dumps(self.pin))
        key_arch = "linux64" if arch == "amd64" else "linuxarm64"
        env = dict(
            PATH=f"{self.root}:{os.environ['PATH']}", GITHUB_ACTION_PATH=str(FETCH),
            LOCAL_LOCKFILE="pin.json", GITHUB_ENV="env", GITHUB_OUTPUT="outputs",
            ARCHIVE_NAME=f"archives/{arch}/ffmpeg.tar.xz", DOCKER_PLATFORM_INPUT=f"linux/{arch}",
            FFMPEG_PIN_OVERRIDE="false", PAYLOAD=arch,
            EXPECTED_URI=f"s3://archives/n10.1-example/ffmpeg-n10.1-example-{key_arch}-gpl-10.1.tar.xz",
        )
        return subprocess.run(["bash", str(FETCH / "fetch.sh")], cwd=self.root,
                              env={**env, **extra}, capture_output=True, text=True)

    def test_local_lock(self):
        for arch in self.sha:
            result = self.fetch(arch)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"ffmpeg-sha256={self.sha[arch]}", (self.root / "outputs").read_text())

    def test_fail_closed(self):
        self.assertIn("unsupported docker-platform", self.fetch("386").stdout)
        self.assertNotEqual(self.fetch(PAYLOAD="broken").returncode, 0)
        self.pin["build"] = "bad\nvalue"
        self.assertIn("must match", self.fetch().stderr)
        del self.pin["sha256"]["arm64"]
        self.assertIn("missing sha256.arm64", self.fetch().stderr)
        self.assertFalse((self.root / "env").exists())
        self.assertFalse((self.root / "outputs").exists())

    def test_override(self):
        self.pin = {}
        override = dict(FFMPEG_PIN_OVERRIDE="true", FFMPEG_OVERRIDE_BUILD="n10.1-example",
                        FFMPEG_OVERRIDE_S3_BUCKET="archives", FFMPEG_OVERRIDE_VERSION="10.1",
                        FFMPEG_OVERRIDE_SHA256_AMD64=self.sha["amd64"],
                        FFMPEG_OVERRIDE_SHA256_ARM64=self.sha["arm64"])
        self.assertIn("requires", self.fetch(**override).stderr)
        result = self.fetch(**override, FFMPEG_PIN_OVERRIDE_REASON="urgent maintenance")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ffmpeg-pin-source=override", (self.root / "outputs").read_text())

    def test_image_pin(self):
        path = self.root / "image.json"
        pin = dict(pin_source="lockfile", image="ghcr.io/daiseeai/ffmpeg", version="10.1", build="n10.1-example",
                   digest="sha256:" + "a" * 64, source_commit="b" * 40)

        def resolve(**changes):
            path.write_text(json.dumps({**pin, **changes}))
            return subprocess.run([sys.executable, str(RESOLVE), str(path)], capture_output=True, text=True)

        self.assertIn(f"image={pin['image']}@{pin['digest']}", resolve().stdout)
        for invalid in (dict(image="other"), dict(digest="latest"), dict(build="a\nb"),
                        dict(source_commit="main"), dict(pin_source="bad"), dict(version=None)):
            result = resolve(**invalid)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
