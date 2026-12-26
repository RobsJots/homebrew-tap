#!/usr/bin/env python3
"""Remove an exactly identified managed cask, without uninstalling software."""
import json
from pathlib import Path
import re
import sys
from onboard_cask import report

ROOT = Path(__file__).resolve().parent


def remove(token):
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', token):
        raise ValueError('Invalid cask token')
    registry_path = ROOT / 'casks.json'
    registry = json.loads(registry_path.read_text())
    if not isinstance(registry, list):
        raise ValueError('Registry must be a JSON array')
    matching = [x for x in registry if x.get('token') == token]
    if len(matching) != 1:
        raise ValueError('Exactly one registered cask must match the token')
    entry = matching[0]
    path = ROOT / 'Casks' / (token + '.rb')
    if not path.is_file() or path.is_symlink():
        raise ValueError('Cask file missing or unsafe')
    if not path.read_text().startswith(f'cask "{token}" do\n'):
        raise ValueError('Cask file identity mismatch')
    repo = entry['repository']
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
        raise ValueError('Invalid registered repository')
    # Stage the updated results before modifying the registry or deleting the cask.
    results_path = ROOT / 'onboarding-results.json'
    results = json.loads(results_path.read_text()) if results_path.exists() else []
    if not isinstance(results, list):
        raise ValueError('Results must be a JSON array')
    path.unlink()
    registry_path.write_text(json.dumps([x for x in registry if x.get('token') != token], indent=2) + '\n')
    report(repo, 'removed', 'Removed from personal tap; installed applications unaffected.', 'personal_tap', token)
    print('Removed registered cask:', token)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python3 remove_cask.py <exact-token>')
    try:
        remove(sys.argv[1])
    except Exception as exc:
        sys.exit(str(exc))
