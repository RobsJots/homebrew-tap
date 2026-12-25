#!/usr/bin/env python3
"""Qualify GitHub release artifacts and maintain versioned Homebrew casks."""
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


def fail(message):
    raise RuntimeError('Manual review required: ' + message)


def run(*args):
    subprocess.run(args, check=True)


def release_for(repository):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'homebrew-tap-maintainer'}
    if os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    req = urllib.request.Request('https://api.github.com/repos/' + repository + '/releases/latest', headers=headers)
    with urllib.request.urlopen(req, timeout=40) as response:
        return json.load(response)


def update(config):
    token = config['token']
    path = ROOT / 'Casks' / (token + '.rb')
    text = path.read_text()
    version_match = re.search(r'^  version "([^"]+)"$', text, re.M)
    checksum_match = re.search(r'^  sha256 "([0-9a-f]{64})"$', text, re.M)
    url_match = re.search(r'^  url "([^"]+)"$', text, re.M)
    if not all((version_match, checksum_match, url_match)):
        fail(token + ': cask stanzas not recognized')

    old = version_match.group(1)
    release = release_for(config['repository'])
    tag = release['tag_name']
    if release['draft'] or release['prerelease'] or not re.fullmatch(r'v?\d+(?:\.\d+)+', tag):
        fail(token + ': latest release is not an eligible application version')
    version = tag.removeprefix('v')
    numbers = lambda s: tuple(int(x) for x in s.split('.'))
    if numbers(version) < numbers(old):
        fail(token + ': release version regressed')
    if version == old:
        print(token + ': unchanged at ' + old)
        return

    pattern = config['asset_regex'].replace('{version}', re.escape(version))
    assets = [a for a in release['assets'] if re.fullmatch(pattern, a['name'])]
    if len(assets) != 1:
        fail(token + ': expected exactly one matching complete archive')
    asset = assets[0]
    if not config['min_bytes'] <= asset['size'] <= config['max_bytes']:
        fail(token + ': unexpected archive size')
    url = asset['browser_download_url']
    prefix = 'https://github.com/' + config['repository'] + '/releases/download/'
    if not url.startswith(prefix):
        fail(token + ': download provenance mismatch')
    if '/releases/download/' + tag + '/' not in url:
        fail(token + ': download tag mismatch')
    if not url.endswith('/' + asset['name']):
        fail(token + ': asset URL/filename mismatch')

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / 'application.zip'
        extracted = root / 'extracted'
        extracted.mkdir()
        digest = hashlib.sha256()
        req = urllib.request.Request(url, headers={'User-Agent': 'homebrew-tap-maintainer'})
        with urllib.request.urlopen(req, timeout=120) as response, archive.open('wb') as output:
            while block := response.read(1024 * 1024):
                digest.update(block)
                output.write(block)
                if output.tell() > config['max_bytes']:
                    fail(token + ': archive exceeded size limit')
        if archive.stat().st_size != asset['size']:
            fail(token + ': downloaded size mismatch')
        with zipfile.ZipFile(archive) as z:
            if z.testzip():
                fail(token + ': corrupt ZIP archive')
            info_name = config['app'] + '/Contents/Info.plist'
            if info_name not in z.namelist():
                fail(token + ': application metadata missing')
        run('ditto', '-x', '-k', str(archive), str(extracted))
        app = extracted / config['app']
        with (app / 'Contents/Info.plist').open('rb') as f:
            info = plistlib.load(f)
        if info.get('CFBundleIdentifier') != config['bundle_id']:
            fail(token + ': bundle identifier mismatch')
        if info.get('CFBundleShortVersionString') != version:
            fail(token + ': application version mismatch')
        executable_name = info.get('CFBundleExecutable')
        if not executable_name:
            fail(token + ': executable missing')
        executable = app / 'Contents/MacOS' / executable_name
        if not executable.is_file():
            fail(token + ': executable missing')
        run('codesign', '--verify', '--deep', '--strict', str(app))
        run('spctl', '--assess', '--type', 'execute', str(app))
        architectures = subprocess.check_output(['lipo', '-archs', str(executable)], text=True).split()
        if not set(config['architectures']).issubset(architectures):
            fail(token + ': architecture mismatch')

        # Homebrew needs an interpolated version token, not a literal versioned URL.
        # Replace only the verified version components; preserve the release's build number.
        if url.count(version) < 2:
            fail(token + ': URL does not contain version in tag and artifact')
        versioned_url = url.replace('/' + tag + '/', '/v#{version}/', 1)
        filename = asset['name']
        if filename.count(version) != 1:
            fail(token + ': asset filename version is ambiguous')
        versioned_url = versioned_url.replace('/' + filename, '/' + filename.replace(version, '#{version}', 1), 1)
        if versioned_url.count('#{version}') != 2:
            fail(token + ': version interpolation failed')

        updated = text.replace(version_match.group(0), '  version "' + version + '"', 1)
        updated = updated.replace(checksum_match.group(0), '  sha256 "' + digest.hexdigest() + '"', 1)
        updated = updated.replace(url_match.group(0), '  url "' + versioned_url + '"', 1)
        path.write_text(updated)
        print(token + ': qualified ' + old + ' -> ' + version)


def main():
    for config in json.loads((ROOT / 'casks.json').read_text()):
        update(config)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
