# How results are compared

Everything here is implemented in `cqlvalue.py` (reading and comparing values) and `score.py` (statuses and rates).

## What each runner reports

Every runner writes one JSON line per test: `{id, engine, ok, result, error, phase, ms}`.

* `result` (when `ok`) is the engine's value written as a **CQL literal**, by the runner, from the engine's own runtime
  value (not from the engine's `toString`):

  | CQL type | written as | notes |
  |---|---|---|
  | null | `null` | |
  | Boolean, Integer | `true`, `-5` | |
  | Long | `5L` | |
  | Decimal | `2.50`, `0.00000001` | the engine's own digits and scale, never an exponent; a `.0` is added to an integral decimal so it stays a Decimal |
  | String | `'it\'s'` | CQL escapes (`\'`, `\\`, `\n`, `\t`, `\r`, `\f`, `\uXXXX` for other control characters) |
  | Quantity | `1.5 'cm'` | unit as the engine stores it; a missing unit is written `'1'` |
  | Ratio | `1 'g':2 'g'` | |
  | Date | `@2014-01`, `@2014-01-01` | only the components the value has (its precision) |
  | DateTime | `@2014-01-01T10:30:00.000+01:00`, `@2014T+00:00` | only the components it has, then the offset the engine holds (`+HH:MM`); no offset if the engine holds none |
  | Time | `@T10:30` | only the components it has |
  | Interval | `Interval[1, 5)` | the engine's own bounds and closedness |
  | List | `{1, 2}` | |
  | Tuple | `Tuple { a: 1, b: 'x' }` | |
  | Code, Concept | `Code { code: 'x', system: 'y' }` | fields that are null are left out |

  Where the engine has no runtime type for a value, the runner takes it from the compiled library:
  **cql-execution** keeps Integer, Long and Decimal all as JavaScript numbers (Longs as strings), so its runner uses the
  ELM result type of the definition (as cql-execution's own test server does); where that type is `Any` or a choice, an
  integral number is written as an Integer. cql-execution also has no decimal scale, so its decimals are the shortest
  round-trip text of the number. cql-execution returns a DateTime object with no components for `DateTime(null)`; it is
  written `DateTime { }`, which matches nothing (it is not null).
* `ok=false`: `phase` says where it failed: `translate` (the translator reported an error; for cql-execution and
  `firely-elm`, the reference translator that made their ELM), `load` (the ELM could not be read), `compile` (Firely:
  ELM to C# / assembly), `eval`, `timeout` (20 s per test), or `serialize` (the engine returned a value the runner cannot
  write as a literal; this is a runner gap, counted as `runner` in the matrix).

## How a value is compared

The expected output in the suite is CQL literal text too. Both sides are read by the same parser (`cqlvalue.parse`,
which accepts the spacing variants the suite uses: `Interval [ 1, 3 ]`, `{ }`, `1.0'cm'`, `{ id: 5 }` for a tuple, ...)
and compared structurally.

### Strict (the headline rate)

* **Types must match.** Integer, Long and Decimal are different types: `2` does not match `2.0`. Date is not DateTime
  (`@2012-05-10` does not match `@2012-05-10T`).
* **Decimals compare by value**: `1.0` matches `1.00`. CQL's own `=` ignores trailing zeros, and so do both upstream
  harnesses for this suite (the reference engine's test evaluates `(expression) = (expected)` in CQL; cql-tests-runner
  compares JavaScript numbers). Quantities: same value (by the same rule) and same unit; CQL calendar duration words
  are the same unit in singular and plural (`day` = `days`), nothing else is converted.
* **Dates, DateTimes and Times** must have the same precision (same components present) and the same component
  values; a fraction of a second is compared as milliseconds (`.5` = `.500`).
* **DateTime offsets must be equal.** A DateTime in the suite written without an offset means "in the offset of the
  evaluation request" (CQL spec, DateTime literals); every runner evaluates with the offset fixed to `+00:00`, so a
  missing offset on either side is read as `+00:00`. `Z` is `+00:00`.
* **Intervals**: same closedness of each bound, and bounds equal by these rules. `Interval[1, 4)` does not match
  `Interval[1, 3]` in strict.
* **Lists**: same length, same order, elements equal by these rules. CQL lists are ordered; no test asks otherwise.
* **Tuples**: the same element names (in any order), each equal. **Code / Concept**: the same fields, a missing field
  equal to null.
* **null** matches only null. In particular an empty list `{ }` does not match null.

### Lenient (also reported)

Lenient accepts a result that strict rejects if the only differences are among these (each is named in `details.csv`):

* `numeric-type` — numerically equal values of different numeric types (`2` for `2.0`, `5` for `5L`);
* `same-instant-other-offset` — a DateTime (hour precision or finer) that is the same instant written with another
  offset (`@2014-01-01T09:00+01:00` for `@2014-01-01T08:00Z`);
* `interval-open-closed-form` — an Integer or Long interval written with open instead of closed bounds
  (`Interval[1, 4)` for `Interval[1, 3]`); CQL equality treats these as equal;
* `null-for-empty-list` — null where the suite expects `{ }` (the reference engine's own harness turns an expected
  `{ }` into `not exists (expression)`, which is also true for null);
* `ucum-calendar-unit` — a UCUM code where the suite has a definite calendar duration or the reverse (`'d'` for
  `days`; not years or months, which CQL does not equate with `'a'` / `'mo'`).

## Errors and invalid tests

* A test with `invalid="true"` or `invalid="semantic"` passes if the engine reports *any* error, in any phase (a
  translator error or an evaluation error). Most engines here have no separate static check visible to a runner, and
  the reference engine's own harness does not require a specific phase either.
* A test without `invalid` where the engine reports an error is `error` (not `fail`) in the matrix.

## Which tests count

* **Core** (the headline rates): tests that apply to CQL 1.5, the version every engine here implements. Left out: the
  28 tests marked `version="2.0"` (reported in their own column) and 1 test retired before 1.5 (`versionTo="1.3"`).
  The tests with `versionTo="1.5.3"` are kept (they apply to 1.5).
* **Stable subset**: core tests unchanged in cql-tests since 2026-09-08 (`suite/stable.txt`). About a fifth of the suite
  was added or changed in the last three months, much of it together with engine fixes; an engine released before a
  change has had no chance to follow it.
* `suite/disputed.tsv` lists the tests that an upstream harness skips and why; they are scored like every other test,
  and SUMMARY.md counts how many of an engine's non-passes fall on tests an upstream harness calls wrong or doubtful.

## Environment

* `TZ=UTC` for every runner; the evaluation date/time ("now") is `2026-01-01T12:00:00.000+00:00` for every engine
  (Java: `evaluationDateTime`; cql-execution: `executionDateTime` with offset 0; Firely: `FhirCqlContext` `now`;
  octofhir: `EvaluationContext::with_timestamp`). No test compares against a fixed "now", but DateTime literals without
  an offset take the offset of the evaluation request, so it is fixed.
* Each expression is wrapped the same way for every engine:
  `library CqlTest version '1.0.0'` / `context Unfiltered` / `define "Test":` / the expression (Firely: the library name is
  `T0001`, ... because one compilation holds a batch of libraries).
