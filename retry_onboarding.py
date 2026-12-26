#!/usr/bin/env python3
"""Retry only confirmed GitHub-hosted runner acquisition failures."""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = os.environ.get('GITHUB_API_URL', 'https://api.github.com').rstrip('/')
REPO = os.environ['GITHUB_REPOSITORY']
TOKEN = os.environ['GH_TOKEN']
WORKFLOW = 'onboard-cask.yml'
MAX_ATTEMPTS = 12
MAX_AGE = dt.timedelta(hours=2)
CAPACITY = re.compile(
    r'(?i)(?:capacity constraints|runner capacity|out of capacity|'
    r'no available (?:hosted )?runners|'
    r'job was not acquired by runner|'
    r'not acquired by runner of type hosted|'
    r'failed to (?:acquire|allocate|provision) (?:a |the )?runner|'
    r'no runner capacity available)'
)


def request(method, path):
    req = urllib.request.Request(
        API + '/repos/' + REPO + path,
        headers={
            'Accept': 'application/vnd.github+json',
            'Authorization': 'Bearer ' + TOKEN,
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'homebrew-tap-capacity-retry',
        }, method=method,
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        if response.status == 204:
            return None
        return json.load(response)


def parse_time(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))


def retry_delay(attempt):
    return min(30, 5 * (2 ** max(0, attempt - 1)))


def check_id_for(job):
    value = str(job.get('check_run_url') or '').rstrip('/').split('/')[-1]
    return value if value.isdecimal() else None


def evidence_for(job, verbose=False):
    # A GitHub allocation failure can mark the job 'cancelled' while the
    # enclosing workflow is 'failure'. A user cancellation is not enough.
    if job.get('conclusion') not in ('failure', 'cancelled'):
        return False
    if job.get('runner_name') or job.get('steps'):
        return False
    check_id = check_id_for(job)
    if not check_id:
        if verbose:
            print('No check-run ID available')
        return False
    check = request('GET', '/check-runs/' + check_id)
    output = check.get('output') or {}
    messages = [str(output.get(k) or '') for k in ('title', 'summary', 'text')]
    annotations = request('GET', '/check-runs/' + check_id + '/annotations?per_page=100')
    if not isinstance(annotations, list):
        annotations = []
    for annotation in annotations:
        messages.append(str(annotation.get('message') or ''))
        messages.append(str(annotation.get('title') or ''))
    if verbose:
        print('Check-run annotations:', len(annotations))
        for annotation in annotations:
            print('Annotation:', str(annotation.get('message') or '')[:500])
    return any(CAPACITY.search(text) for text in messages)


def diagnose(run_id):
    if not run_id.isdecimal():
        raise ValueError('Run ID must be numeric')
    run = request('GET', '/actions/runs/' + run_id)
    print('Run:', run_id, 'status:', run.get('status'),
          'conclusion:', run.get('conclusion'), 'attempt:', run.get('run_attempt'))
    jobs = request('GET', '/actions/runs/' + run_id + '/jobs?per_page=100&filter=latest').get('jobs', [])
    for job in jobs:
        print('Job:', job.get('name'), 'conclusion:', job.get('conclusion'),
              'runner:', job.get('runner_name'), 'steps:', len(job.get('steps') or []))
        print('Explicit capacity match:', evidence_for(job, verbose=True))


def main():
    now = dt.datetime.now(dt.timezone.utc)
    # Do not filter status=failure here: runner-acquisition failures may
    # have a cancelled job even when the workflow itself failed.
    runs = request('GET', '/actions/workflows/' + WORKFLOW + '/runs?per_page=100')
    for run in runs.get('workflow_runs', []):
        run_id = run['id']
        attempt = int(run.get('run_attempt') or 1)
        age = now - parse_time(run['created_at'])
        if run.get('event') != 'workflow_dispatch' or run.get('status') != 'completed':
            continue
        if run.get('conclusion') != 'failure':
            continue
        if attempt >= MAX_ATTEMPTS or age < dt.timedelta(0) or age > MAX_AGE:
            continue
        if now - parse_time(run['updated_at']) < dt.timedelta(minutes=retry_delay(attempt)):
            continue
        jobs = request('GET', '/actions/runs/' + str(run_id) + '/jobs?per_page=100&filter=latest').get('jobs', [])
        if len(jobs) != 1 or jobs[0].get('name') != 'onboard':
            continue
        if not evidence_for(jobs[0]):
            print('No confirmed capacity diagnostic for run', run_id)
            continue
        print('Confirmed capacity failure:', run_id, 'attempt:', attempt, flush=True)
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
