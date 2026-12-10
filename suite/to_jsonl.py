#!/usr/bin/env python3
"""Convert the cql-tests XML files to one JSON Lines case file.

    python3 -I suite/to_jsonl.py suite/xml suite/cases.jsonl

One line per <test>:
  id          "<file stem>/<group name>/<test name>" (unique)
  file, group, name
  expression  the CQL expression text, exactly as in the XML (leading/trailing whitespace stripped)
  invalid     null | "true" | "semantic" | "syntax" | "execution"  (the expression's invalid= attribute; "false" -> null)
  output      the expected output text exactly as in the XML (whitespace stripped), or null when the test has no <output>
  output_type the output's type= attribute (no test uses it at the pinned commit; kept for completeness)
  version, versionTo   the test's own attributes, else the group's, else the suite's
  capabilities         merged suite + group + test <capability> codes (code or code=value)
  notes       the test's <notes>, if any
The script refuses to write if an id repeats, a test has more than one <output>, or a test uses <library>
(none does at the pinned commit; they would need the library runner path, which is not written yet).
"""
import json
import os
import sys
import xml.etree.ElementTree as ET

NS = '{http://hl7.org/fhirpath/tests}'


def caps(el):
    out = []
    for c in el.findall(NS + 'capability'):
        out.append(c.get('code') + ('=' + c.get('value') if c.get('value') else ''))
    return out


def text(el):
    return None if el is None or el.text is None else el.text.strip()


def main(src, dst):
    seen = set()
    rows = []
    for fn in sorted(os.listdir(src)):
        if not fn.endswith('.xml'):
            continue
        root = ET.parse(os.path.join(src, fn)).getroot()
        stem = fn[:-4]
        for g in root.findall(NS + 'group'):
            for t in g.findall(NS + 'test'):
                tid = f"{stem}/{g.get('name')}/{t.get('name')}"
                if tid in seen:
                    sys.exit(f'duplicate id {tid}')
                seen.add(tid)
                if t.find(NS + 'library') is not None:
                    sys.exit(f'{tid}: <library> tests are not supported yet')
                e = t.find(NS + 'expression')
                outs = t.findall(NS + 'output')
                if len(outs) > 1:
                    sys.exit(f'{tid}: more than one <output>')
                inv = e.get('invalid')
                if inv == 'false':
                    inv = None
                rows.append({
                    'id': tid, 'file': stem, 'group': g.get('name'), 'name': t.get('name'),
                    'expression': text(e),
                    'invalid': inv,
                    'output': text(outs[0]) if outs else None,
                    'output_type': outs[0].get('type') if outs else None,
                    'version': t.get('version') or g.get('version') or root.get('version'),
                    'versionTo': t.get('versionTo') or g.get('versionTo') or root.get('versionTo'),
                    'capabilities': sorted(set(caps(root) + caps(g) + caps(t))),
                    'notes': text(t.find(NS + 'notes')),
                })
    with open(dst, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'{len(rows)} cases -> {dst}', file=sys.stderr)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
