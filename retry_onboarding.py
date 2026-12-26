#!/usr/bin/env python3
"""Retry only confirmed GitHub-hosted runner capacity failures."""
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPO = os.environ['GITHUB_REPOSITORY']
TOKEN = os.environ['GH_TOKEN']
RUN_ID = os.getenv('DIAGNOSE_RUN_ID', '').strip() or os.getenv('EVENT_RUN_ID', '').strip()
DRY = os.getenv('DRY_RUN', 'true').lower() != 'false'
WAIT = os.getenv('WAIT_FOR_ELIGIBILITY', 'false').lower() == 'true'
CAPACITY = re.compile(r'capacity constraints|runner capacity|out of capacity|job was not acquired by runner|no runner capacity available', re.I)
BACKOFF = (300, 600, 1200, 1800)
MAX_ATTEMPTS = 12
MAX_AGE = 7200


def api(method, path):
    url = 'https://api.github.com/repos/' + REPO + path
    req = urllib.request.Request(url, method=method, headers={
        'Authorization': 'Bearer ' + TOKEN,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'homebrew-tap-capacity-retry'})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = response.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'GitHub API {method} {path}: HTTP {exc.code}: {exc.read()[:300]!r}') from exc


def timestamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def inspect(run_id):
    run = api('GET', f'/actions/runs/{run_id}')
    jobs = api('GET', f'/actions/runs/{run_id}/jobs?per_page=100').get('jobs', [])
    if run.get('status') != 'completed' or run.get('conclusion') != 'failure':
        return run, False
    for job in jobs:
        if job.get('conclusion') not in ('cancelled', 'failure') or job.get('runner_name') or job.get('steps'):
            continue
        check_id = job.get('check_run_url', '').rsplit('/', 1)[-1]
        if not check_id.isdigit():
            check_id = str(job.get('id', ''))
        annotations = api('GET', f'/check-runs/{check_id}/annotations?per_page=100')
        if not isinstance(annotations, list):
            annotations = []
        print('Check-run annotations:', len(annotations), flush=True)
        for note in annotations:
            text = ' '.join(str(note.get(k, '')) for k in ('title', 'message', 'raw_details'))
            print('Annotation:', text[:400], flush=True)
            if CAPACITY.search(text):
                return run, True
    return run, False


def process(run_id):
    while True:
        run, matched = inspect(run_id)
        attempt = int(run.get('run_attempt', 1))
        print('Run:', run_id, 'status:', run.get('status'), 'conclusion:', run.get('conclusion'), 'attempt:', attempt, flush=True)
        print('Explicit capacity match:', matched, flush=True)
        if not matched:
            print('No confirmed capacity diagnostic for run', run_id, flush=True)
            return
        if attempt >= MAX_ATTEMPTS:
            print('Retry limit reached:', run_id, flush=True)
            return
        now = time.time()
        created = timestamp(run['created_at'])
        if now - created > MAX_AGE:
            print('Run exceeded two-hour age limit:', run_id, flush=True)
            return
        delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        finished = timestamp(run.get('updated_at') or run['created_at'])
        remaining = max(0, delay - (now - finished))
        if remaining:
            if not WAIT:
                print('Not eligible for another', round(remaining), 'seconds', flush=True)
                return
            print('Waiting', round(remaining), 'seconds before retry', flush=True)
            time.sleep(min(remaining, 60))
            continue
        if DRY:
            print('DRY RUN: would request rerun', run_id, flush=True)
            return
        print('Confirmed capacity failure:', run_id, 'attempt:', attempt, flush=True)
        api('POST', f'/actions/runs/{run_id}/rerun')
        print('Rerun requested for', run_id, flush=True)
        if not WAIT:
            return
        # Wait for the new attempt to finish. A long queue is not a failure.
        deadline = min(created + MAX_AGE, time.time() + 3600)
        while time.time() < deadline:
            time.sleep(45)
            current = api('GET', f'/actions/runs/{run_id}')
            if int(current.get('run_attempt', 1)) > attempt and current.get('status') == 'completed':
                break
        else:
            print('Monitoring window ended; leaving running/queued attempt untouched', flush=True)
            return


def main():
    if RUN_ID:
        process(RUN_ID)
        return
    runs = api('GET', '/actions/workflows/onboard-cask.yml/runs?per_page=100').get('workflow_runs', [])
    for run in runs:
        if run.get('status') == 'completed' and run.get('conclusion') == 'failure':
            if time.time() - timestamp(run['created_at']) <= MAX_AGE:
                process(run['id'])


if __name__ == '__main__':
    main()
