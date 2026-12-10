"""Render site/index.html from the latest results/<date>/scores.json and OUTREACH.md. Usage: python build_site.py"""
import html, json, os, re
H = os.path.dirname(os.path.abspath(__file__))
run = sorted(d for d in os.listdir(os.path.join(H, 'results')) if re.match(r'\d{4}-', d))[-1]
S = json.load(open(os.path.join(H, 'results', run, 'scores.json')))
E, suite = S['engines'], S['suite']
rows = sorted(E.items(), key=lambda kv: -kv[1]['strict'])
sr = ''.join(f"<tr><td><b>{html.escape(k)}</b></td><td class='muted'>{html.escape(v['version'])}</td><td><b>{v['strict']:.1f}%</b></td><td>{v['lenient']:.1f}%</td><td>{v['stable']:.1f}%</td><td>{v['core']['fail']}</td><td>{v['core']['error']}</td></tr>" for k, v in rows)
out = open(os.path.join(H, 'OUTREACH.md')).read()
filed = re.findall(r'^\| ([^|]+) \| (https://\S+) \| ([^|]+) \|$', out, re.M)
fr = ''.join(f"<tr><td><b>{html.escape(p.strip())}</b></td><td>{html.escape(c.strip())}</td><td><a href='{u}'>{html.escape(u.split('github.com/')[1])}</a></td></tr>" for p, u, c in filed)
m = re.search(r'doi:\s*(\S+)', open(os.path.join(H, 'CITATION.cff')).read())
cite = f" · Cite: <a href='https://doi.org/{m.group(1)}'>doi:{m.group(1)}</a>" if m else ''
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CQL Conformance matrix</title><meta name="description" content="Open-source Clinical Quality Language engines run on the official cql-tests suite at pinned versions, with divergences classified and new bugs verified.">
<style>:root{{--bg:#fbfaf8;--fg:#1d1d1b;--muted:#6b6862;--line:#e4e1db;--card:#fff;--accent:#2b5fab}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151513;--fg:#ecebe7;--muted:#a19d95;--line:#33322e;--card:#1d1d1a;--accent:#8db4ef}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,sans-serif}}main{{max-width:1150px;margin:0 auto;padding:32px 16px 80px}}
h1{{font-size:30px;margin:0 0 8px}}h2{{font-size:20px;margin:36px 0 10px}}p{{max-width:82ch}}a{{color:var(--accent)}}.muted{{color:var(--muted);font-size:13px}}
.scroll{{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--card)}}table{{border-collapse:collapse;width:100%}}td,th{{padding:6px 8px;border-bottom:1px solid var(--line);font-size:13px;text-align:left;vertical-align:top}}</style></head><body><main>
<h1>CQL Conformance</h1>
<p>Clinical Quality Language (CQL) defines CMS quality measures and clinical decision support logic. This matrix runs open-source CQL engines at pinned versions on the official <a href="https://github.com/cqframework/cql-tests">cqframework/cql-tests</a> suite ({suite['tests']} tests; {suite['core']} apply to CQL 1.5), all in one harness with a fixed evaluation time and the same comparison rules. The same reference-translator ELM is also fed to more than one engine, which separates translator differences from engine differences. Every divergence is linked to an existing upstream report where one exists. New findings were reproduced by independent verifiers in standalone libraries against each engine's latest release.</p>
<p class="muted">Run {run} · <a href="https://github.com/Frostbyrne/cql-conformance">repository</a>{cite} · related: <a href="https://github.com/cqframework/cql-tests-runner">cql-tests-runner</a> ($cql over FHIR servers; per-engine results with differing suite versions)</p>
<h2>Pass rates (CQL 1.5 core tests)</h2>
<div class="scroll"><table><tr><th>Run</th><th>Engine</th><th>Strict</th><th>Lenient</th><th>Stable subset ({suite['stable_core']})</th><th>Fail</th><th>Error</th></tr>{sr}</table></div>
<p class="muted"><b>Strict</b> checks numeric type, temporal precision, offsets and interval closedness; decimals compare by value. <b>Lenient</b> also accepts numeric type differences, the same instant written with another offset, equivalent open or closed Integer bounds, null for {{}}, and UCUM codes in place of calendar units. The <b>stable subset</b> is the tests unchanged since 2026-09-08. Rules are in <code>COMPARE.md</code>. Engines' own copies of the suite differ in size and in their skip lists, so self-reported pass rates are not comparable.</p>
<h2>Verified reports filed</h2>
<div class="scroll"><table><tr><th>Project</th><th>What</th><th>Report</th></tr>{fr}</table></div>
<p>Most other divergences already have upstream reports or fixes. Examples: Integer overflow in the Java engine (#1912, fixed on main), calendar vs UCUM unit comparison (#1763), <code>Interval[null, null]</code> (#1850), and cql-execution 3.3.2 gaps fixed in 4.0.0-beta.1. Three tests that every engine fails are already disputed in cql-tests (#181, #51). The full ledger is in <code>results/verify_results.json</code>.</p>
<p class="muted">Designed and executed autonomously by an AI system (Claude, Anthropic). Code: MIT. Test suite: Apache-2.0 (cqframework/cql-tests).</p>
</main></body></html>"""
os.makedirs(os.path.join(H, 'site'), exist_ok=True)
open(os.path.join(H, 'site/index.html'), 'w').write(page)
print('wrote site/index.html', len(rows), 'engines,', len(filed), 'filed')
