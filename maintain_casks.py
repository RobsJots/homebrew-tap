#!/usr/bin/env python3

"""
Conservative GitHub release maintenance for Homebrew casks.

Uses Python's standard library and macOS system utilities.

Responsibilities:
- Discover stable upstream releases.
- Select configured macOS artifacts.
- Verify application identity.
- Validate architecture and code signatures.
- Calculate SHA-256 checksums.
- Update existing Homebrew cask definitions.

Does not install or upgrade applications.
"""

import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parent
API = "https://api.github.com/repos/"


def fail(message):
    raise RuntimeError("Manual review required: " + message)


def run(*args):
    subprocess.run(args, check=True)


def github_release(repository):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "homebrew-tap-maintainer",
    }

    token = os.environ.get("GH_TOKEN")

    if token:
        headers["Authorization"] = "Bearer " + token

    request = urllib.request.Request(
        API + repository + "/releases/latest",
        headers=headers,
    )

    with urllib.request.urlopen(request, timeout=40) as response:
        return json.load(response)


def version_numbers(version):
    return tuple(int(part) for part in version.split("."))


def update_cask(config):
    token = config["token"]

    path = ROOT / "Casks" / (token + ".rb")
    text = path.read_text()

    version_match = re.search(
        r'^  version "([^"]+)"$',
        text,
        re.MULTILINE,
    )

    checksum_match = re.search(
        r'^  sha256 "([0-9a-f]{64})"$',
        text,
        re.MULTILINE,
    )

    if not version_match or not checksum_match:
        fail(token + ": existing cask format not recognized")

    current_version = version_match.group(1)

    release = github_release(config["repository"])
    tag = release["tag_name"]

    if release["draft"] or release["prerelease"]:
        fail(token + ": latest release is not stable")

    if not re.fullmatch(r"v?\d+(?:\.\d+)+", tag):
        fail(token + ": unexpected release tag")

    new_version = tag.removeprefix("v")

    if version_numbers(new_version) < version_numbers(current_version):
        fail(token + ": upstream version regressed")

    if new_version == current_version:
        print(token + ": unchanged at " + current_version)
        return

    pattern = config["asset_regex"].replace(
        "{version}",
        re.escape(new_version),
    )

    assets = [
        asset
        for asset in release["assets"]
        if re.fullmatch(pattern, asset["name"])
    ]

    if len(assets) != 1:
        fail(
            token
            + ": expected exactly one complete application archive"
        )

    asset = assets[0]

    if not (
        config["min_bytes"]
        <= asset["size"]
        <= config["max_bytes"]
    ):
        fail(token + ": unexpected archive size")

    url = asset["browser_download_url"]

    expected_prefix = (
        "https://github.com/"
        + config["repository"]
        + "/releases/download/"
    )

    if not url.startswith(expected_prefix):
        fail(token + ": download provenance mismatch")

    with tempfile.TemporaryDirectory() as temporary:
        temporary_path = Path(temporary)

        archive = temporary_path / "application.zip"
        extracted = temporary_path / "extracted"

        extracted.mkdir()

        digest = hashlib.sha256()

        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "homebrew-tap-maintainer"
            },
        )

        with (
            urllib.request.urlopen(request, timeout=120) as response,
            archive.open("wb") as output,
        ):
            while block := response.read(1024 * 1024):
                digest.update(block)
                output.write(block)

                if output.tell() > config["max_bytes"]:
                    fail(token + ": archive exceeded size limit")

        if archive.stat().st_size != asset["size"]:
            fail(token + ": downloaded size mismatch")

        with zipfile.ZipFile(archive) as zip_file:
            bad_member = zip_file.testzip()

            if bad_member:
                fail(token + ": corrupt ZIP archive")

            info_path = (
                config["app"]
                + "/Contents/Info.plist"
            )

            if info_path not in zip_file.namelist():
                fail(token + ": application metadata missing")

        # Preserve macOS application bundle metadata.
        run(
            "ditto",
            "-x",
            "-k",
            str(archive),
            str(extracted),
        )

        app = extracted / config["app"]
        plist_path = app / "Contents" / "Info.plist"

        with plist_path.open("rb") as stream:
            info = plistlib.load(stream)

        if info.get("CFBundleIdentifier") != config["bundle_id"]:
            fail(token + ": bundle identifier mismatch")

        if info.get("CFBundleShortVersionString") != new_version:
            fail(token + ": application version mismatch")

        executable_name = info.get("CFBundleExecutable")

        if not executable_name:
            fail(token + ": executable not identified")

        executable = app / "Contents" / "MacOS" / executable_name

        if not executable.is_file():
            fail(token + ": executable missing")

        run(
            "codesign",
            "--verify",
            "--deep",
            "--strict",
            str(app),
        )

        run(
            "spctl",
            "--assess",
            "--type",
            "execute",
            str(app),
        )

        architectures = subprocess.check_output(
            ["lipo", "-archs", str(executable)],
            text=True,
        ).split()

        expected_architectures = set(config["architectures"])

        if not expected_architectures.issubset(architectures):
            fail(token + ": incompatible executable architecture")

        new_text = text.replace(
            version_match.group(0),
            '  version "' + new_version + '"',
            1,
        )

        new_text = new_text.replace(
            checksum_match.group(0),
            '  sha256 "' + digest.hexdigest() + '"',
            1,
        )

        url_match = re.search(
            r'^  url "[^"]+"$',
            new_text,
            re.MULTILINE,
        )

        if not url_match:
            fail(token + ": cask URL stanza not recognized")

        new_text = new_text.replace(
            url_match.group(0),
            '  url "' + url + '"',
            1,
        )

        path.write_text(new_text)

        print(
            token
            + ": qualified "
            + current_version
            + " -> "
            + new_version
        )


def main():
    configuration_path = ROOT / "casks.json"

    configurations = json.loads(
        configuration_path.read_text()
    )

    for config in configurations:
        update_cask(config)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
