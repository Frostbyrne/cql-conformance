// Runner for the Firely CQL SDK (.NET).
//
//   dotnet firely-runner.dll cql <cases.jsonl> <out.jsonl>                 the SDK's own CQL-to-ELM translator
//   dotnet firely-runner.dll elm <cases.jsonl> <elm-exec.jsonl> <out.jsonl> ELM from the reference translator
//
// Either way the SDK compiles ELM to C# and to .NET assemblies and invokes the definition "Test" through its
// LibrarySetInvoker, the path of its own examples ("310 Invoking CQL Hello World": CqlToolkit -> ElmToolkit ->
// CreateLibrarySetInvoker -> InvokeLibraryDefinition with FhirCqlContext.WithDataSource()). Cases are processed in
// batches (one toolkit and one compilation per batch, BatchProcessExceptionContinuation.Continue so that one bad
// library does not stop the others); a case whose library did not translate or compile is translated/compiled again on
// its own with Throw, to record the SDK's error message. Library names are made unique per case (T0001, ...): the SDK
// needs distinct identifiers inside one set; the name has no effect on the value.
// The evaluation "now" is 2026-01-01T12:00:00.000+00:00, as for every runner.
using System.Collections;
using System.Diagnostics;
using System.Globalization;
using System.Runtime.CompilerServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using Hl7.Cql.CodeGeneration.NET.Toolkit;
using Hl7.Cql.CodeGeneration.NET.Toolkit.Extensions;
using Hl7.Cql.CqlToElm;
using Hl7.Cql.CqlToElm.Toolkit;
using Hl7.Cql.CqlToElm.Toolkit.Extensions;
using Hl7.Cql.Fhir;
using Hl7.Cql.Invocation.Toolkit;
using Hl7.Cql.Invocation.Toolkit.Extensions;
using Hl7.Cql.Primitives;
using Hl7.Cql.Runtime;
using ElmLibrary = Hl7.Cql.Elm.Library;

static class P
{
    static readonly CultureInfo CI = CultureInfo.InvariantCulture;
    static readonly DateTimeOffset Now = new(2026, 1, 1, 12, 0, 0, TimeSpan.Zero);
    const int Batch = 100;
    static int Timeout => int.Parse(Environment.GetEnvironmentVariable("CASE_TIMEOUT") ?? "20", CI);

    sealed record Case(string Id, string Expression, string LibName);
    sealed class Rec { public string? Result, Error, Phase; public bool Ok; public long Ms; }

    static string Library(string name, string expr) =>
        $"library {name} version '1.0.0'\n\ncontext Unfiltered\n\ndefine \"Test\":\n{expr}\n";

    static CqlVersionedLibraryIdentifier Lid(string name) => CqlVersionedLibraryIdentifier.ParseFromIdentifierAndVersion(name, "1.0.0");

    static int Main(string[] args)
    {
        string mode = args[0];
        var cases = File.ReadLines(args[1]).Where(l => l.Trim().Length > 0)
            .Select((l, i) => { var o = JsonNode.Parse(l)!; return new Case((string)o["id"]!, (string)o["expression"]!, $"T{i + 1:D4}"); })
            .ToList();
        Dictionary<string, JsonNode?>? elms = null;
        string outFile = args[^1];
        if (mode == "elm")
        {
            elms = new();
            foreach (var l in File.ReadLines(args[2]))
                if (l.Trim().Length > 0) { var o = JsonNode.Parse(l)!; elms[(string)o["id"]!] = o; }
        }
        string engine = mode == "cql" ? "firely-cql" : "firely-elm";
        using var w = new StreamWriter(outFile, false, new UTF8Encoding(false));
        for (int b = 0; b < cases.Count; b += Batch)
        {
            var batch = cases.Skip(b).Take(Batch).ToList();
            var sw = Stopwatch.StartNew();
            var recs = RunBatch(mode, batch, elms);
            Console.Error.WriteLine($"{engine}: batch {b / Batch + 1} ({batch.Count} cases) in {sw.ElapsedMilliseconds} ms");
            foreach (var c in batch)
            {
                var r = recs[c.Id];
                var o = new JsonObject
                {
                    ["id"] = c.Id, ["engine"] = engine, ["ok"] = r.Ok, ["result"] = r.Result,
                    ["error"] = r.Error is null ? null : (r.Error.Length > 500 ? r.Error[..500] : r.Error),
                    ["phase"] = r.Phase, ["ms"] = r.Ms,
                };
                w.WriteLine(o.ToJsonString());
            }
            w.Flush();
        }
        return 0;
    }

    static Dictionary<string, Rec> RunBatch(string mode, List<Case> batch, Dictionary<string, JsonNode?>? elms)
    {
        var recs = batch.ToDictionary(c => c.Id, _ => new Rec());
        // 1. ELM for every case
        var elmById = new Dictionary<string, ElmLibrary>();
        if (mode == "elm")
        {
            foreach (var c in batch)
            {
                var e = elms!.GetValueOrDefault(c.Id);
                if (e is null || !(bool)e["ok"]!)
                {
                    recs[c.Id].Phase = e?["phase"]?.GetValue<string>() ?? "translate";
                    recs[c.Id].Error = "translator: " + (e?["error"]?.GetValue<string>() ?? "no ELM line");
                    continue;
                }
                try
                {
                    var lib = e["elm"]!.DeepClone();
                    lib["library"]!["identifier"]!["id"] = c.LibName;
                    lib["library"]!["identifier"]!["version"] = "1.0.0";
                    elmById[c.Id] = ElmLibrary.ParseFromJson(lib.ToJsonString(), validate: false);
                }
                catch (Exception ex) { recs[c.Id].Phase = "load"; recs[c.Id].Error = "ELM not loaded: " + Msg(ex); }
            }
        }
        else
        {
            var tk = new CqlToolkit(batchProcessExceptionContinuation: BatchProcessExceptionContinuation.Continue);
            var strs = new List<(Case c, CqlLibraryString s)>();
            foreach (var c in batch)
            {
                try { strs.Add((c, CqlLibraryString.Parse(Library(c.LibName, c.Expression)))); }
                catch (Exception ex) { recs[c.Id].Phase = "translate"; recs[c.Id].Error = Msg(ex); }
            }
            try
            {
                tk.AddCqlLibraries(strs.Select(t => t.s)).TranslateToElm();
            }
            catch (Exception ex) { Console.Error.WriteLine("batch translation threw: " + Msg(ex)); }
            var done = tk.GetCqlToolkitResults().ToDictionary(t => t.libraryIdentifier.ToString(), t => t.elmLibrary);
            foreach (var (c, s) in strs)
            {
                if (recs[c.Id].Phase is not null) continue;
                if (done.TryGetValue(Lid(c.LibName).ToString(), out var lib))
                {
                    var err = ElmErrors(lib);
                    if (err is not null) { recs[c.Id].Phase = "translate"; recs[c.Id].Error = err; }
                    else elmById[c.Id] = lib;
                }
                else
                {
                    recs[c.Id].Phase = "translate";
                    recs[c.Id].Error = SingleError(() => new CqlToolkit().AddCqlLibraries(s).TranslateToElm(), "translation failed");
                }
            }
        }
        // 2. compile the batch's ELM
        LibrarySetInvoker? inv = null;
        try
        {
            var et = new ElmToolkit(batchProcessExceptionContinuation: BatchProcessExceptionContinuation.Continue);
            et.AddElmLibraries(elmById.Values);
            inv = et.CompileToAssemblies().CreateLibrarySetInvoker();
        }
        catch (Exception ex) { Console.Error.WriteLine("batch compilation threw: " + Msg(ex)); }
        // 3. invoke
        foreach (var c in batch)
        {
            var r = recs[c.Id];
            if (r.Phase is not null) continue;
            var id = Lid(c.LibName);
            var sw = Stopwatch.StartNew();
            LibrarySetInvoker? own = null;
            if (inv is null || !inv.LibraryInvokers.ContainsKey(id))
            {
                // compile this library alone, with Throw, to get the error (or the library, if the batch failed)
                try
                {
                    own = new ElmToolkit().AddElmLibraries(elmById[c.Id]).CompileToAssemblies().CreateLibrarySetInvoker();
                    if (!own.LibraryInvokers.ContainsKey(id)) throw new InvalidOperationException("no invoker for the compiled library");
                }
                catch (Exception ex) { r.Phase = "compile"; r.Error = Msg(ex); r.Ms = sw.ElapsedMilliseconds; continue; }
            }
            var use = own ?? inv!;
            var task = Task.Run(() =>
            {
                object? v;
                try { v = use.InvokeLibraryDefinition(FhirCqlContext.WithDataSource(now: Now), id, "Test"); }
                catch (Exception ex) { return (ok: false, text: Msg(ex), phase: "eval"); }
                try { return (ok: true, text: Lit(v), phase: (string?)null); }
                catch (SerializeException ex) { return (ok: false, text: ex.Message, phase: "serialize"); }
                catch (Exception ex) { return (ok: false, text: Msg(ex), phase: "eval"); }  // lazy sequences evaluate here
            });
            if (!task.Wait(TimeSpan.FromSeconds(Timeout))) { r.Phase = "timeout"; r.Error = $"no answer within {Timeout} s"; }
            else if (task.Result.ok) { r.Ok = true; r.Result = task.Result.text; }
            else { r.Phase = task.Result.phase; r.Error = task.Result.text; }
            r.Ms = sw.ElapsedMilliseconds;
            own?.Dispose();
        }
        inv?.Dispose();
        return recs;
    }

    static string? ElmErrors(ElmLibrary lib)
    {
        // the SDK's translator may return a library that carries error annotations instead of throwing
        string json = lib.SerializeToJson(writeIndented: false);
        if (!json.Contains("CqlToElmError")) return null;
        var errs = new List<string>();
        void Walk(JsonNode? n)
        {
            if (n is JsonObject o)
            {
                if ((string?)o["type"] == "CqlToElmError" && !string.Equals((string?)o["errorSeverity"], "warning", StringComparison.OrdinalIgnoreCase)
                    && !string.Equals((string?)o["errorSeverity"], "info", StringComparison.OrdinalIgnoreCase))
                    errs.Add((string?)o["message"] ?? "error");
                foreach (var kv in o) Walk(kv.Value);
            }
            else if (n is JsonArray a) foreach (var x in a) Walk(x);
        }
        Walk(JsonNode.Parse(json));
        return errs.Count == 0 ? null : string.Join("; ", errs);
    }

    static string SingleError(Action a, string fallback)
    {
        try { a(); return fallback + " (no exception on a single-library retry)"; }
        catch (Exception ex) { return Msg(ex); }
    }

    static string Msg(Exception ex)
    {
        while ((ex is System.Reflection.TargetInvocationException || ex is AggregateException) && ex.InnerException is not null) ex = ex.InnerException;
        var m = ex.GetType().Name + ": " + ex.Message;
        // a type initializer's own error is only in the inner exception
        for (var inner = ex.InnerException; inner is not null && ex is TypeInitializationException; inner = inner.InnerException)
            m += " <- " + inner.GetType().Name + ": " + inner.Message;
        return m;
    }

    // ------------------------------------------------------------------------------------------- value -> CQL literal
    sealed class SerializeException(string m) : Exception(m);

    static string Esc(string s)
    {
        var b = new StringBuilder("'");
        foreach (char c in s)
        {
            switch (c)
            {
                case '\\': b.Append("\\\\"); break;
                case '\'': b.Append("\\'"); break;
                case '\n': b.Append("\\n"); break;
                case '\t': b.Append("\\t"); break;
                case '\r': b.Append("\\r"); break;
                case '\f': b.Append("\\f"); break;
                default:
                    if (c < 0x20) b.Append("\\u").Append(((int)c).ToString("x4", CI)); else b.Append(c);
                    break;
            }
        }
        return b.Append('\'').ToString();
    }

    static string Dec(decimal d) { var s = d.ToString(CI); return s.Contains('.') ? s : s + ".0"; }
    static string P2(int? n) => (n ?? 0).ToString("D2", CI);

    static string Clock(int? h, int? mi, int? s, int? ms, int n) =>
        P2(h) + (n > 1 ? ":" + P2(mi) : "") + (n > 2 ? ":" + P2(s) : "") + (n > 3 ? "." + (ms ?? 0).ToString("D3", CI) : "");

    static int Rank(Hl7.Cql.Iso8601.DateTimePrecision p) => p switch
    {
        Hl7.Cql.Iso8601.DateTimePrecision.Year => 1,
        Hl7.Cql.Iso8601.DateTimePrecision.Month => 2,
        Hl7.Cql.Iso8601.DateTimePrecision.Day => 3,
        Hl7.Cql.Iso8601.DateTimePrecision.Hour => 4,
        Hl7.Cql.Iso8601.DateTimePrecision.Minute => 5,
        Hl7.Cql.Iso8601.DateTimePrecision.Second => 6,
        Hl7.Cql.Iso8601.DateTimePrecision.Millisecond => 7,
        _ => throw new SerializeException("unknown date/time precision " + p),
    };

    static string Ymd(int y, int? m, int? d, int r) =>
        y.ToString("D4", CI) + (r > 1 ? "-" + P2(m) : "") + (r > 2 ? "-" + P2(d) : "");

    static string Offset(int? oh, int? om, decimal? rational)
    {
        int? mins = rational is decimal ra ? (int)Math.Round(ra * 60m) : oh is int h ? h * 60 + Math.Sign(h == 0 ? 1 : h) * (om ?? 0) : null;
        if (mins is not int t) return "";
        int a = Math.Abs(t);
        return (t < 0 ? "-" : "+") + (a / 60).ToString("D2", CI) + ":" + (a % 60).ToString("D2", CI);
    }

    static string Name(string n) => System.Text.RegularExpressions.Regex.IsMatch(n, "^[A-Za-z_][A-Za-z0-9_]*$") ? n : "\"" + n.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";

    static string Lit(object? v)
    {
        switch (v)
        {
            case null: return "null";
            case bool b: return b ? "true" : "false";
            case int i: return i.ToString(CI);
            case long l: return l.ToString(CI) + "L";
            case decimal d: return Dec(d);
            case string s: return Esc(s);
            case CqlQuantity q: return (q.value is decimal qv ? Dec(qv) : "null") + " " + Esc(q.unit ?? "1");
            case CqlRatio r: return Lit(r.numerator) + ":" + Lit(r.denominator);
            case CqlDate d:
            {
                var x = d.Value;
                return "@" + Ymd(x.Year, x.Month, x.Day, Rank(x.Precision));
            }
            case CqlDateTime dt:
            {
                var x = dt.Value;
                int r = Rank(x.Precision);
                return "@" + Ymd(x.Year, x.Month, x.Day, r) + "T" + (r > 3 ? Clock(x.Hour, x.Minute, x.Second, x.Millisecond, r - 3) : "")
                       + Offset(x.OffsetHour, x.OffsetMinute, x.RationalOffset);
            }
            case CqlTime t:
            {
                var x = t.Value;
                return "@T" + Clock(x.Hour, x.Minute, x.Second, x.Millisecond, Rank(x.Precision) - 3);
            }
            case CqlCode c: return Inst("Code", ("code", c.code), ("system", c.system), ("version", c.version), ("display", c.display));
            case CqlConcept c: return Inst("Concept", ("codes", c.codes), ("display", c.display));
            case ITuple tup when tup.Length > 0 && tup[0] is CqlTupleMetadata md:
            {
                if (md.ItemNames.Count == 0) return "Tuple { : }";
                var parts = new List<string>();
                for (int k = 0; k < md.ItemNames.Count; k++) parts.Add(Name(md.ItemNames[k]) + ": " + Lit(tup[k + 1]));
                return "Tuple { " + string.Join(", ", parts) + " }";
            }
        }
        var ty = v.GetType();
        if (ty.IsGenericType && ty.GetGenericTypeDefinition() == typeof(CqlInterval<>))
        {
            object? lo = ty.GetProperty("low")!.GetValue(v), hi = ty.GetProperty("high")!.GetValue(v);
            var lc = (bool?)ty.GetProperty("lowClosed")!.GetValue(v);
            var hc = (bool?)ty.GetProperty("highClosed")!.GetValue(v);
            return "Interval" + (lc == false ? "(" : "[") + Lit(lo) + ", " + Lit(hi) + (hc == false ? ")" : "]");
        }
        if (v is IEnumerable e) return "{" + string.Join(", ", e.Cast<object?>().Select(Lit)) + "}";
        throw new SerializeException("no literal form for " + ty.FullName);
    }

    static string Inst(string name, params (string k, object? v)[] fields)
    {
        var parts = fields.Where(f => f.v is not null).Select(f => f.k + ": " + (f.v is string s ? Esc(s) : Lit(f.v)));
        return name + " { " + string.Join(", ", parts) + " }";
    }
}
