#!/usr/bin/env python3
"""Qualify GitHub release artifacts and maintain versioned Homebrew casks."""
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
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
        return 'current'

    pattern = config['asset_regex'].replace('{version}', re.escape(version))
    assets = [a for a in release['assets'] if re.fullmatch(pattern, a['name'])]
    if not assets:
        # Onboarding historically captured the *old* build number literally.
        # Allow only that numeric build segment to change, retaining every
        # other filename constraint (slim/full, extension, platform, etc.).
        flexible = re.sub(r'build[0-9]+', 'build[0-9]+', pattern)
        if flexible != pattern:
            assets = [a for a in release['assets'] if re.fullmatch(flexible, a['name'])]
            if assets:
                print(token + ': matching updated upstream build number')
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

    # Reuse the exact same archive qualification for onboarding and maintenance.
    # Refuse changed bundle identity or architecture support.
    from onboard_cask import inspect
    qualified = inspect(asset, config['repository'], tag, version)
    if qualified['bundle_id'] != config['bundle_id'] or qualified['name'] != config['app']:
        fail(token + ': application identity changed')
    if set(qualified['archs']) != set(config['architectures']):
        fail(token + ': architecture changed; manual review required')
    if asset['name'].lower().rsplit('.', 1)[-1] != config.get('archive_type', 'zip'):
        fail(token + ': distribution format changed')
    versioned_url = qualified['url']
    digest_hex = qualified['sha']

    updated = text.replace(version_match.group(0), '  version "' + version + '"', 1)
    updated = updated.replace(checksum_match.group(0), '  sha256 "' + digest_hex + '"', 1)
    updated = updated.replace(url_match.group(0), '  url "' + versioned_url + '"', 1)
    path.write_text(updated)
    print(token + ': qualified ' + old + ' -> ' + version)
    return 'pending'


def eastern_now():
    return datetime.now(ZoneInfo('America/New_York')).strftime('%m/%d/%Y %H%M')


def record(rows, config, status, message='', when=None):
    """Maintain separate operational health without rewriting onboarding status."""
    repo = config['repository']
    entry = next((r for r in rows if r.get('repository', '').casefold() == repo.casefold()), None)
    if entry is None:
        entry = {'repository': repo, 'status': 'already_managed',
                 'provider': 'personal_tap', 'cask': config['token'],
                 'cask_url': None, 'message': 'Managed by this tap (registry entry).',
                 'checked_at': '', 'timezone': 'America/New_York'}
        rows.append(entry)
    previous = entry.get('maintenance')
    health = dict(previous) if isinstance(previous, dict) else {}
    health['status'] = status
    health['message'] = message
    if status == 'failed':
        health['last_failure_at'] = when or eastern_now()
    elif status == 'current':
        health['last_checked_at'] = when or eastern_now()
    # 'pending' is qualified but not audited/published; never call it updated yet.
    entry['maintenance'] = health


def main():
    configs = json.loads((ROOT / 'casks.json').read_text())
    path = ROOT / 'onboarding-results.json'
    rows = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(configs, list) or not isinstance(rows, list):
        fail('Registry and onboarding results must be JSON arrays')
    for config in configs:
        try:
            status = update(config)
            record(rows, config, status, '' if status == 'current' else 'Qualified; awaiting audit and publication.')
        except Exception as error:
            # Preserve unrelated casks and continue processing all registered apps.
            record(rows, config, 'failed', str(error))
            print(config.get('token', '?') + ': ' + str(error), file=sys.stderr)
    rows.sort(key=lambda r: r.get('repository', '').casefold())
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
