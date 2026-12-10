#!/usr/bin/env python3
"""Compute the stable subset: tests whose content is unchanged since a commit at least 3 months old.

    python3 -I suite/make_stable.py <cql-tests git clone> <pinned commit> <cutoff date YYYY-MM-DD> suite/stable.txt

A test is stable if, at the last commit before the cutoff, a test with the same id existed and had the same
expression, invalid flag and output (text compared after collapsing whitespace runs to one space, so that
re-indentation alone does not make a test "new"). The header of the output file records both commits.
"""
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

NS = '{http://hl7.org/fhirpath/tests}'


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], check=True, capture_output=True, text=True).stdout


def norm(s):
    return None if s is None else re.sub(r'\s+', ' ', s).strip()


def load(repo, commit):
    tests = {}
    for path in git(repo, 'ls-tree', '--name-only', commit, 'tests/cql/').split():
        if not path.endswith('.xml'):
            continue
        root = ET.fromstring(git(repo, 'show', f'{commit}:{path}').encode())
        stem = path.rsplit('/', 1)[1][:-4]
        for g in root.findall(NS + 'group'):
            for t in g.findall(NS + 'test'):
                e = t.find(NS + 'expression')
                outs = tuple(norm(o.text) for o in t.findall(NS + 'output'))
                inv = None if e is None else e.get('invalid')
                tests[f"{stem}/{g.get('name')}/{t.get('name')}"] = (
                    norm(None if e is None else e.text), None if inv == 'false' else inv, outs)
    return tests


def main(repo, pinned, cutoff, dst):
    old = git(repo, 'rev-list', '-1', f'--before={cutoff}', pinned).strip()
    old_date = git(repo, 'log', '-1', '--format=%cI', old).strip()
    a, b = load(repo, old), load(repo, pinned)
    stable = sorted(k for k, v in b.items() if a.get(k) == v)
    with open(dst, 'w') as f:
        f.write(f'# tests unchanged between cql-tests {old} ({old_date}, last commit before {cutoff})\n')
        f.write(f'# and the pinned commit {pinned}: same id, expression, invalid flag and output\n')
        f.write(f'# {len(stable)} of {len(b)} tests\n')
        for k in stable:
            f.write(k + '\n')
    print(f'{len(stable)}/{len(b)} stable (base {old[:8]} {old_date})', file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:5])
