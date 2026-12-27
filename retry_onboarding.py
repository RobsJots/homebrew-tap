#!/usr/bin/env python3
"""Event-driven GitHub hosted-runner capacity recovery, with bounded monitoring."""
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime

REPO = os.environ['GITHUB_REPOSITORY']
TOKEN = os.environ['GH_TOKEN']
RUN_ID = os.getenv('DIAGNOSE_RUN_ID', '').strip() or os.getenv('EVENT_RUN_ID', '').strip()
DRY = os.getenv('DRY_RUN', 'true').lower() == 'true'
MONITOR = os.getenv('MONITOR', 'false').lower() == 'true'
CAPACITY = re.compile(r'capacity constraints|runner capacity|out of capacity|job was not acquired by runner|no runner capacity available', re.I)
BACKOFF = (300, 600, 1200, 1800)
MAX_ATTEMPTS = 8
MAX_AGE = 7200
ELIGIBLE_WORKFLOWS = {'onboard-cask.yml', 'maintain-casks.yml'}


def api(method, path):
    req = urllib.request.Request('https://api.github.com/repos/' + REPO + path,
        method=method, headers={'Authorization': 'Bearer ' + TOKEN,
        'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'homebrew-tap-capacity-retry'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            b = r.read()
            return json.loads(b) if b else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'GitHub API {method} {path}: HTTP {e.code}') from e


def ts(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def run_info(run_id):
    return api('GET', f'/actions/runs/{run_id}')


def evidence(run_id, run):
    if run.get('status') != 'completed' or run.get('conclusion') != 'failure':
        return False
    jobs = api('GET', f'/actions/runs/{run_id}/jobs?per_page=100').get('jobs', [])
    for job in jobs:
        if job.get('conclusion') not in ('cancelled', 'failure') or job.get('runner_name') or job.get('steps'):
            continue
        check_id = str(job.get('check_run_url', '')).rsplit('/', 1)[-1]
        if not check_id.isdigit():
            check_id = str(job['id'])
        annotations = api('GET', f'/check-runs/{check_id}/annotations?per_page=100')
        for a in annotations if isinstance(annotations, list) else []:
            text = ' '.join(str(a.get(k, '')) for k in ('title', 'message', 'raw_details'))
            if CAPACITY.search(text):
                print('Confirmed annotation:', text[:300], flush=True)
                return True
    return False


def wait_for_next_attempt(run_id, old_attempt, deadline):
    while time.time() < deadline:
        time.sleep(45)
        run = run_info(run_id)
        if run.get('conclusion') == 'cancelled':
            print('Workflow cancelled; stopping controller', flush=True)
            return False
        if int(run.get('run_attempt', 1)) > old_attempt and run.get('status') == 'completed':
            return True
    print('Monitoring window expired', flush=True)
    return False


def process(run_id):
    while True:
        run = run_info(run_id)
        workflow_path = str(run.get('path') or '').split('@', 1)[0].rsplit('/', 1)[-1]
        if workflow_path not in ELIGIBLE_WORKFLOWS:
            print('Workflow not eligible for capacity retry:', workflow_path, flush=True)
            return
        attempt = int(run.get('run_attempt', 1))
        status, conclusion = run.get('status'), run.get('conclusion')
        print('Run:', run_id, 'attempt:', attempt, 'status:', status, 'conclusion:', conclusion, flush=True)
        if conclusion == 'cancelled':
            print('User-cancelled workflow; no retry', flush=True)
            return
        if status != 'completed':
            print('Attempt active or queued; no additional retry', flush=True)
            return
        if not evidence(run_id, run):
            print('No confirmed capacity failure; stopping', flush=True)
            return
        if attempt >= MAX_ATTEMPTS or time.time() - ts(run['created_at']) >= MAX_AGE:
            print('Retry limit reached', flush=True)
            return
        delay = BACKOFF[min(attempt - 1, len(BACKOFF) - 1)]
        # GitHub's updated_at is not necessarily the exact job completion time.
        ready_at = ts(run.get('updated_at') or run['created_at']) + delay
        deadline = ts(run['created_at']) + MAX_AGE
        if DRY:
            print('DRY RUN: eligible capacity failure; remaining backoff:', max(0, int(ready_at - time.time())), flush=True)
            return
        while time.time() < ready_at:
            if not MONITOR:
                print('Backoff pending; controller not monitoring', flush=True)
                return
            time.sleep(min(45, max(1, ready_at - time.time())))
            latest = run_info(run_id)
            if latest.get('conclusion') == 'cancelled':
                print('Workflow cancelled during backoff; stopping', flush=True)
                return
            if latest.get('status') != 'completed' or int(latest.get('run_attempt', 1)) != attempt:
                print('Another attempt started; stopping this controller', flush=True)
                return
            if time.time() >= deadline:
                print('Two-hour window expired', flush=True)
                return
        # Recheck before mutating: no retry after cancellation or manual rerun.
        latest = run_info(run_id)
        if latest.get('conclusion') != 'failure' or latest.get('status') != 'completed' or int(latest.get('run_attempt', 1)) != attempt:
            print('State changed; no retry', flush=True)
            return
        if not evidence(run_id, latest):
            print('Capacity evidence no longer present; stopping', flush=True)
            return
        api('POST', f'/actions/runs/{run_id}/rerun')
        print('Rerun requested for', run_id, flush=True)
        if not MONITOR or not wait_for_next_attempt(run_id, attempt, deadline):
            return


def main():
    if RUN_ID:
        process(RUN_ID)
    else:
        print('No run ID supplied; no historical sweep', flush=True)


if __name__ == '__main__':
    main()
