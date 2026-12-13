"""Verify and publish the two tested client packages from a manual release run."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


BINARIES = ("wifi-recovery-client-linux-amd64", "wifi-recovery-client-windows-amd64.exe")


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def verify_tag(tag, revision):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected vMAJOR.MINOR.PATCH")
    ref = f"refs/tags/{tag}"
    if command("git", "rev-parse", "--verify", ref + "^{commit}") != revision:
        raise ValueError("Tag differs from the tested revision")
    local = command("git", "rev-parse", "--verify", ref)
    if command("git", "ls-remote", "--exit-code", "--refs", "origin", ref) != f"{local}\t{ref}":
        raise ValueError("Remote release tag differs from checkout")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_assets(directory):
    assets = {}
    for name in BINARIES:
        checksum = digest(directory / name)
        manifest = directory / (name + ".sha256")
        if manifest.read_text(encoding="utf-8").splitlines() != [f"{checksum}  {name}"]:
            raise ValueError(f"Checksum differs from the packaged asset or its name: {name}")
        assets[name] = f"sha256:{checksum}"
        assets[manifest.name] = f"sha256:{digest(manifest)}"
    return assets


def draft_assets(release, tag, expected):
    if release["tag_name"] != tag or not release["draft"]:
        raise ValueError("Release must still be a draft for the requested tag")
    present = {asset["name"]: asset for asset in release["assets"]}
    for name, asset in present.items():
        if name not in expected or asset["state"] != "uploaded" or asset["digest"] != expected[name]:
            raise ValueError(f"Unexpected or mismatched draft asset: {name}")
    return expected.keys() - present.keys()


def publish(tag, revision, repository, directory):
    verify_tag(tag, revision)
    expected = verified_assets(directory)
    endpoint = f"repos/{repository}/releases"
    pages = json.loads(command("gh", "api", "--paginate", "--slurp", endpoint))
    matches = [item for page in pages for item in page if item["tag_name"] == tag]
    if len(matches) > 1:
        raise ValueError("Multiple releases have the requested tag")
    if matches:
        release = matches[0]
    else:
        checksums = "\n".join(f"{expected[name].removeprefix('sha256:')}  {name}" for name in BINARIES)
        notes = f"Source: {revision}\n\nLinux and Windows amd64 executables\n\n```text\n{checksums}\n```"
        release = json.loads(command("gh", "api", "--method", "POST", endpoint, "-f",
                                     f"tag_name={tag}", "-f", f"target_commitish={revision}",
                                     "-f", f"name={tag}", "-f", f"body={notes}",
                                     "-F", "draft=true"))
    release_url = f"{endpoint}/{release['id']}"
    missing = draft_assets(release, tag, expected)
    if missing:
        command("gh", "release", "upload", tag, "--repo", repository,
                *(str(directory / name) for name in sorted(missing)))
    uploaded = json.loads(command("gh", "api", release_url))
    if draft_assets(uploaded, tag, expected):
        raise ValueError("Draft is missing one or more verified assets")
    verify_tag(tag, revision)
    command("gh", "api", "--method", "PATCH", release_url, "-F", "draft=false")


if __name__ == "__main__":
    publish(os.environ["RELEASE_TAG"], os.environ["SOURCE_SHA"],
            os.environ["GITHUB_REPOSITORY"], Path("dist"))
