# cql-conformance

**Work in progress.** A cross-engine conformance matrix for the official Clinical Quality Language test suite,
[cqframework/cql-tests](https://github.com/cqframework/cql-tests) (pinned at commit `79139fcc`, 2026-12-09, 2230 tests).
Every engine runs the same expressions in the same one-definition library, with the evaluation time fixed, and every
result is written as a CQL literal and compared with the expected output by the same rules (`COMPARE.md`).

> This repository was built by an AI agent (Claude, by Anthropic) working for the repository owner. The runners, the
> comparison rules and the analysis are machine-written and may contain mistakes. Every number links back to raw
> per-test output in `results/`; please check a result there before relying on it, and open an issue if a runner
> calls an engine the wrong way.

Pass rates: [`results/SUMMARY.md`](results/SUMMARY.md)

## Engines

| run | engine | version | translator |
|---|---|---|---|
| `cqf-java-harness` | reference CQL engine, org.cqframework (Kotlin/JVM) | 5.8.0 | org.cqframework cql-to-elm 5.8.0, options of the engine's own spec-test harness |
| `cqf-java-exec` | same engine | 5.8.0 | same translator, options of cql-execution's test server |
| `cql-execution` | cql-execution (JavaScript) | 3.3.2 | ELM of `cqf-java-exec` (cql-execution evaluates ELM only) |
| `firely-cql` | Firely CQL SDK (.NET; ELM compiled to C#) | 2.19.0 | the SDK's own CQL-to-ELM translator |
| `firely-elm` | Firely CQL SDK | 2.19.0 | ELM of `cqf-java-exec` |
| `octofhir-cql` | octofhir-cql (Rust) | 0.2.5 | its own translator |

All versions were the latest releases on 2026-12-10. How each runner calls its engine is described in the header of
the runner's source file.

## How it works

* `suite/` — the suite, copied verbatim (`SOURCES.md`), converted to `cases.jsonl` by `to_jsonl.py`; `stable.txt` is
  the subset unchanged for three months; `disputed.tsv` labels tests that upstream harnesses skip.
* `runners/` — one runner per engine. Contract: read `suite/cases.jsonl`, write one JSON line per case:
  `{id, engine, ok, result, error, phase, ms}`, where `result` is the value as a CQL literal (`COMPARE.md`) and
  `phase` says where an error happened (`translate`, `compile`, `eval`, `serialize`, `timeout`).
* `.github/workflows/run.yml` — builds and runs everything on GitHub Actions (nothing heavy is built locally).
* `score.py` + `cqlvalue.py` — parse expected outputs and results, compare, and write `results/<date>/`
  (`scores.json`, `matrix.csv`, `details.csv`, `SUMMARY.md`).

## Prior art

The CQL community runs this suite with [cqframework/cql-tests-runner](https://github.com/cqframework/cql-tests-runner),
which sends each expression to a FHIR server's `$cql` operation and publishes one engine's results at
cql-tests-results.quality.hl7.org. This repository differs in running the engines' libraries directly (no server), at
pinned released versions, several engines side by side, with a stricter value comparison (types, temporal precision,
offsets and interval bounds are checked).

## Licence

MIT for the code in this repository; the suite files are Apache-2.0 (`THIRD_PARTY.md`).
