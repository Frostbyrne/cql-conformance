#!/usr/bin/env python3
"""Score runner outputs against the expected outputs of cql-tests.

    python3 -I score.py <raw dir with <engine>.jsonl files> <out dir>

Reads suite/cases.jsonl, suite/stable.txt, suite/disputed.tsv and every <raw dir>/*.jsonl except elm-*.jsonl.
Writes to <out dir>:
  scores.json   the numbers behind SUMMARY.md
  matrix.csv    one row per test, one column per engine: pass | lenient | fail | error | runner | -
  details.csv   one row per (engine, test) that is not a strict pass
  SUMMARY.md    pass rates, per-file and per-group tables, divergence clusters
Comparison rules: COMPARE.md (implemented in cqlvalue.py).
"""
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cqlvalue as C  # noqa: E402

HEADLINE_VERSION = (1, 5)  # every engine here implements CQL 1.5.x


def vtuple(s):
    return tuple(int(x) for x in s.split('.')) if s else None


def applicable(c):
    """'core' (applies to CQL 1.5), 'v2' (introduced in CQL 2.0), or 'retired' (versionTo before 1.5)."""
    v, vt = vtuple(c['version']), vtuple(c['versionTo'])
    if vt is not None and vt[:2] < HEADLINE_VERSION:
        return 'retired'
    if v is not None and v[:2] > HEADLINE_VERSION:
        return 'v2'
    return 'core'


def load_cases():
    cases = [json.loads(l) for l in open(os.path.join(HERE, 'suite/cases.jsonl'), encoding='utf-8') if l.strip()]
    stable = {l.strip() for l in open(os.path.join(HERE, 'suite/stable.txt')) if l.strip() and not l.startswith('#')}
    disputed = collections.defaultdict(set)
    with open(os.path.join(HERE, 'suite/disputed.tsv'), encoding='utf-8') as f:
        for l in f:
            if l.startswith('#') or l.startswith('id\t') or not l.strip():
                continue
            i, kind = l.split('\t')[:2]
            disputed[i].add(kind)
    return cases, stable, disputed


def classify(c, r):
    """-> (status, note, actual_render). status: pass | lenient | fail | error | runner."""
    if r is None:
        return '-', 'not run', ''
    if c['invalid']:
        if r['ok']:
            return 'fail', 'expected an error (invalid=%s), got a value' % c['invalid'], r['result']
        if r['phase'] == 'serialize':
            return 'pass', 'error expected; the engine returned a value the runner could not write', ''
        return 'pass', 'error expected; engine error in phase %s' % r['phase'], ''
    if not r['ok']:
        if r['phase'] == 'serialize':
            return 'runner', r['error'], ''
        return 'error', '%s: %s' % (r['phase'], r['error']), ''
    exp = C.parse(c['output'])
    try:
        act = C.parse(r['result'])
    except C.ParseError as e:
        return 'runner', 'runner wrote an unreadable literal: %s' % e, r['result']
    if C.equal(exp, act):
        return 'pass', '', C.render(act)
    notes = set()
    if C.equal(exp, act, lenient=True, notes=notes):
        return 'lenient', ','.join(sorted(notes)), C.render(act)
    return 'fail', '', C.render(act)


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def main(raw, out):
    os.makedirs(out, exist_ok=True)
    cases, stable, disputed = load_cases()
    runs = {}
    for fn in sorted(os.listdir(raw)):
        if not fn.endswith('.jsonl') or fn.startswith('elm-'):
            continue
        rows = {}
        for l in open(os.path.join(raw, fn), encoding='utf-8'):
            if l.strip():
                r = json.loads(l)
                rows[r['id']] = r
        runs[fn[:-6]] = rows
    engines = sorted(runs)
    versions = {}
    for fn in sorted(os.listdir(raw)):
        if fn.startswith('versions-') and fn.endswith('.json'):
            versions.update(json.load(open(os.path.join(raw, fn))))

    status = {}
    details = []
    for c in cases:
        for e in engines:
            st, note, act = classify(c, runs[e].get(c['id']))
            status[(c['id'], e)] = st
            if st != 'pass':
                details.append({
                    'engine': e, 'id': c['id'], 'status': st, 'applies': applicable(c),
                    'stable': c['id'] in stable, 'disputed': ';'.join(sorted(disputed.get(c['id'], ()))),
                    'expression': c['expression'], 'expected': c['output'] if not c['invalid'] else 'error (invalid=%s)' % c['invalid'],
                    'actual': act, 'note': note,
                })

    scores = {'engines': {}, 'suite': {}}
    core = [c for c in cases if applicable(c) == 'core']
    v2 = [c for c in cases if applicable(c) == 'v2']
    core_stable = [c for c in core if c['id'] in stable]
    scores['suite'] = {'tests': len(cases), 'core': len(core), 'v2': len(v2), 'retired': len(cases) - len(core) - len(v2),
                       'stable_core': len(core_stable)}
    for e in engines:
        cnt = collections.Counter(status[(c['id'], e)] for c in core)
        strict = cnt['pass']
        scores['engines'][e] = {
            'version': versions.get(e),
            'core': dict(cnt),
            'strict': pct(strict, len(core)),
            'lenient': pct(strict + cnt['lenient'], len(core)),
            'stable': pct(sum(status[(c['id'], e)] == 'pass' for c in core_stable), len(core_stable)),
            'v2_pass': sum(status[(c['id'], e)] == 'pass' for c in v2),
            'disputed_nonpass': sum(1 for c in core if status[(c['id'], e)] != 'pass' and 'disputed-expected' in disputed.get(c['id'], ())),
        }

    with open(os.path.join(out, 'scores.json'), 'w') as f:
        json.dump(scores, f, indent=1, sort_keys=True)
    with open(os.path.join(out, 'matrix.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'applies', 'stable'] + engines)
        for c in cases:
            w.writerow([c['id'], applicable(c), int(c['id'] in stable)] + [status[(c['id'], e)] for e in engines])
    with open(os.path.join(out, 'details.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(details[0].keys()) if details else ['engine'])
        w.writeheader()
        for d in details:
            w.writerow(d)
    with open(os.path.join(out, 'SUMMARY.md'), 'w') as f:
        f.write(summary(cases, engines, status, scores, stable, disputed, runs))
    print(json.dumps({e: {k: scores['engines'][e][k] for k in ('strict', 'lenient', 'stable')} for e in engines}, indent=1))


def summary(cases, engines, status, scores, stable, disputed, runs):
    s = scores['suite']
    L = []
    L.append('# CQL conformance: summary\n')
    L.append('Generated by `score.py` from the raw runner output. Comparison rules: `COMPARE.md`.\n')
    L.append('## Pass rates\n')
    L.append(f"Core = the {s['core']} tests that apply to CQL 1.5 (all {s['tests']} tests minus {s['v2']} tests marked "
             f"`version=\"2.0\"` and {s['retired']} retired before 1.5). *Strict*: the value equals the expected value "
             "with its type (Integer, Long and Decimal are different types; decimals compare by value, so trailing zeros "
             "do not matter; dates and times must have the same precision and offset). *Lenient* also accepts the "
             "differences listed in COMPARE.md (numeric type only, same instant written with another offset, an "
             "Integer interval written with open instead of closed bounds, null for an empty list, a UCUM code for a "
             "calendar unit). A test that expects an error passes on any engine error. *Stable subset*: the "
             f"{s['stable_core']} core tests unchanged in cql-tests for at least 3 months (`suite/stable.txt`).\n")
    L.append('| engine | version | pass | lenient-only | fail | error | runner | strict | lenient | stable subset | CQL 2.0 tests passed | non-passes on disputed tests |')
    L.append('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for e in engines:
        x = scores['engines'][e]
        c = x['core']
        L.append(f"| {e} | {x['version'] or ''} | {c.get('pass', 0)} | {c.get('lenient', 0)} | {c.get('fail', 0)} | "
                 f"{c.get('error', 0)} | {c.get('runner', 0)} | {x['strict']}% | {x['lenient']}% | {x['stable']}% | "
                 f"{x['v2_pass']}/{s['v2']} | {x['disputed_nonpass']} |")
    L.append('')
    L.append('*runner*: the engine returned a value the runner could not write as a CQL literal (counted as not passing).')
    L.append('*non-passes on disputed tests*: core tests this engine does not pass whose expected output an upstream '
             'harness calls wrong or doubtful (`suite/disputed.tsv`, kind `disputed-expected`).\n')

    # per file
    L.append('## Per file (core tests, strict passes)\n')
    L.append('| file | tests | ' + ' | '.join(engines) + ' |')
    L.append('|---|---:|' + '---:|' * len(engines))
    byfile = collections.OrderedDict()
    for c in cases:
        if applicable(c) == 'core':
            byfile.setdefault(c['file'], []).append(c)
    for fn, cs in byfile.items():
        L.append(f'| {fn} | {len(cs)} | ' + ' | '.join(
            str(sum(status[(c["id"], e)] == "pass" for c in cs)) for e in engines) + ' |')
    L.append('')

    # groups where some engine fails a lot
    L.append('## Groups with failures (core tests; strict passes / tests)\n')
    L.append('| group | tests | ' + ' | '.join(engines) + ' |')
    L.append('|---|---:|' + '---|' * len(engines))
    bygroup = collections.OrderedDict()
    for c in cases:
        if applicable(c) == 'core':
            bygroup.setdefault(c['file'] + '/' + c['group'], []).append(c)
    for g, cs in bygroup.items():
        p = [sum(status[(c['id'], e)] == 'pass' for c in cs) for e in engines]
        if min(p) < len(cs):
            L.append(f'| {g} | {len(cs)} | ' + ' | '.join(str(x) for x in p) + ' |')
    L.append('')

    # tests no engine passes
    L.append('## Core tests that no engine passes\n')
    L.append('Candidates for a wrong expected output (or a feature no engine has). The value each engine returned is in '
             '`details.csv`.\n')
    L.append('| test | expected | disputed upstream |')
    L.append('|---|---|---|')
    for c in cases:
        if applicable(c) == 'core' and engines and all(status[(c['id'], e)] != 'pass' for e in engines):
            exp = c['output'] if not c['invalid'] else 'error'
            exp = ' '.join((exp or '').split())
            L.append(f"| `{c['id']}` | `{exp[:80]}` | {', '.join(sorted(disputed.get(c['id'], ()))) or ''} |")
    L.append('')
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
