import base64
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
    release = "autobuild-2026-12-14-12-45"
    prefix = f"n10.1-example/{release}/" + "a" * 32

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sha = {a: hashlib.sha256(a.encode()).hexdigest() for a in ("amd64", "arm64")}
        self.pin = {
            "s3_bucket": "archives",
            "build": "n10.1-example",
            "version": "10.1",
            "release": self.release,
            "s3_prefix": self.prefix,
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
            with (
                self.subTest(arch=arch),
                patch("platform.machine", side_effect=AssertionError),
            ):
                target = f"linux/{arch}"
                root = f"ffmpeg-n10.1-example-{upstream}-gpl-10.1"
                self.assertEqual(
                    resolve_artifact(self.pin, target),
                    {
                        "platform": target,
                        "root": root,
                        "uri": f"s3://archives/{self.prefix}/{root}.tar.xz",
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
            "EXPECTED_URI": f"s3://archives/{self.prefix}/ffmpeg-n10.1-example-{key_arch}-gpl-10.1.tar.xz",
        }
        return subprocess.run(
            ["bash", str(FETCH / "fetch.sh")],
            cwd=self.root,
            env={**env, **extra},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_release_prefix_changes_only_the_storage_location(self):
        release = "autobuild-2025-08-31-13-00"
        prefix = f"n6.1.3/{release}/" + "a" * 32
        self.pin.update(build="n6.1.3", version="6.1", release=release, s3_prefix=prefix)
        for arch, platform in (("amd64", "linux64"), ("arm64", "linuxarm64")):
            root = f"ffmpeg-n6.1.3-{platform}-gpl-6.1"
            metadata = self.root / f"{arch}.json"
            result = self.fetch(
                arch,
                EXPECTED_URI=f"s3://archives/{prefix}/{root}.tar.xz",
                METADATA_FILE=str(metadata),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(metadata.read_text())["root"], root)
            self.assertIn("ffmpeg-build=n6.1.3\n", (self.root / "outputs").read_text())

    def test_reject_invalid_or_mismatched_prefix(self):
        prefix = self.prefix
        for invalid in (
            None,
            "",
            "../" + prefix,
            prefix + "\n",
            "n10.1-example",
            prefix + "/",
            prefix[:-1],
            prefix[:-1] + "F",
            prefix.replace("10.1", "10.2"),
            prefix.replace("12-14", "12-15"),
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaisesRegex(SystemExit, "s3_prefix"),
            ):
                resolve_artifact({**self.pin, "s3_prefix": invalid}, "linux/amd64")

    def test_offline_validation_does_not_download_or_export(self):
        for arch in self.sha:
            result = self.fetch(arch, VALIDATE_ONLY="true", METADATA_FILE="metadata")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.pin["sha256"]["arm64"] = "broken"
        self.assertNotEqual(self.fetch(VALIDATE_ONLY="true").returncode, 0)
        for path in ("archives", "metadata", "outputs", "env"):
            self.assertFalse((self.root / path).exists())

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

    def test_remote_lock_uses_runner_workspace(self):
        workspace = self.root / "mounted workspace"
        lock = workspace / ".ffmpeg-pin.test" / "pins" / "source.json"
        lock.parent.mkdir(parents=True)
        lock.write_text(json.dumps(self.pin))
        result = self.fetch(
            LOCAL_LOCKFILE="",
            GITHUB_WORKSPACE=str(workspace),
            LOCKDIR=".ffmpeg-pin.test",
            LOCKFILE_PATH="pins/source.json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fail_closed(self):
        self.assertIn("unsupported docker-platform", self.fetch("386").stderr)
        self.assertNotEqual(self.fetch(PAYLOAD="broken").returncode, 0)
        with patch.dict(self.pin, build="bad\nvalue"):
            self.assertIn("must match", self.fetch().stderr)
        del self.pin["sha256"]["arm64"]
        self.assertIn("missing sha256.arm64", self.fetch().stderr)
        self.assertFalse((self.root / "env").exists())
        self.assertFalse((self.root / "outputs").exists())

    def override(self):
        return {
            "FFMPEG_OVERRIDE_RELEASE": self.release,
            "FFMPEG_OVERRIDE_S3_PREFIX": self.prefix,
            "FFMPEG_PIN_OVERRIDE": "true",
            "FFMPEG_OVERRIDE_BUILD": "n10.1-example",
            "FFMPEG_OVERRIDE_S3_BUCKET": "archives",
            "FFMPEG_OVERRIDE_VERSION": "10.1",
            "FFMPEG_OVERRIDE_SHA256_AMD64": self.sha["amd64"],
            "FFMPEG_OVERRIDE_SHA256_ARM64": self.sha["arm64"],
        }

    def test_override(self):
        self.pin = {}  # An override must work without consulting the source lock.
        override = self.override()
        self.assertIn("requires", self.fetch(**override).stderr)
        for arch in self.sha:
            with self.subTest(arch=arch):
                result = self.fetch(
                    arch, **override, FFMPEG_PIN_OVERRIDE_REASON="urgent maintenance"
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                outputs = (self.root / "outputs").read_text()
                self.assertIn("ffmpeg-pin-source=override", outputs)
                self.assertIn(f"ffmpeg-sha256={self.sha[arch]}", outputs)

    def test_lock_and_override_require_the_same_staged_location(self):
        for field, value in (
            ("release", None),
            ("s3_prefix", None),
            ("release", ""),
            ("s3_prefix", ""),
            ("release", "latest"),
            ("release", "autobuild-2026-12-15-12-45"),
            ("s3_prefix", "n10.1-example"),
            ("s3_prefix", self.prefix.replace("example", "other")),
            ("s3_prefix", self.prefix + "/"),
            ("s3_prefix", self.prefix + "\n"),
            ("s3_prefix", self.prefix[:-1]),
        ):
            with self.subTest(field=field, value=value), patch.dict(self.pin):
                override = self.override()
                key = f"FFMPEG_OVERRIDE_{field.upper()}"
                if value is None:
                    del self.pin[field]
                    del override[key]
                else:
                    self.pin[field] = override[key] = value
                for result in (
                    self.fetch(),
                    self.fetch(**override, FFMPEG_PIN_OVERRIDE_REASON="incident"),
                ):
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(field, result.stderr.lower())
                for path in ("archives", "outputs", "env"):
                    self.assertFalse((self.root / path).exists())


class ImageLockTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pin = {
            "pin_source": "lockfile",
            "image": "ghcr.io/daiseeai/ffmpeg",
            "version": "10.1",
            "build": "n10.1-example",
            "digest": "sha256:" + "a" * 64,
            "source_commit": "b" * 40,
        }
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.email=test@example.org",
                "-c",
                "user.name=Test",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=self.root,
            text=True,
        ).strip()

    def commit(self, **changes):
        Path(self.root, "ffmpeg-image.lock.json").write_text(json.dumps({**self.pin, **changes}))
        self.git("add", "ffmpeg-image.lock.json")
        self.git("commit", "-qm", "Select image")
        return self.git("rev-parse", "HEAD")

    def resolve(self, cwd=None, path="ffmpeg-image.lock.json"):
        return subprocess.run(
            [sys.executable, str(RESOLVE), path],
            cwd=cwd or self.root,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_local_promotion_and_invalid_pins(self):
        sha = self.commit()
        result = self.resolve()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"lock-commit={sha}", result.stdout)
        for invalid in (
            {"image": "other"},
            {"digest": "latest"},
            {"build": "a\nb"},
            {"source_commit": "main"},
            {"pin_source": "bad"},
            {"version": None},
        ):
            self.commit(**invalid)
            result = self.resolve()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid FFmpeg image lock field", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_nested_checkout_promotion_and_rollback(self):
        app = self.root
        app_sha = self.commit()
        self.root = app / ".ffmpeg-image"
        self.root.mkdir()
        self.git("init", "-q")

        def select(**changes):
            sha = self.commit(**changes)
            result = self.resolve(app, ".ffmpeg-image/ffmpeg-image.lock.json")
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs = dict(line.split("=", 1) for line in result.stdout.splitlines())
            self.assertEqual(outputs.pop("lock-commit"), sha)
            self.assertNotEqual(sha, app_sha)
            lock = json.loads(self.git("show", f"{sha}:ffmpeg-image.lock.json"))
            self.assertEqual(outputs["image"], f"{lock['image']}@{lock['digest']}")
            self.assertEqual(outputs["source-commit"], lock["source_commit"])
            return sha, outputs

        original, first = select(lock_commit="f" * 40)
        _, second = select(digest="sha256:" + "c" * 64, source_commit="d" * 40)
        rollback, restored = select(lock_commit="f" * 40)
        self.assertNotEqual(original, rollback)
        self.assertNotEqual(first, second)
        self.assertEqual(first, restored)

    def test_modified_lock_and_missing_nested_checkout_fail_closed(self):
        self.commit()
        path = self.root / "ffmpeg-image.lock.json"
        path.write_text(json.dumps({**self.pin, "digest": "sha256:" + "c" * 64}))
        result = self.resolve()
        self.assertIn("differs from the checked-out commit", result.stderr)
        self.assertEqual(result.stdout, "")
        nested = self.root / ".ffmpeg-image"
        nested.mkdir()
        (nested / path.name).write_bytes(path.read_bytes())
        result = self.resolve(path=str(nested / path.name))
        self.assertIn("deploy.devops checkout", result.stderr)
        self.assertEqual(result.stdout, "")


class PromotionTest(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(RESOLVE.parent), *sys.path]):
            self.promote = runpy.run_path(str(RESOLVE.parent / "promotion.py"))["resolve_promotion"]
        repo = {"full_name": "daiseeai/deploy.devops"}
        self.pr = {
            "base": {"repo": repo, "ref": "main", "sha": "a" * 40},
            "head": {"repo": repo, "sha": "b" * 40},
        }
        self.pin = {
            "image": "ghcr.io/daiseeai/ffmpeg",
            "digest": "sha256:" + "d" * 64,
            "source_commit": "e" * 40,
            "build": "n9.1-example",
            "version": "9.1",
            "pin_source": "lockfile",
        }
        self.change = {"filename": "ffmpeg-image.lock.json", "status": "added", "sha": "c" * 40}
        self.entry = {
            "path": self.change["filename"],
            "sha": self.change["sha"],
            "type": "blob",
            "mode": "100644",
            "size": 300,
        }
        self.api = self.enterContext(patch("subprocess.check_output", side_effect=self.reply))

    def reply(self, args):
        prefix = "repos/daiseeai/deploy.devops/"
        self.assertEqual(args[:2], ["gh", "api"])
        replies = {
            prefix + "compare/" + "a" * 40 + "..." + "b" * 40: {"files": [self.change]},
            prefix + "git/trees/" + "b" * 40: {"truncated": False, "tree": [self.entry]},
            prefix + "git/blobs/" + "c" * 40: {
                "sha": "c" * 40,
                "encoding": "base64",
                "content": base64.b64encode(json.dumps(self.pin).encode()).decode(),
            },
        }
        return json.dumps(replies[args[2]]).encode()

    def test_new_promotion_and_rollback_use_immutable_refs(self):
        for status in ("added", "modified"):
            self.change["status"] = status
            result = self.promote(self.pr)
            self.assertEqual(result["image"], self.pin["image"] + "@" + self.pin["digest"])
            self.assertEqual(result["lock-commit"], self.pr["head"]["sha"])
            self.assertEqual(result["source-commit"], self.pin["source_commit"])

    def test_reject_mixed_changes_before_reading_candidate(self):
        self.api.side_effect = None
        self.api.return_value = json.dumps(
            {"files": [self.change, {"filename": "docker/ffmpeg/verify-index.sh"}]}
        )
        with self.assertRaisesRegex(ValueError, "only add or modify"):
            self.promote(self.pr)
        self.api.assert_called_once()

    def test_reject_forks_and_other_bases(self):
        with patch.dict(self.pr["base"], ref="other"), self.assertRaises(ValueError):
            self.promote(self.pr)
        with (
            patch.dict(self.pr["head"], repo={"full_name": "other/repo"}),
            self.assertRaises(ValueError),
        ):
            self.promote(self.pr)
        self.api.assert_not_called()

    def test_reject_invalid_lock_or_tree(self):
        for status in ("removed", "renamed"):
            with patch.dict(self.change, status=status), self.assertRaises(ValueError):
                self.promote(self.pr)
        for change in ({"mode": "120000"}, {"size": 20000}, {"sha": "f" * 40}):
            with (
                patch.dict(self.entry, change),
                self.assertRaisesRegex(ValueError, "regular lockfile"),
            ):
                self.promote(self.pr)
        self.pin["image"] = "another/registry"
        with self.assertRaisesRegex(ValueError, "invalid FFmpeg image lock field"):
            self.promote(self.pr)
