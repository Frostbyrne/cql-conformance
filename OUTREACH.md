# Outreach

Policy: report only divergences that an independent verifier reproduced in a standalone CQL library against the latest release.
Before filing, deduplicate against each engine's skip lists, the cql-tests issues and PRs, and the engine's own issues and PRs (this area
is heavily crowded). Check the venue's AI-contribution policy, file at most one issue per project, and disclose AI authorship. Disputed
tests and spec gray areas are documented on the results page, not filed as bugs.

## Filed (2026-12-10)

| Project | Issue | Covers |
|---|---|---|
| Java reference engine (cqframework/clinical_quality_language) | https://github.com/cqframework/clinical_quality_language/issues/2014 | Decimal results cut to 8 places with RoundingMode.FLOOR: Log(1000, 10) = 2.99999999, sign-dependent division and averages |
| cql-execution | https://github.com/cqframework/cql-execution/issues/430 | Median/Mode throw on lists with no non-null elements; Integer literals out of range not checked |
| Firely CQL SDK | https://github.com/FirelyTeam/firely-cql-sdk/issues/2070 | **CONFIRMED by maintainers; split into #2098 (PR #2097), #2099 and #2090 (PR #2093).** Message with severity Error does not stop evaluation; invalid interval selectors accepted; typed nulls in reference ELM do not compile |
| octofhir cql-rs | https://github.com/octofhir/cql-rs/issues/1 | Out-of-range Ceiling/Floor/Truncate, calendar vs UCUM duration comparison, Round(-0.5), overflow raised as error |

## Not filed

- cql-tests: the three tests that every engine fails are already disputed upstream or allowed by the spec (TestMeetsAfterNull: #181 / PR #188; TestYearEquivalentDays, TestMonthEquivalentDays: #51).
- Most other divergences already have upstream reports: Java overflow #1912, calendar-vs-UCUM units #1763, Interval[null,null] #1850, and cql-execution's 3.3.2 gaps, which are fixed in 4.0.0-beta.1. The ledger is in `results/verify_results.json`.
| 2026-12-10 | octofhir/cql-rs#1 FIXED: all four issues in octofhir-cql 0.2.6 (Ceiling/Floor/Truncate overflow gives null; calendar vs UCUM durations; Round; overflow handling); closed | fixed upstream |

## Status log

| Date | Thread | Status |
|---|---|---|
| 2026-12-12 | FirelyTeam/firely-cql-sdk#2070 | Closed in favour of per-item issues; all three items confirmed on develop. #2098 + PR #2097 (Message Error); #2099 (invalid intervals: deferred until NCQA fixes HEDIS 2026.2.0 test decks that contain inverted coverage periods); #2090 + PR #2093 (typed nulls), #2094 (overloaded functions). **Correction from the maintainer:** `true or null`, `true xor null`, `true implies null` and `not null` compile correctly; `or`/`xor`/`implies` fail only when both operands are null. Our report overstated that part. |
