# Sources of the test suite

All files under `suite/xml/`, plus `suite/testSchema.xsd` and `suite/LICENSE-cql-tests`, are verbatim copies from
[cqframework/cql-tests](https://github.com/cqframework/cql-tests), commit `79139fcc69e16dc4e8a4546e608889f4fee61961`
(committed 2026-12-09T09:59:20-05:00; the latest commit on `main` when fetched on 2026-12-10), from
`https://github.com/cqframework/cql-tests/tree/79139fcc69e16dc4e8a4546e608889f4fee61961/tests` (`tests/cql/*.xml`,
`tests/testSchema.xsd`) and `LICENSE` (renamed `LICENSE-cql-tests` here).

Licence: Apache-2.0 (`suite/LICENSE-cql-tests`, from the same commit).

Derived files (made by the scripts next to them, from the files above):

* `cases.jsonl` — `python3 -I suite/to_jsonl.py suite/xml suite/cases.jsonl`: one line per test (2230 tests; all are
  single-expression tests at this commit, none uses `<library>`).
* `stable.txt` — `python3 -I suite/make_stable.py <clone of cql-tests> 79139fcc69e16dc4e8a4546e608889f4fee61961 2026-09-10 suite/stable.txt`:
  the tests whose id, expression, invalid flag and output (whitespace collapsed) are the same at the last commit before
  2026-09-10 (`ab88b9ddcfdc683323aa4d477fa3c599f674a792`, 2026-09-08) as at the pinned commit: 1772 of 2230.
* `disputed.tsv` — the tests that two upstream harnesses for this suite skip, with their reasons (see the file's header):
  cql-tests-runner's skip list for cql-execution (commit `3698c3433bfd228d9a8966e71bef6b33dd0a75b4`) and the SKIP set of
  the reference engine's own test of this suite (clinical_quality_language v5.8.0, `CQLOperationsR4Test.kt`). Used only
  to label results; no test is removed because of it.

SHA-256 of every copied file (also in `SHA256SUMS`):

| path | bytes | sha256 |
|---|---:|---|
| `LICENSE-cql-tests` | 11357 | `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4` |
| `testSchema.xsd` | 14506 | `de25159428d2992ee8fe5d6fddfd6545f054a907176975646faaccbb4627ae72` |
| `xml/CqlAggregateFunctionsTest.xml` | 17843 | `cb2b83f479646a75ff104c45b8759cd2a3d899e34cc368103b1219cef6ba0fbd` |
| `xml/CqlAggregateTest.xml` | 4886 | `1dd6e6dab8b7a2af57b150b5ed67d5c4d00348c878bdb4c1ca6c83da28c0e11c` |
| `xml/CqlArithmeticFunctionsTest.xml` | 43815 | `f7724cfda3617b32ddec129d2c8e01fb684ccebadc570e3f4cad5f3ec515119d` |
| `xml/CqlComparisonOperatorsTest.xml` | 55341 | `a43778624050f091bf741e35b7b14d9c07ad34e97149faa7a8ec75aed1596486` |
| `xml/CqlConditionalOperatorsTest.xml` | 4888 | `74d4a9871814abdd399999908e61ce58576df312641af0f9d44c6258b5b36280` |
| `xml/CqlDateTimeOperatorsTest.xml` | 92045 | `91e7942afbb922a32226f9f8325aafdd1027875598305f9d3ce4325808592c7b` |
| `xml/CqlErrorsAndMessagingOperatorsTest.xml` | 2669 | `db760896260dd92705dc80306ebf1999cc67c150b22c4fe16fc4da56ce2fb57f` |
| `xml/CqlIntervalOperatorsTest.xml` | 106039 | `ce890b46c23cdb0f9b7b2c6b4b3382689423de478060fe378770c43610f97b54` |
| `xml/CqlListOperatorsTest.xml` | 73543 | `138cabb73d16b262667e81d4cc402609da68e075ce157a1ea131892fca3c0c69` |
| `xml/CqlLogicalOperatorsTest.xml` | 7241 | `482569d92b883b042abed47c6c232c9d9344738c8292b06f4dfb43eef53e2b07` |
| `xml/CqlNullologicalOperatorsTest.xml` | 9410 | `a79b07eb49b587e126619494d38683548a26319a5cf026cd6d40403c6e2f0e19` |
| `xml/CqlQueryTests.xml` | 7328 | `954e14106ee822a0a4c75a381da996b725acadbaf8403a0e3895839178522459` |
| `xml/CqlStringOperatorsTest.xml` | 25262 | `f6fc4a4040b640667ebcc0d41b082493cd86ae7ba3df56065c4c8c538e5d1831` |
| `xml/CqlTypeOperatorsTest.xml` | 18269 | `ffb1f8a725e1b6feb79fba8411216cf1a7528402c31e48a23a868122142a2b3f` |
| `xml/CqlTypesTest.xml` | 13044 | `dca94f8428c43a5aaa5fbccd1e6aef12394450b539d6938a76d7c3512e72c060` |
| `xml/ValueLiteralsAndSelectors.xml` | 18897 | `35237eaacf52b239277527c60b544d3613cec2b06369f78e3c8449f48d870256` |
