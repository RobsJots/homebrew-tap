#!/usr/bin/env python3
"""Conservatively rerun onboarding only for explicitly diagnosed runner-capacity failures."""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get('GITHUB_API_URL', 'https://api.github.com').rstrip('/')
REPO = os.environ['GITHUB_REPOSITORY']
TOKEN = os.environ['GH_TOKEN']
WORKFLOW = 'onboard-cask.yml'
MAX_ATTEMPTS = 12  # Includes initial attempt.
MAX_AGE = dt.timedelta(hours=2)
CAPACITY = re.compile(
    r'(?i)(?:runner\s+capacity|(?:no|not enough)\s+(?:available\s+)?(?:hosted\s+)?runners|'
    r'out of capacity|capacity\s+(?:is\s+)?unavailable|'
    r'(?:failed|unable) to (?:acquire|allocate|provision) (?:a |the )?runner|'
    r'no runner capacity available|hosted runner capacity)',
)


def request(method, path):
    req = urllib.request.Request(
        API + '/repos/' + REPO + path,
        headers={
            'Accept': 'application/vnd.github+json',
            'Authorization': 'Bearer ' + TOKEN,
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'homebrew-tap-capacity-retry',
        },
        method=method,
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        if response.status == 204 or not response.headers.get('Content-Type', '').startswith('application/json'):
            return None
        return json.load(response)


def parse_time(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))


def retry_delay(attempt):
    return min(30, 5 * (2 ** max(0, attempt - 1)))


def evidence_for(job):
    # Require a failed, never-started job AND explicit capacity wording
    # from GitHub's check-run diagnostic. Never classify arbitrary failures.
    if job.get('conclusion') != 'failure' or job.get('runner_name') or job.get('steps'):
        return False
    check_id = job.get('check_run_url', '').rstrip('/').split('/')[-1]
    if not check_id.isdigit():
        check_id = str(job.get('id', ''))
    if not check_id.isdigit():
        return False
    check = request('GET', '/check-runs/' + check_id)
    output = check.get('output') or {}
    diagnostic = '\n'.join(str(output.get(k) or '') for k in ('title', 'summary', 'text'))
    return bool(CAPACITY.search(diagnostic))


def diagnose(run_id):
    """Read-only diagnostics; no rerun requests or secrets in output."""
    if not run_id.isdecimal():
        raise ValueError('Run ID must be numeric')
    run = request('GET', '/actions/runs/' + run_id)
    print('Run:', run_id, 'status:', run.get('status'),
          'conclusion:', run.get('conclusion'), 'attempt:', run.get('run_attempt'))
    jobs = request('GET', '/actions/runs/' + run_id + '/jobs?per_page=100&filter=latest').get('jobs', [])
    for job in jobs:
        print('Job:', job.get('name'), 'conclusion:', job.get('conclusion'),
              'runner:', job.get('runner_name'), 'steps:', len(job.get('steps') or []),
              'started:', job.get('started_at'))
        check_id = str(job.get('check_run_url') or '').rstrip('/').split('/')[-1]
        if check_id.isdecimal():
            check = request('GET', '/check-runs/' + check_id)
            output = check.get('output') or {}
            for field in ('title', 'summary', 'text'):
                value = str(output.get(field) or '').strip()
                if value:
                    print('Check', field + ':', value[:2000])
            print('Explicit capacity match:', bool(CAPACITY.search(' '.join(
                str(output.get(field) or '') for field in ('title', 'summary', 'text')))))


def main():
    now = dt.datetime.now(dt.timezone.utc)
    runs = request('GET', '/actions/workflows/' + WORKFLOW + '/runs?status=failure&per_page=100')
    candidates = runs.get('workflow_runs', [])
    for run in candidates:
        run_id = run['id']
        attempt = int(run.get('run_attempt') or 1)
        age = now - parse_time(run['created_at'])
        if run.get('event') != 'workflow_dispatch' or run.get('status') != 'completed':
            continue
        if attempt >= MAX_ATTEMPTS or age < dt.timedelta(0) or age > MAX_AGE:
            continue
        if now - parse_time(run['updated_at']) < dt.timedelta(minutes=retry_delay(attempt)):
            continue
        jobs = request('GET', '/actions/runs/' + str(run_id) + '/jobs?per_page=100&filter=latest').get('jobs', [])
        # Require exactly one failed onboarding job, no completed steps.
        failed = [j for j in jobs if j.get('conclusion') == 'failure']
        if len(failed) != 1 or failed[0].get('name') != 'onboard':
            continue
        if not evidence_for(failed[0]):
            print('No confirmed capacity diagnostic for run', run_id)
            continue
        print(f'Confirmed capacity failure: run={run_id}, attempt={attempt}, age={age}', flush=True)
        if os.environ.get('DRY_RUN', 'false').lower() == 'true':
            print('DRY RUN: would request rerun', run_id)
            continue
        request('POST', '/actions/runs/' + str(run_id) + '/rerun')
        print('Rerun requested for', run_id)


if __name__ == '__main__':
    try:
        diagnostic_id = os.environ.get('DIAGNOSE_RUN_ID', '').strip()
        if diagnostic_id:
            diagnose(diagnostic_id)
        else:
            main()
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, KeyError) as error:
        print('Retry controller error:', error, file=sys.stderr)
        sys.exit(1)
