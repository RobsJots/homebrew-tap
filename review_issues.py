#!/usr/bin/env python3
"""Idempotent GitHub Issues queue for onboarding decisions, no local state."""
import json
import os
from pathlib import Path
import sys
import urllib.parse
import urllib.request
from onboard_cask import normalize

ROOT = Path(__file__).resolve().parent
API = 'https://api.github.com/repos/' + os.environ['GITHUB_REPOSITORY']
OWNER = os.environ['GITHUB_REPOSITORY'].split('/')[0]
TOKEN = os.environ['GH_TOKEN']


def request(method, path, data=None):
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(API + path, data=body, method=method, headers={
        'Authorization': 'Bearer ' + TOKEN,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'Content-Type': 'application/json',
        'User-Agent': 'homebrew-tap-review-queue',
    })
    with urllib.request.urlopen(req, timeout=40) as response:
        raw = response.read()
        return json.loads(raw) if raw else {}


def main(value):
    repo = normalize(value)
    path = ROOT / 'onboarding-results.json'
    if not path.exists():
        print('No results file; skipping review queue')
        return
    matches = [r for r in json.loads(path.read_text()) if r.get('repository', '').casefold() == repo.casefold()]
    if len(matches) != 1:
        print('No unique result for requested repository; skipping review queue')
        return
    result = matches[0]
    marker = '<!-- homebrew-tap-review:' + repo.casefold() + ' -->'
    issues = []
    for page in range(1, 21):
        batch = request('GET', '/issues?state=all&per_page=100&page=' + str(page))
        issues.extend(i for i in batch if 'pull_request' not in i and marker in (i.get('body') or ''))
        if len(batch) < 100:
            break
    else:
        raise RuntimeError('Issue listing exceeded 2000 items; refusing duplicate creation')
    issues.sort(key=lambda i: i['number'], reverse=True)
    issue = issues[0] if issues else None
    status = result.get('status')
    if status in ('manual_review', 'failed'):
        body = (marker + ('\n## Manual onboarding review\n\n' if status == 'manual_review' else '\n## Failed onboarding\n\n')
                + '**Upstream:** https://github.com/' + repo + '\n\n'
                + '**Reason:** ' + str(result.get('message') or 'Unspecified') + '\n\n'
                + ('### Adjudication\n' if status == 'manual_review' else '### Investigation\n')
                + ('1. Inspect upstream release assets and choose a trustworthy macOS application distribution.\n' if status == 'manual_review' else '1. Inspect the failed GitHub Actions run and its validation logs.\n')
                + '2. In Actions > Onboard GitHub application > Run workflow, enter the same repository URL.\n'
                + ('3. Enter the **exact asset filename** in `asset_name`, run first with `publish=false`.\n' if status == 'manual_review' else '3. Retry with `publish=false` after correcting the underlying failure.\n')
                + '4. If qualification passes, rerun with `publish=true`. The normal signature, bundle, version, and architecture checks remain mandatory.\n'
                + ('5. If no asset qualifies, leave this issue open for review or close it manually as declined.\n\n' if status == 'manual_review' else '5. Leave unresolved failures open for investigation.\n\n')
                + '**Last checked:** ' + str(result.get('checked_at')) + ' America/New_York\n')
        if issue and issue['state'] == 'closed':
            print('Previously adjudicated and closed; leaving issue closed')
            return
        if issue:
            request('PATCH', '/issues/' + str(issue['number']), {'body': body, 'state': 'open'})
            print('Updated review issue #' + str(issue['number']))
        else:
            created = request('POST', '/issues', {
                'title': 'Manual cask review: ' + repo,
                'body': body,
                'assignees': [OWNER],
            })
            print('Created review issue #' + str(created['number']))
    elif issue and issue['state'] == 'open' and status in ('created', 'already_managed', 'already_available'):
        if status == 'created' and os.environ.get('PUBLICATION_SUCCEEDED') != 'true':
            print('Qualified but not published; leaving review issue open')
            return
        request('PATCH', '/issues/' + str(issue['number']), {'state': 'closed', 'state_reason': 'completed'})
        print('Resolved review issue #' + str(issue['number']))
    else:
        print('No review issue action for', status)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: review_issues.py https://github.com/owner/repo')
    main(sys.argv[1])
