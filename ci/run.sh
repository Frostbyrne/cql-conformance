#!/usr/bin/env bash
# Run one toolchain's runners on the suite: bash ci/run.sh <java|node|dotnet|rust>
# Output: out/<engine>.jsonl (one line per case), out/versions-<toolchain>.json ({engine: version text}),
# and for java also out/elm-exec.jsonl (the ELM the node and dotnet runners evaluate; they expect it in elm/).
set -uo pipefail
cd "$(dirname "$0")/.."
export REPO_ROOT="$PWD" TZ=UTC CASE_TIMEOUT=20
mkdir -p out
CASES=suite/cases.jsonl
tc="$1"
run() {  # run <name> <command...>: a crash of one runner does not stop the others
  local name="$1"; shift
  echo "::group::$name"
  local t0=$SECONDS
  timeout 1200 "$@" 2> "out/$name.stderr.txt"
  echo "exit $? after $((SECONDS - t0)) s; $(wc -l < "out/$name.jsonl" 2>/dev/null || echo 0) lines"
  tail -5 "out/$name.stderr.txt"
  echo "::endgroup::"
}
MVN="mvn -q -B -s $REPO_ROOT/ci/maven-settings.xml -Daether.connector.http.retryHandler.count=6 -Daether.connector.http.retryHandler.interval=15000 -Daether.connector.http.retryHandler.serviceUnavailable=429,503"
case "$tc" in
  java)
    (cd runners/cqf-java && $MVN package dependency:build-classpath -Dmdep.outputFile=cp.txt -DskipTests) || echo "BUILD FAILED cqf-java"
    (cd runners/cqf-java && $MVN dependency:list -DoutputFile=../../out/deps-java.txt) || true
    CP="runners/cqf-java/target/classes:$(cat runners/cqf-java/cp.txt)"
    echo "::group::cqf-java (harness + exec profiles)"
    t0=$SECONDS
    timeout 1300 java -Xss16m -Xmx4g -Duser.timezone=UTC -cp "$CP" RunnerKt "$CASES" out 2> out/cqf-java.stderr.txt
    echo "exit $? after $((SECONDS - t0)) s"; wc -l out/*.jsonl; tail -5 out/cqf-java.stderr.txt
    echo "::endgroup::"
    v=$(grep -o 'org.cqframework:engine-jvm:jar:[^:]*' out/deps-java.txt | head -1 | awk -F: '{print $4}')
    printf '{"cqf-java-harness": "org.cqframework engine + cql-to-elm %s", "cqf-java-exec": "org.cqframework engine + cql-to-elm %s"}\n' "$v" "$v" > out/versions-java.json
    ;;
  node)
    (cd runners/cql-execution && npm ci --no-audit --no-fund) || echo "INSTALL FAILED cql-execution"
    run cql-execution node runners/cql-execution/run.mjs "$CASES" elm/elm-exec.jsonl out/cql-execution.jsonl
    v=$(node -p "require('./runners/cql-execution/node_modules/cql-execution/package.json').version")
    printf '{"cql-execution": "cql-execution %s (ELM: org.cqframework cql-to-elm, exec profile)"}\n' "$v" > out/versions-node.json
    ;;
  dotnet)
    (cd runners/firely && dotnet build -c Release -o bin -nologo -v q) || echo "BUILD FAILED firely"
    (cd runners/firely && dotnet list package --include-transitive) > out/deps-dotnet.txt 2>&1 || true
    run firely-cql dotnet runners/firely/bin/firely-runner.dll cql "$CASES" out/firely-cql.jsonl
    run firely-elm dotnet runners/firely/bin/firely-runner.dll elm "$CASES" elm/elm-exec.jsonl out/firely-elm.jsonl
    v=$(grep -oE 'Hl7\.Cql\.Invocation +[0-9.]+ +[0-9.]+' out/deps-dotnet.txt | head -1 | awk '{print $3}')
    printf '{"firely-cql": "Firely CQL SDK (Hl7.Cql.*) %s, own translator", "firely-elm": "Firely CQL SDK (Hl7.Cql.*) %s on ELM from org.cqframework cql-to-elm (exec profile)"}\n' "$v" "$v" > out/versions-dotnet.json
    ;;
  rust)
    (cd runners/octofhir && cargo build --release --locked) || echo "BUILD FAILED octofhir"
    run octofhir-cql runners/octofhir/target/release/octofhir-runner "$CASES" out/octofhir-cql.jsonl
    v=$(grep -A1 'name = "octofhir-cql"' runners/octofhir/Cargo.lock | grep -o '"[0-9.]*"' | tr -d '"')
    printf '{"octofhir-cql": "octofhir-cql %s"}\n' "$v" > out/versions-rust.json
    ;;
  *) echo "unknown toolchain $tc"; exit 2 ;;
esac
