# Third-party material

## suite/xml/, suite/testSchema.xsd (verbatim copies)

The official CQL test suite, copied unchanged from [cqframework/cql-tests](https://github.com/cqframework/cql-tests)
at commit `79139fcc69e16dc4e8a4546e608889f4fee61961` (2026-12-09). Licensed under the Apache License 2.0
(`suite/LICENSE-cql-tests`, copied from the same commit). Files and SHA-256 sums: `suite/SOURCES.md`, `suite/SHA256SUMS`.

## suite/cases.jsonl, suite/stable.txt (derived)

The tests above converted to JSON Lines (`suite/to_jsonl.py`) and the list of tests unchanged for three months
(`suite/make_stable.py`); derived works of the test files, same licence.

## suite/disputed.tsv (derived)

Test ids and skip reasons taken from cqframework/cql-tests-runner (`conf/cql-execution-local.json`, Apache-2.0) and
cqframework/clinical_quality_language (`engine-fhir/src/jvmTest/kotlin/org/hl7/fhirpath/CQLOperationsR4Test.kt`,
Apache-2.0).

## Engines

No engine code is vendored. Runners install the engines from their public registries at the pinned versions given in
each runner's manifest (Maven Central, npm, NuGet, crates.io), under the engines' own licences: org.cqframework
(Apache-2.0), cql-execution (Apache-2.0), Firely CQL SDK (BSD-3-Clause), octofhir-cql (MIT OR Apache-2.0).
