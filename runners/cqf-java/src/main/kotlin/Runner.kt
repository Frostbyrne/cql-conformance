// Runner for the reference CQL-to-ELM translator and CQL engine (org.cqframework, Kotlin/JVM).
//
//   java -cp ... RunnerKt <cases.jsonl> <out dir>
//
// For every case the expression is wrapped in a one-definition library (LIBRARY below), translated, and the
// definition "Test" is evaluated. Two translator profiles are run, each a published harness's settings:
//   harness: the options of the engine's own spec-test harness for this suite (engine-fhir TranslatorHelper.kt,
//            v5.8.0): defaultOptions() minus DisableListDemotion/DisableListPromotion, plus EnableDateRangeOptimization
//            and EnableResultTypes; engine option EnableTypeChecking (as there).
//   exec:    the options cql-execution's own test server uses to make ELM for this suite (test-server/src/translate/
//            translation-module.ts, cql-execution v3.3.2): defaultOptions() minus EnableAnnotations/EnableLocators,
//            plus EnableResultTypes, validateUnits=false. The ELM of this profile is written to elm-exec.jsonl and is
//            what the cql-execution and Firely (ELM) runners evaluate, so all three run the same ELM.
// Output lines: {id, engine, ok, result, error, phase, ms}; result is the value as a CQL literal (COMPARE.md),
// phase is "translate" (translator errors), "eval", "serialize" (a value this runner cannot write) or "timeout".
// The evaluation date/time is fixed (EVAL_TIME) and the JVM runs with TZ=UTC.

import java.io.File
import java.math.BigDecimal
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.cqframework.cql.cql2elm.CqlCompilerException
import org.cqframework.cql.cql2elm.CqlCompilerOptions
import org.cqframework.cql.cql2elm.CqlTranslator
import org.cqframework.cql.cql2elm.LibraryManager
import org.cqframework.cql.cql2elm.ModelManager
import org.cqframework.cql.cql2elm.StringLibrarySourceProvider
import org.hl7.elm.r1.VersionedIdentifier
import org.opencds.cqf.cql.engine.execution.CqlEngine
import org.opencds.cqf.cql.engine.execution.Environment
import org.opencds.cqf.cql.engine.runtime.BaseTemporal
import org.opencds.cqf.cql.engine.runtime.Date
import org.opencds.cqf.cql.engine.runtime.DateTime
import org.opencds.cqf.cql.engine.runtime.Interval
import org.opencds.cqf.cql.engine.runtime.Precision
import org.opencds.cqf.cql.engine.runtime.Quantity
import org.opencds.cqf.cql.engine.runtime.Ratio
import org.opencds.cqf.cql.engine.runtime.StructuredValue
import org.opencds.cqf.cql.engine.runtime.Time
import org.opencds.cqf.cql.engine.runtime.Tuple
import org.opencds.cqf.cql.engine.runtime.Value
import org.opencds.cqf.cql.engine.runtime.Boolean as CBoolean
import org.opencds.cqf.cql.engine.runtime.Decimal as CDecimal
import org.opencds.cqf.cql.engine.runtime.Integer as CInteger
import org.opencds.cqf.cql.engine.runtime.List as CList
import org.opencds.cqf.cql.engine.runtime.Long as CLong
import org.opencds.cqf.cql.engine.runtime.String as CString

const val LIB = "CqlTest"
const val LIB_VERSION = "1.0.0"

fun library(expr: String) = "library $LIB version '$LIB_VERSION'\n\ncontext Unfiltered\n\ndefine \"Test\":\n$expr\n"

// 2026-01-01T12:00:00.000Z; every runner uses the same instant and offset (COMPARE.md, "Environment")
val EVAL_TIME: ZonedDateTime = ZonedDateTime.of(2026, 1, 1, 12, 0, 0, 0, ZoneOffset.UTC)

class PhaseException(val phase: String, msg: String) : Exception(msg)

class Profile(val name: String, val options: () -> CqlCompilerOptions, val writeElm: Boolean)

val PROFILES = listOf(
    Profile("harness", {
        CqlCompilerOptions.defaultOptions().apply {
            options.remove(CqlCompilerOptions.Options.DisableListDemotion)
            options.remove(CqlCompilerOptions.Options.DisableListPromotion)
            options.add(CqlCompilerOptions.Options.EnableDateRangeOptimization)
            options.add(CqlCompilerOptions.Options.EnableResultTypes)
        }
    }, false),
    Profile("exec", {
        CqlCompilerOptions.defaultOptions().apply {
            validateUnits = false
            options.remove(CqlCompilerOptions.Options.EnableAnnotations)
            options.remove(CqlCompilerOptions.Options.EnableLocators)
            options.add(CqlCompilerOptions.Options.EnableResultTypes)
        }
    }, true),
)

val modelManager = ModelManager()

// ------------------------------------------------------------------------------------------- value -> CQL literal

fun esc(s: String): String {
    val b = StringBuilder("'")
    for (c in s) {
        when {
            c == '\\' -> b.append("\\\\")
            c == '\'' -> b.append("\\'")
            c == '\n' -> b.append("\\n")
            c == '\t' -> b.append("\\t")
            c == '\r' -> b.append("\\r")
            c == '\u000c' -> b.append("\\f")
            c.code < 0x20 -> b.append(String.format("\\u%04x", c.code))
            else -> b.append(c)
        }
    }
    return b.append("'").toString()
}

fun dec(d: BigDecimal): String {
    val s = d.toPlainString()
    return if (s.contains('.')) s else "$s.0"
}

fun p2(n: Int) = String.format("%02d", n)

fun rank(p: Precision): Int = when (p) {
    Precision.YEAR -> 1
    Precision.MONTH -> 2
    Precision.WEEK, Precision.DAY -> 3
    Precision.HOUR -> 4
    Precision.MINUTE -> 5
    Precision.SECOND -> 6
    Precision.MILLISECOND -> 7
}

fun clock(h: Int, m: Int, s: Int, ms: Int, n: Int): String {
    // n = number of clock components present (1..4)
    val b = StringBuilder(p2(h))
    if (n > 1) b.append(":").append(p2(m))
    if (n > 2) b.append(":").append(p2(s))
    if (n > 3) b.append(".").append(String.format("%03d", ms))
    return b.toString()
}

fun lit(v: Value?): String = when (v) {
    null -> "null"
    is CBoolean -> v.value.toString()
    is CInteger -> v.value.toString()
    is CLong -> "${v.value}L"
    is CDecimal -> dec(v.value)
    is CString -> esc(v.value)
    is Quantity -> "${if (v.value == null) "null" else dec(v.value!!)} ${esc(v.unit ?: "1")}"
    is Ratio -> "${lit(v.numerator)}:${lit(v.denominator)}"
    is Date -> {
        val r = rank(v.precision)
        val d = v.date
        "@" + String.format("%04d", d.year) + (if (r > 1) "-" + p2(d.monthValue) else "") + (if (r > 2) "-" + p2(d.dayOfMonth) else "")
    }
    is DateTime -> {
        val r = rank(v.precision)
        val d = v.dateTime
        val off = d.offset.totalSeconds
        val sign = if (off < 0) "-" else "+"
        val a = Math.abs(off)
        "@" + String.format("%04d", d.year) + (if (r > 1) "-" + p2(d.monthValue) else "") +
            (if (r > 2) "-" + p2(d.dayOfMonth) else "") + "T" +
            (if (r > 3) clock(d.hour, d.minute, d.second, d.nano / 1_000_000, r - 3) else "") +
            sign + p2(a / 3600) + ":" + p2((a % 3600) / 60)
    }
    is Time -> {
        val t = v.time
        "@T" + clock(t.hour, t.minute, t.second, t.nano / 1_000_000, rank(v.precision) - 3)
    }
    is Interval -> "Interval" + (if (v.lowClosed) "[" else "(") + lit(v.low) + ", " + lit(v.high) + (if (v.highClosed) "]" else ")")
    is CList -> v.joinToString(", ", "{", "}") { lit(it) }
    is Tuple -> if (v.elements.isEmpty()) "Tuple { : }" else
        v.elements.entries.joinToString(", ", "Tuple { ", " }") { "${name(it.key)}: ${lit(it.value)}" }
    is StructuredValue -> {
        val t = v::class.simpleName ?: "Instance"
        v.elements.entries.filter { it.value != null }
            .joinToString(", ", "$t { ", " }") { "${name(it.key)}: ${lit(it.value)}" }
    }
    else -> throw PhaseException("serialize", "no literal form for ${v::class.qualifiedName}")
}

fun name(n: String) = if (Regex("[A-Za-z_][A-Za-z0-9_]*").matches(n)) n else "\"" + n.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

// ------------------------------------------------------------------------------------------------------ one case

/** value != null: success. Otherwise phase/error say what failed. elm: the translated library (exec profile). */
class Outcome(val value: String?, val phase: String?, val error: String?, val elm: JsonElement?)

fun runCase(expr: String, profile: Profile): Outcome {
    val cql = library(expr)
    val lm = LibraryManager(modelManager, profile.options())
    lm.librarySourceLoader.registerProvider(StringLibrarySourceProvider(listOf(cql)))
    val tr = try {
        CqlTranslator.fromText(cql, lm)
    } catch (e: Throwable) {
        return Outcome(null, "translate", "translator threw " + e.javaClass.simpleName + ": " + e.message, null)
    }
    val errors = tr.exceptions.filter { it.severity == CqlCompilerException.ErrorSeverity.Error }
    if (errors.isNotEmpty()) {
        return Outcome(null, "translate", errors.joinToString("; ") { it.message ?: it.javaClass.simpleName }, null)
    }
    val elm = if (profile.writeElm) Json.parseToJsonElement(tr.toJson()) else null
    val engine = CqlEngine(Environment(lm), mutableSetOf(CqlEngine.Options.EnableTypeChecking))
    val id = VersionedIdentifier().withId(LIB).withVersion(LIB_VERSION)
    val value: Value? = try {
        val results = engine.evaluate {
            library(id) { expressions("Test") }
            evaluationDateTime = EVAL_TIME
        }
        results.onlyResultOrThrow["Test"]!!.value
    } catch (e: Throwable) {
        return Outcome(null, "eval", e.javaClass.simpleName + ": " + (e.message ?: ""), elm)
    }
    return try {
        Outcome(lit(value), null, null, elm)
    } catch (e: PhaseException) {
        Outcome(null, e.phase, e.message, elm)
    }
}

fun obj(vararg kv: Pair<String, JsonElement>) = JsonObject(mapOf(*kv))
fun s(x: String?): JsonElement = if (x == null) JsonNull else JsonPrimitive(x)

fun newExecutor() = Executors.newSingleThreadExecutor { r -> Thread(null, r, "case", 512L * 1024 * 1024).apply { isDaemon = true } }

fun main(args: Array<String>) {
    val cases = File(args[0]).readLines().filter { it.isNotBlank() }.map { Json.parseToJsonElement(it).jsonObject }
    val outDir = File(args[1]).apply { mkdirs() }
    val timeout = (System.getenv("CASE_TIMEOUT") ?: "20").toLong()
    for (profile in PROFILES) {
        val engineName = "cqf-java-${profile.name}"
        var ex = newExecutor()
        val out = File(outDir, "$engineName.jsonl").bufferedWriter()
        val elmOut = if (profile.writeElm) File(outDir, "elm-${profile.name}.jsonl").bufferedWriter() else null
        for (c in cases) {
            val id = c["id"]!!.jsonPrimitive.content
            val expr = c["expression"]!!.jsonPrimitive.content
            val t0 = System.nanoTime()
            val f = ex.submit(Callable { runCase(expr, profile) })
            val o: Outcome = try {
                f.get(timeout, TimeUnit.SECONDS)
            } catch (te: TimeoutException) {
                f.cancel(true)
                ex.shutdownNow()
                ex = newExecutor()
                Outcome(null, "timeout", "no answer within $timeout s", null)
            } catch (ee: ExecutionException) {
                Outcome(null, "eval", "runner: " + ee.cause, null)
            }
            val ms = (System.nanoTime() - t0) / 1_000_000
            out.write(obj("id" to s(id), "engine" to s(engineName), "ok" to JsonPrimitive(o.value != null),
                "result" to s(o.value), "error" to s(o.error?.take(500)), "phase" to s(o.phase),
                "ms" to JsonPrimitive(ms)).toString())
            out.write("\n")
            elmOut?.apply {
                val tErr = o.elm == null
                write(obj("id" to s(id), "ok" to JsonPrimitive(!tErr), "elm" to (o.elm ?: JsonNull),
                    "error" to s(if (tErr) o.error?.take(500) else null), "phase" to s(if (tErr) o.phase else null)).toString())
                write("\n")
            }
        }
        out.close()
        elmOut?.close()
        ex.shutdownNow()
        System.err.println("$engineName: ${cases.size} cases")
    }
}
