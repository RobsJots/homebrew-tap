#!/usr/bin/env python3
"""Conservatively create a Homebrew cask from a GitHub repository URL.

Supports versioned ZIP and DMG releases containing one signed .app.
Ambiguous or unsupported distributions require manual review.
"""
import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 1_000_000_000
MIN_BYTES = 1_000_000


def fail(message):
    raise RuntimeError('Manual review required: ' + message)


def normalize(value):
    """Accept one GitHub repo URL or a Shortcut list of identical URLs.

    Reject mixed repositories and non-URL text; never silently choose a target.
    """
    if not isinstance(value, str) or not value.strip():
        fail('Missing repository URL')
    raw = value.strip()
    # Apple Shortcuts may stringify a URL list as [url\nurl] or url\nurl.
    matches = list(re.finditer(r'https://[^\s,\[\]"\']+', raw))
    if not matches:
        fail('Expected an HTTPS github.com repository or releases URL')
    residue = re.sub(r'https://[^\s,\[\]"\']+', '', raw)
    if residue.strip(' \t\r\n,[]"\''):
        fail('Unexpected text mixed with repository URLs')
    repositories = []
    for match in matches:
        url = urllib.parse.urlsplit(match.group().rstrip('/'))
        if (url.scheme != 'https' or url.hostname not in ('github.com', 'www.github.com')
                or url.username or url.password or url.port or url.query or url.fragment):
            fail('Expected an HTTPS github.com repository or releases URL')
        parts = [urllib.parse.unquote(p) for p in url.path.strip('/').split('/')]
        if len(parts) < 2 or not all(re.fullmatch(r'[A-Za-z0-9_.-]+', p) for p in parts[:2]):
            fail('Invalid repository owner/name')
        if len(parts) > 2 and (parts[2] != 'releases' or
                              (len(parts) > 3 and parts[3] not in ('', 'latest', 'tag'))):
            fail('Use the repository or releases page, not an arbitrary subpage')
        repositories.append('/'.join(parts[:2]))
    if len({repo.casefold() for repo in repositories}) != 1:
        fail('Multiple different GitHub repositories supplied')
    return repositories[0]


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
        if not name.lower().endswith(('.zip', '.dmg')) or not MIN_BYTES <= asset['size'] <= MAX_BYTES:
            continue
        if re.search(r'(source|symbols|debug|delta|patch|windows|linux|android|ios)', name, re.I):
            continue
        result.append(asset)
    return result


def select_candidate(assets):
    """Prefer clearly identified standard macOS releases; never break a tie by filename.

    This only chooses which archive to *inspect*. It cannot bypass bundle,
    signature, version, Gatekeeper, or architecture qualification.
    """
    if len(assets) <= 1:
        return assets

    def rank(asset):
        name = asset['name'].lower()
        parts = set(re.split(r'[^a-z0-9]+', name))
        # A portable distribution is less suitable for Homebrew Cask.
        standard = 0 if 'portable' in parts else 1
        # Explicit macOS architecture is stronger evidence than an unlabeled ZIP.
        mac_specific = 1 if parts & {'mac', 'macos', 'osx', 'darwin', 'aarch64', 'arm64', 'universal', 'universal2'} else 0
        # Universal is preferred; Apple Silicon over Intel when otherwise equal.
        arch = (3 if parts & {'universal', 'universal2'} else
                2 if parts & {'aarch64', 'arm64', 'apple', 'silicon'} else
                1 if parts & {'x64', 'x86', 'x86_64', 'amd64', 'intel'} else 0)
        dmg = 1 if name.endswith('.dmg') else 0
        return (standard, mac_specific, arch, dmg)

    scores = [(rank(asset), asset) for asset in assets]
    best = max(score for score, _ in scores)
    winners = [asset for score, asset in scores if score == best]
    if len(winners) != 1:
        fail('Multiple equally preferred ZIP/DMG assets; manual review required: '
             + ', '.join(a['name'] for a in winners))
    chosen = winners[0]
    print('Automatic asset preference:', chosen['name'],
          '(selected from', len(assets), 'eligible archive candidates)')
    return [chosen]


def verify_app(app, executable):
    subprocess.run(['codesign', '--verify', '--deep', '--strict', str(app)], check=True)
    subprocess.run(['spctl', '--assess', '--type', 'execute', str(app)], check=True)
    archs = command('lipo', '-archs', str(executable)).split()
    if not set(archs).intersection({'arm64', 'x86_64'}):
        fail('No supported macOS architecture')
    return archs


def inspect(asset, repo, tag, version):
    url = asset['browser_download_url']
    prefix = 'https://github.com/' + repo + '/releases/download/' + tag + '/'
    if not url.startswith(prefix) or not url.endswith('/' + asset['name']):
        fail('Download provenance mismatch')
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / ('app.dmg' if asset['name'].lower().endswith('.dmg') else 'app.zip')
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
        if archive.suffix == '.dmg':
            mount = Path(tmp) / 'mounted'
            mount.mkdir()
            subprocess.run(['hdiutil', 'verify', str(archive)], check=True, stdout=subprocess.DEVNULL)
            attached = False
            try:
                subprocess.run(['hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen',
                                '-mountpoint', str(mount), str(archive)], check=True,
                               stdout=subprocess.DEVNULL)
                attached = True
                apps = [p for p in mount.iterdir() if p.name.endswith('.app') and p.is_dir() and not p.is_symlink()]
                if len(apps) != 1:
                    fail('Expected exactly one root-level .app in DMG')
                app_name = apps[0].name
                app = apps[0]
                with (app / 'Contents' / 'Info.plist').open('rb') as f:
                    info = plistlib.load(f)
                if info.get('CFBundleShortVersionString') != version:
                    fail('Bundle version differs from release version')
                bundle_id = info.get('CFBundleIdentifier')
                executable_name = info.get('CFBundleExecutable')
                if not bundle_id or not executable_name or '/' in executable_name:
                    fail('Missing or invalid application identity')
                executable = app / 'Contents' / 'MacOS' / executable_name
                if not executable.is_file():
                    fail('Executable missing')
                archs = verify_app(app, executable)
            finally:
                if attached:
                    subprocess.run(['hdiutil', 'detach', str(mount)], check=True, stdout=subprocess.DEVNULL)
        else:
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
            archs = verify_app(app, executable)
        return {'name': app_name, 'bundle_id': bundle_id, 'archs': archs,
                'sha': digest.hexdigest(), 'url': versioned_url(url, tag, asset['name'], version)}



def report(repo, status, message, provider=None, cask=None, cask_url=None):
    """One current result per repository, in US Eastern 24-hour time."""
    path = ROOT / 'onboarding-results.json'
    entries = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(entries, list):
        fail('Onboarding results must be a JSON array')
    entry = {'repository': repo, 'status': status, 'provider': provider,
             'cask': cask, 'cask_url': cask_url, 'message': message,
             'checked_at': datetime.now(ZoneInfo('America/New_York')).strftime('%m/%d/%Y %H%M'),
             'timezone': 'America/New_York'}
    entries = [e for e in entries if e.get('repository', '').lower() != repo.lower()]
    entries.append(entry)
    entries.sort(key=lambda e: e['repository'].lower())
    path.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + '\n')
    print('Onboarding outcome: ' + status + ': ' + message)


def repo_from_github_url(url):
    """Only exact GitHub owner/repo provenance, never fuzzy name matching."""
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.hostname not in ('github.com', 'www.github.com'):
            return None
        parts = parsed.path.strip('/').split('/')
        if len(parts) < 2:
            return None
        return (parts[0] + '/' + parts[1]).lower()
    except (ValueError, AttributeError):
        return None


def official_cask(repo):
    """Check complete official Homebrew index before creating anything.

    A same-token but different-origin entry is ambiguous, not a match.
    """
    req = urllib.request.Request('https://formulae.brew.sh/api/cask.json',
                                 headers={'User-Agent': 'homebrew-tap-onboarder'})
    with urllib.request.urlopen(req, timeout=90) as response:
        items = json.load(response)
    if not isinstance(items, list):
        fail('Unexpected Homebrew API response')
    matches = []
    for item in items:
        if item.get('tap') != 'homebrew/cask':
            continue
        origins = [repo_from_github_url(item.get('url', '')),
                   repo_from_github_url(item.get('homepage', ''))]
        if repo.lower() in origins:
            matches.append(item)
    if len(matches) > 1:
        fail('Multiple official casks match upstream repository')
    return matches[0] if matches else None


def main(value, selected_asset=""):
    repo = normalize(value)
    registry = json.loads((ROOT / 'casks.json').read_text())
    if not isinstance(registry, list):
        fail('Registry must be a JSON array')
    managed = [c for c in registry if c.get('repository', '').lower() == repo.lower()]
    if managed:
        report(repo, 'already_managed', 'Application already managed by this tap.',
               'personal_tap', managed[0]['token'])
        return
    official = official_cask(repo)
    if official:
        token = official['token']
        report(repo, 'already_available', 'Official Homebrew cask already exists.',
               'homebrew/cask', token, 'https://formulae.brew.sh/cask/' + token)
        return
    metadata = api('repos/' + repo)
    if metadata.get('archived') or metadata.get('disabled'):
        fail('Repository is archived or disabled')
    release = api('repos/' + repo + '/releases/latest')
    tag = release['tag_name']
    if release['draft'] or release['prerelease'] or not re.fullmatch(r'v?\d+(?:\.\d+)+', tag):
        fail('Release tag is not an eligible numeric version')
    version = tag.removeprefix('v')
    assets = candidates(release)
    # A clear standard macOS distribution may be selected automatically.
    if selected_asset:
        chosen = [a for a in assets if a['name'] == selected_asset]
        if len(chosen) != 1:
            fail('Selected asset is not an eligible release artifact: ' + selected_asset)
        assets = chosen
    else:
        assets = select_candidate(assets)
    if len(assets) != 1:
        fail(f'Found {len(assets)} candidate ZIP/DMG assets; exactly one required: ' + ', '.join(a['name'] for a in assets))
    result = inspect(assets[0], repo, tag, version)
    archset = set(result['archs'])
    if not archset <= {'arm64', 'x86_64'} or not archset:
        fail('Unexpected application architectures')
    token = re.sub(r'[^a-z0-9]+', '-', result['name'].removesuffix('.app').lower()).strip('-')
    if not token or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', token):
        fail('Could not derive valid cask token')
    path = ROOT / 'Casks' / (token + '.rb')
    registry_path = ROOT / 'casks.json'
    registry = json.loads(registry_path.read_text())
    if not isinstance(registry, list):
        fail('Registry must be a JSON array')
    if path.exists() or any(c['token'] == token or c['repository'].lower() == repo.lower() for c in registry):
        fail('Application token already used in this tap')
    # A matching official token without matching upstream provenance is ambiguous.
    req = urllib.request.Request('https://formulae.brew.sh/api/cask/' + token + '.json',
                                 headers={'User-Agent': 'homebrew-tap-onboarder'})
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            existing = json.load(response)
        fail('Official cask token exists but upstream identity could not be confirmed: ' + existing.get('token', token))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
    name = result['name'].removesuffix('.app')
    description = (metadata.get('description') or 'macOS application').strip().replace('\n', ' ')
    description = re.sub(r'\s+', ' ', description)[:110]
    def ruby(s):
        return s.replace('\\', '\\\\').replace('"', '\\"').replace('#{', '\\#{')
    # URL must preserve Homebrew interpolation; do not escape #{version}.
    arch_requirement = ('  depends_on arch: :arm64\n' if archset == {'arm64'} else
                        '  depends_on arch: :intel\n' if archset == {'x86_64'} else '')
    cask = (f'cask "{token}" do\n'
            f'  version "{version}"\n'
            f'  sha256 "{result["sha"]}"\n\n'
            f'  url "{result["url"]}"\n'
            f'  name "{ruby(name)}"\n'
            f'  desc "{ruby(description)}"\n'
            f'  homepage "https://github.com/{repo}"\n\n'
            f'{arch_requirement}  app "{ruby(result["name"])}"\n'
            'end\n')
    # The updater needs an exact filename regex and stable release naming.
    regex = re.escape(assets[0]['name']).replace(re.escape(version), '{version}', 1)
    config = {'token': token, 'repository': repo, 'asset_regex': regex,
              'app': result['name'], 'bundle_id': result['bundle_id'],
              'architectures': sorted(result['archs']),
              'min_bytes': MIN_BYTES, 'max_bytes': MAX_BYTES,
              'archive_type': assets[0]['name'].rsplit('.', 1)[-1].lower()}
    path.parent.mkdir(exist_ok=True)
    path.write_text(cask)
    registry.append(config)
    registry_path.write_text(json.dumps(registry, indent=2) + '\n')
    report(repo, 'created', 'New cask generated and awaiting workflow publication.',
           'personal_tap', token)
    print(f'Created {path.relative_to(ROOT)} for {repo} {version}')


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3):
        print('Usage: onboard_cask.py https://github.com/owner/repo [exact_asset_name]', file=sys.stderr)
        sys.exit(1)
    try:
        main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else "")
    except Exception as error:
        message = str(error)
        try:
            repo = normalize(sys.argv[1])
            report(repo, 'manual_review' if message.startswith('Manual review required:') else 'failed', message)
        except Exception as reporting_error:
            print('Could not record result: ' + str(reporting_error), file=sys.stderr)
            sys.exit(1)
