"""Read a promotion as GitHub data. Never check out or execute the candidate."""

import base64
import json
import os
import re
import subprocess
from pathlib import Path

from resolve import resolve

REPO = "daiseeai/deploy.devops"
LOCK = "ffmpeg-image.lock.json"


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"]))


def resolve_promotion(pr):
    base, head = pr["base"], pr["head"]
    if base["ref"] != "main" or any(side["repo"]["full_name"] != REPO for side in (base, head)):
        raise ValueError("Expected a same-repository promotion targeting deploy.devops main")
    before, candidate = base["sha"], head["sha"]
    if not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in (before, candidate)):
        raise ValueError("Invalid promotion commit")

    # Compare the immutable event pair. A branch or PR number can move mid-run.
    files = api(f"compare/{before}...{candidate}")["files"]
    if (
        len(files) != 1
        or files[0]["filename"] != LOCK
        or files[0]["status"] not in ("added", "modified")
    ):
        raise ValueError(f"A promotion must only add or modify {LOCK}")

    tree = api(f"git/trees/{candidate}")
    entry = next((item for item in tree["tree"] if item["path"] == LOCK), None)
    if (
        tree["truncated"]
        or not entry
        or entry["type"] != "blob"
        or entry["mode"] != "100644"
        or entry["sha"] != files[0]["sha"]
        or not 0 < entry["size"] <= 16384
    ):
        raise ValueError("Expected one regular lockfile matching the promotion diff")

    blob = api(f"git/blobs/{entry['sha']}")
    if blob["encoding"] != "base64" or blob["sha"] != entry["sha"]:
        raise ValueError("Unexpected promotion blob")
    pin = json.loads(base64.b64decode(blob["content"]))
    return {**resolve(pin), "lock-commit": candidate}


if __name__ == "__main__":
    if (
        os.environ["GITHUB_EVENT_NAME"] != "pull_request_target"
        or os.environ["GITHUB_REPOSITORY"] != REPO
    ):
        raise SystemExit("Promotion verification requires the trusted pull_request_target workflow")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    for key, value in resolve_promotion(event["pull_request"]).items():
        print(f"{key}={value}")
