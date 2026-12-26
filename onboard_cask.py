#!/usr/bin/env python3
"""Conservatively create a Homebrew cask from a GitHub repository URL.

Supports a single versioned ZIP containing one signed .app at its root.
Ambiguous or unsupported distributions require manual review.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 1_000_000_000
MIN_BYTES = 1_000_000


def fail(message):
    raise RuntimeError('Manual review required: ' + message)


def normalize(value):
    url = urllib.parse.urlsplit(value.strip())
    if url.scheme != 'https' or url.hostname not in ('github.com', 'www.github.com') or url.username or url.password or url.port:
        fail('Expected an HTTPS github.com repository or releases URL')
    parts = [urllib.parse.unquote(p) for p in url.path.strip('/').split('/')]
    if len(parts) < 2 or not all(re.fullmatch(r'[A-Za-z0-9_.-]+', p) for p in parts[:2]):
        fail('Invalid repository owner/name')
    if len(parts) > 2 and parts[2] not in ('releases',):
        fail('Use the repository or releases page, not an arbitrary subpage')
    return '/'.join(parts[:2])


def headers():
    h = {'Accept': 'application/vnd.github+json', 'User-Agent': 'homebrew-tap-onboarder'}
    if os.environ.get('GH_TOKEN'):
        h['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    return h


def api(path):
    req = urllib.request.Request('https://api.github.com/' + path, headers=headers())
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.load(response)


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def versioned_url(url, tag, name, version):
    # Interpolate only if the URL really encodes the release version.
    marker = '/releases/download/' + tag + '/'
    if marker not in url or url.count(marker) != 1 or name.count(version) != 1:
        fail('Asset URL cannot be safely version-interpolated')
    tag_template = tag.replace(version, '#{version}', 1)
    if '#{version}' not in tag_template:
        fail('Release tag cannot be safely version-interpolated')
    filename_template = name.replace(version, '#{version}', 1)
    return url.replace(marker, '/releases/download/' + tag_template + '/', 1).replace('/' + name, '/' + filename_template, 1)


def candidates(release):
    result = []
    for asset in release['assets']:
        name = asset['name']
        if not name.lower().endswith('.zip') or not MIN_BYTES <= asset['size'] <= MAX_BYTES:
            continue
        if re.search(r'(source|symbols|debug|delta|patch|windows|linux|android|ios)', name, re.I):
            continue
        result.append(asset)
    return result


def inspect(asset, repo, tag, version):
    url = asset['browser_download_url']
    prefix = 'https://github.com/' + repo + '/releases/download/' + tag + '/'
    if not url.startswith(prefix) or not url.endswith('/' + asset['name']):
        fail('Download provenance mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'app.zip'
        digest = hashlib.sha256()
        req = urllib.request.Request(url, headers={'User-Agent': 'homebrew-tap-onboarder'})
        with urllib.request.urlopen(req, timeout=120) as response, archive.open('wb') as output:
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                output.write(chunk)
                if output.tell() > MAX_BYTES:
                    fail('Download exceeds safety limit')
        if archive.stat().st_size != asset['size']:
            fail('Downloaded size differs from release metadata')
        with zipfile.ZipFile(archive) as z:
            if z.testzip():
                fail('Corrupt ZIP')
            names = z.namelist()
            plists = [n for n in names if re.fullmatch(r'[^/]+\.app/Contents/Info\.plist', n)]
            if len(plists) != 1:
                fail('Expected exactly one root-level .app bundle in ZIP')
            app_name = plists[0].split('/')[0]
            info = plistlib.loads(z.read(plists[0]))
            if info.get('CFBundleShortVersionString') != version:
                fail('Bundle version differs from release version')
            bundle_id = info.get('CFBundleIdentifier')
            executable_name = info.get('CFBundleExecutable')
            if not bundle_id or not executable_name or '/' in executable_name:
                fail('Missing or invalid application identity')
            # Check archive paths and symlinks before extraction. macOS .app
            # frameworks routinely use legitimate internal symlinks.
            for item in z.infolist():
                p = PurePosixPath(item.filename)
                if p.is_absolute() or '..' in p.parts or '\\' in item.filename:
                    fail('Unsafe ZIP path')
                mode = (item.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    target = z.read(item).decode('utf-8', errors='strict')
                    if not target or target.startswith('/') or '\\' in target or '\x00' in target:
                        fail('Unsafe symlink target')
                    # Resolve the link lexically relative to its parent.
                    parts = list(p.parent.parts)
                    for component in PurePosixPath(target).parts:
                        if component in ('', '.'):
                            continue
                        if component == '..':
                            if not parts:
                                fail('Symlink escapes archive')
                            parts.pop()
                        else:
                            parts.append(component)
                    if not parts or parts[0] != app_name:
                        fail('Symlink escapes application bundle')
        extracted = Path(tmp) / 'unpacked'
        extracted.mkdir()
        subprocess.run(['ditto', '-x', '-k', str(archive), str(extracted)], check=True)
        app = extracted / app_name
        executable = app / 'Contents' / 'MacOS' / executable_name
        if not executable.is_file():
            fail('Executable missing')
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)
        subprocess.run(['spctl', '--assess', '--type', 'execute', str(app)], check=True)
        archs = command('lipo', '-archs', str(executable)).split()
        if not set(archs).intersection({'arm64', 'x86_64'}):
            fail('No supported macOS architecture')
        return {'name': app_name, 'bundle_id': bundle_id, 'archs': archs,
                'sha': digest.hexdigest(), 'url': versioned_url(url, tag, asset['name'], version)}


def main(value):
    repo = normalize(value)
    metadata = api('repos/' + repo)
    if metadata.get('archived') or metadata.get('disabled'):
        fail('Repository is archived or disabled')
    release = api('repos/' + repo + '/releases/latest')
    tag = release['tag_name']
    if release['draft'] or release['prerelease'] or not re.fullmatch(r'v?\d+(?:\.\d+)+', tag):
        fail('Release tag is not an eligible numeric version')
    version = tag.removeprefix('v')
    assets = candidates(release)
    # Deliberately refuse to guess among multiple distributions.
    if len(assets) != 1:
        fail(f'Found {len(assets)} candidate ZIPs; exactly one required: ' + ', '.join(a['name'] for a in assets))
    result = inspect(assets[0], repo, tag, version)
    if set(result['archs']) != {'arm64', 'x86_64'}:
        fail('Single-architecture cask requires explicit Homebrew architecture handling')
    token = re.sub(r'[^a-z0-9]+', '-', result['name'].removesuffix('.app').lower()).strip('-')
    if not token or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', token):
        fail('Could not derive valid cask token')
    path = ROOT / 'Casks' / (token + '.rb')
    registry_path = ROOT / 'casks.json'
    registry = json.loads(registry_path.read_text())
    if not isinstance(registry, list):
        fail('Registry must be a JSON array')
    if path.exists() or any(c['token'] == token or c['repository'].lower() == repo.lower() for c in registry):
        fail('Application is already managed; refusing overwrite')
    name = result['name'].removesuffix('.app')
    description = (metadata.get('description') or 'macOS application').strip().replace('\n', ' ')
    description = re.sub(r'\s+', ' ', description)[:110]
    def ruby(s):
        return s.replace('\\', '\\\\').replace('"', '\\"').replace('#{', '\\#{')
    # URL must preserve Homebrew interpolation; do not escape #{version}.
    cask = (f'cask "{token}" do\n'
            f'  version "{version}"\n'
            f'  sha256 "{result["sha"]}"\n\n'
            f'  url "{result["url"]}"\n'
            f'  name "{ruby(name)}"\n'
            f'  desc "{ruby(description)}"\n'
            f'  homepage "https://github.com/{repo}"\n\n'
            f'  app "{ruby(result["name"])}"\n'
            'end\n')
    # The updater needs an exact filename regex and stable release naming.
    regex = re.escape(assets[0]['name']).replace(re.escape(version), '{version}', 1)
    config = {'token': token, 'repository': repo, 'asset_regex': regex,
              'app': result['name'], 'bundle_id': result['bundle_id'],
              'architectures': sorted(result['archs']),
              'min_bytes': MIN_BYTES, 'max_bytes': MAX_BYTES}
    path.parent.mkdir(exist_ok=True)
    path.write_text(cask)
    registry.append(config)
    registry_path.write_text(json.dumps(registry, indent=2) + '\n')
    print(f'Created {path.relative_to(ROOT)} for {repo} {version}')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            fail('Usage: onboard_cask.py https://github.com/owner/repo')
        main(sys.argv[1])
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
