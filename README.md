# cql-conformance

A cross-engine conformance matrix for the official Clinical Quality Language test suite,
[cqframework/cql-tests](https://github.com/cqframework/cql-tests) (pinned at commit `79139fcc`, 2026-12-09, 2230 tests).
Every engine runs the same expressions in the same one-definition library, with the evaluation time fixed, and every
result is written as a CQL literal and compared with the expected output by the same rules (`COMPARE.md`).

Results page: https://frostbyrne.github.io/cql-conformance/ · Pass rates: [`results/SUMMARY.md`](results/SUMMARY.md) · Reports filed: [`OUTREACH.md`](OUTREACH.md)

## Verified findings (2026-12-10)

Each new finding was reproduced in a standalone CQL library against the engine's latest release and checked against skip lists and
existing issues before filing:

- **Java reference engine 5.8.0**: Decimal results are cut to 8 places with `RoundingMode.FLOOR`, so `Log(1000, 10)` is `2.99999999`
  and `-(2.0/3.0)` differs from `-2.0/3.0` ([clinical_quality_language#2014](https://github.com/cqframework/clinical_quality_language/issues/2014)).
- **cql-execution**: `Median`/`Mode` throw on lists with no non-null elements; out-of-range Integer literals are not checked
  ([cql-execution#430](https://github.com/cqframework/cql-execution/issues/430)).
- **Firely CQL SDK 2.19.0**: `Message` with severity `Error` does not stop evaluation; invalid interval selectors are accepted;
  typed nulls in reference-translator ELM do not compile ([firely-cql-sdk#2070](https://github.com/FirelyTeam/firely-cql-sdk/issues/2070)).
- **octofhir cql-rs**: out-of-range Ceiling/Floor/Truncate, calendar vs UCUM duration comparison, `Round(-0.5)`, overflow
  raised as an error instead of null ([cql-rs#1](https://github.com/octofhir/cql-rs/issues/1)).

Most other divergences already have upstream reports; the ledger is in `results/verify_results.json`.

> This repository was built by an AI agent (Claude, by Anthropic) working for the repository owner. The runners, the
> comparison rules and the analysis are machine-written and may contain mistakes. Every number links back to raw
> per-test output in `results/`; please check a result there before relying on it, and open an issue if a runner
> calls an engine the wrong way.

Pass rates: [`results/SUMMARY.md`](results/SUMMARY.md) · per-test matrix: [`results/matrix.csv`](results/matrix.csv) ·
every non-pass with expected and actual values: [`results/2026-12-10/details.csv`](results/2026-12-10/details.csv)

## Results (2026-12-10, [run 48498051545](https://github.com/Frostbyrne/cql-conformance/actions/runs/48498051545))

Core = the 2201 tests that apply to CQL 1.5 (28 `version="2.0"` tests and 1 retired test are reported separately).
Stable subset = the 1761 core tests unchanged in cql-tests for at least three months. Rules: `COMPARE.md`.

| run | strict | lenient | stable subset | pass / fail / error (core) |
|---|---:|---:|---:|---|
| `firely-cql` (Firely CQL SDK 2.19.0, own translator) | 96.7% | 97.5% | 96.6% | 2129 / 35 / 20 |
| `cqf-java-harness` (org.cqframework 5.8.0) | 95.8% | 96.0% | 97.1% | 2109 / 81 / 7 |
| `cqf-java-exec` (same, other translator options) | 95.8% | 96.0% | 97.1% | 2109 / 81 / 7 |
| `firely-elm` (Firely 2.19.0 on reference ELM) | 93.7% | 94.2% | 94.6% | 2062 / 61 / 66 |
| `octofhir-cql` (0.2.5) | 93.1% | 93.1% | 96.2% | 2049 / 68 / 84 |
| `cql-execution` (3.3.2 on reference ELM) | 90.7% | 91.0% | 91.4% | 1997 / 183 / 14 |

Where the engines part ways (details and every value in `results/2026-12-10/details.csv`):

* **Integer/Long overflow** (the suite expects null): the reference engine wraps around (`Abs(minimum Integer)` =
  `-2147483648`, `MultiplyIntegerOverflow` = `-2`), cql-execution returns out-of-range JavaScript numbers
  (`Abs(minimum Integer)` = `2147483648`), octofhir raises an error; Firely returns null as expected.
* **Calendar durations vs UCUM units** (`Unit Comparison`, 38 tests): octofhir raises `IncompatibleUnits` when a
  calendar word meets a UCUM code (`1 day = 1 'd'`, 30 tests); the reference engine returns null for definite
  conversions (`1 week = 7 days`, `1 second = 1000 milliseconds`; expected true); Firely calls `1 year = 1 'a'` true and
  cql-execution calls it false (the suite expects null: years and months are not definite durations).
* **Uncertainty intervals from durations between imprecise date/times**: the suite expects e.g. `Interval[4, 16]`;
  the reference engine gives `Interval[5, 16]`, Firely a single integer (`16`). Most of these are in the reference
  engine's own skip list.
* **Decimal range and rounding**: `maximum Decimal` is `79228162514264337593543950335.0` in Firely (.NET `decimal`) and
  `100000000000000000000.0` in cql-execution (a float); results are not rounded to 8 places (`PopulationStdDev` =
  `1.4142135623730951` in cql-execution, `1.4142135623731` in Firely); the reference engine accepts decimal literals the
  suite says must be rejected (`10^28` with 8 decimals).
* **Null handling in list and interval operators**: cql-execution returns null for all 28 list
  `properly includes` / `properly included in` element tests; octofhir returns `{}` instead of null for `distinct`/`except`/`intersect`/`flatten` of null;
  an interval with closed null bounds (`Interval[null, null]`, which the suite treats as unbounded)
  makes `overlaps`/`starts`/`ends`/`union` return null in the reference engine and octofhir (expected true/false).
* **Syntax not parsed**: octofhir does not parse ratio literals (`1'cm':2'cm'`), the tuple shorthand `{ x: 1 }`, or
  `~in`/`~contains`; Firely's own translator has no `SplitOnMatches` or `ToChars`; the reference translator rejects
  `null = null` as ambiguous (4 tests).
* **Firely on reference ELM**: the Firely SDK compiles its own ELM better than the reference translator's: on the same
  expressions, 65 libraries from the reference translator fail to compile, 47 of them tests Firely passes from its own ELM (`All operand types should match when using Coalesce`, `Exception
  occurred during expression building`, C# overload ambiguities), so `firely-elm` is 3 points below `firely-cql`.
* **Every engine disagrees with the suite** on 3 tests that no upstream harness flags:
  `Interval(null, 5] meets after Interval[11, null)` (all say false, suite says null), `1 year ~ 365 days` and
  `1 month ~ 30 days` (all say false or raise an error, suite says true).

### Caveats

* cql-execution has one JavaScript number type for Integer, Long and Decimal; its runner takes the type from the ELM
  (as cql-execution's own test server does). Decimal scale is not compared anywhere (CQL equality ignores it).
* The two translator profiles of the reference engine (its own test harness's options, and cql-execution's test
  server's options) gave identical results on every test.
* Quantities are compared by value and unit text without UCUM conversion, so the reference engine's
  `1.0 'cm' * 2.0 'cm'` = `0.00020 'm2'` counts as a failure against `2.0 'cm2'` although CQL `=` would call them equal.
* The JavaScript build of the reference engine (`@cqframework/cql`) is not included: it ships without a UCUM service.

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
