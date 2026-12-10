//! Runner for octofhir-cql.
//!
//!   octofhir-runner <cases.jsonl> <out.jsonl>
//!
//! Mirrors the crate's own `cql eval` command (src/cli/eval.rs, v0.2.5): CompiledLibrary::compile, refuse a library
//! that has translator diagnostics (the CLI prints them as errors and stops), EvaluationContext::with_timestamp(now)
//! (the CLI's --now), register the library, evaluate the definition. "now" is 2026-01-01T12:00:00.000+00:00 as for every
//! runner. Each case runs on its own thread (256 MB stack) with a time limit; a panic is recorded as an eval error.
use bigdecimal::BigDecimal;
use octofhir_cql::eval::EvaluationContext;
use octofhir_cql::types::CqlValue;
use octofhir_cql::CompiledLibrary;
use serde_json::{json, Value};
use std::io::{BufRead, Write};
use std::sync::mpsc;
use std::time::{Duration, Instant};

fn esc(s: &str) -> String {
    let mut r = String::from("'");
    for c in s.chars() {
        match c {
            '\\' => r.push_str("\\\\"),
            '\'' => r.push_str("\\'"),
            '\n' => r.push_str("\\n"),
            '\t' => r.push_str("\\t"),
            '\r' => r.push_str("\\r"),
            '\u{c}' => r.push_str("\\f"),
            c if (c as u32) < 0x20 => r.push_str(&format!("\\u{:04x}", c as u32)),
            c => r.push(c),
        }
    }
    r.push('\'');
    r
}

/// Plain decimal text with the value's own scale (no exponent); at least one digit after the point.
fn dec(d: &BigDecimal) -> String {
    let (int, exp) = d.as_bigint_and_exponent();
    let neg = int.sign() == bigdecimal::num_bigint::Sign::Minus;
    let digits = int.magnitude().to_string();
    let s = if exp <= 0 {
        format!("{}{}.0", digits, "0".repeat((-exp) as usize))
    } else {
        let e = exp as usize;
        if digits.len() > e {
            format!("{}.{}", &digits[..digits.len() - e], &digits[digits.len() - e..])
        } else {
            format!("0.{}{}", "0".repeat(e - digits.len()), digits)
        }
    };
    if neg { format!("-{}", s) } else { s }
}

fn clock(h: Option<u8>, mi: Option<u8>, s: Option<u8>, ms: Option<u16>) -> String {
    let mut r = String::new();
    if let Some(h) = h {
        r += &format!("{:02}", h);
        if let Some(mi) = mi {
            r += &format!(":{:02}", mi);
            if let Some(s) = s {
                r += &format!(":{:02}", s);
                if let Some(ms) = ms {
                    r += &format!(".{:03}", ms);
                }
            }
        }
    }
    r
}

fn ymd(y: i32, m: Option<u8>, d: Option<u8>) -> String {
    let mut r = format!("{:04}", y);
    if let Some(m) = m {
        r += &format!("-{:02}", m);
        if let Some(d) = d {
            r += &format!("-{:02}", d);
        }
    }
    r
}

fn name(n: &str) -> String {
    let ok = n.chars().next().map_or(false, |c| c.is_ascii_alphabetic() || c == '_')
        && n.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    if ok { n.to_string() } else { format!("\"{}\"", n.replace('\\', "\\\\").replace('"', "\\\"")) }
}

fn opt_str(k: &str, v: &Option<String>) -> Option<String> {
    v.as_ref().map(|s| format!("{}: {}", k, esc(s)))
}

fn lit(v: &CqlValue) -> String {
    match v {
        CqlValue::Null => "null".into(),
        CqlValue::Boolean(b) => b.to_string(),
        CqlValue::Integer(i) => i.to_string(),
        CqlValue::Long(l) => format!("{}L", l),
        CqlValue::Decimal(d) => dec(d),
        CqlValue::String(s) => esc(s),
        CqlValue::Date(d) => format!("@{}", ymd(d.year, d.month, d.day)),
        CqlValue::DateTime(d) => {
            let mut r = format!("@{}T{}", ymd(d.year, d.month, d.day), clock(d.hour, d.minute, d.second, d.millisecond));
            if let Some(o) = d.timezone_offset {
                let a = (o as i32).abs();
                r += &format!("{}{:02}:{:02}", if o < 0 { "-" } else { "+" }, a / 60, a % 60);
            }
            r
        }
        CqlValue::Time(t) => format!("@T{}", clock(Some(t.hour), t.minute, t.second, t.millisecond)),
        CqlValue::Quantity(q) => format!("{} {}", dec(&q.value), esc(q.unit.as_deref().unwrap_or("1"))),
        CqlValue::Ratio(r) => format!(
            "{}:{}",
            lit(&CqlValue::Quantity(r.numerator.clone())),
            lit(&CqlValue::Quantity(r.denominator.clone()))
        ),
        CqlValue::Code(c) => code(c),
        CqlValue::Concept(c) => {
            let mut parts = vec![format!("codes: {{{}}}", c.codes.iter().map(code).collect::<Vec<_>>().join(", "))];
            parts.extend(opt_str("display", &c.display));
            format!("Concept {{ {} }}", parts.join(", "))
        }
        CqlValue::List(l) => format!("{{{}}}", l.elements.iter().map(lit).collect::<Vec<_>>().join(", ")),
        CqlValue::Interval(i) => format!(
            "Interval{}{}, {}{}",
            if i.low_closed { "[" } else { "(" },
            i.low.as_deref().map(lit).unwrap_or_else(|| "null".into()),
            i.high.as_deref().map(lit).unwrap_or_else(|| "null".into()),
            if i.high_closed { "]" } else { ")" }
        ),
        CqlValue::Tuple(t) => {
            if t.elements.is_empty() {
                "Tuple { : }".into()
            } else {
                format!(
                    "Tuple {{ {} }}",
                    t.elements.iter().map(|(k, v)| format!("{}: {}", name(k), lit(v))).collect::<Vec<_>>().join(", ")
                )
            }
        }
    }
}

fn code(c: &octofhir_cql::types::CqlCode) -> String {
    let mut parts = vec![format!("code: {}", esc(&c.code))];
    if !c.system.is_empty() {
        parts.push(format!("system: {}", esc(&c.system)));
    }
    parts.extend(opt_str("version", &c.version));
    parts.extend(opt_str("display", &c.display));
    format!("Code {{ {} }}", parts.join(", "))
}

fn library(expr: &str) -> String {
    format!("library CqlTest version '1.0.0'\n\ncontext Unfiltered\n\ndefine \"Test\":\n{}\n", expr)
}

/// (ok, result or error, phase)
fn run(expr: String) -> (bool, String, Option<&'static str>) {
    let lib = match CompiledLibrary::compile(&library(&expr)) {
        Ok(l) => l,
        Err(e) => return (false, e.to_string(), Some("translate")),
    };
    if !lib.diagnostics().is_empty() {
        let m = lib.diagnostics().iter().map(|d| d.to_string()).collect::<Vec<_>>().join("; ");
        return (false, m, Some("translate"));
    }
    let now = chrono::DateTime::parse_from_rfc3339("2026-01-01T12:00:00.000+00:00").unwrap();
    let mut ctx = EvaluationContext::with_timestamp(now);
    lib.register(&mut ctx);
    match lib.evaluate_definition("Test", &mut ctx) {
        Ok(v) => (true, lit(&v), None),
        Err(e) => (false, format!("{:?}", e), Some("eval")),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let timeout: u64 = std::env::var("CASE_TIMEOUT").ok().and_then(|s| s.parse().ok()).unwrap_or(20);
    let input = std::io::BufReader::new(std::fs::File::open(&args[1]).expect("cases"));
    let mut out = std::io::BufWriter::new(std::fs::File::create(&args[2]).expect("out"));
    for line in input.lines() {
        let line = line.unwrap();
        if line.trim().is_empty() {
            continue;
        }
        let c: Value = serde_json::from_str(&line).unwrap();
        let id = c["id"].as_str().unwrap().to_string();
        let expr = c["expression"].as_str().unwrap().to_string();
        let t0 = Instant::now();
        let (tx, rx) = mpsc::channel();
        let h = std::thread::Builder::new().stack_size(256 << 20).spawn(move || {
            let r = std::panic::catch_unwind(|| run(expr));
            let _ = tx.send(r);
        });
        let (ok, text, phase): (bool, String, Option<&str>) = match h {
            Err(e) => (false, format!("runner: thread: {}", e), Some("eval")),
            Ok(_) => match rx.recv_timeout(Duration::from_secs(timeout)) {
                Ok(Ok(r)) => r,
                Ok(Err(p)) => {
                    let m = p.downcast_ref::<String>().cloned()
                        .or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string()))
                        .unwrap_or_else(|| "panic".into());
                    (false, format!("panic: {}", m), Some("eval"))
                }
                Err(_) => (false, format!("no answer within {} s", timeout), Some("timeout")),
            },
        };
        let mut err = if ok { None } else { Some(text.clone()) };
        if let Some(e) = &mut err {
            if e.len() > 500 {
                let mut cut = 500;
                while !e.is_char_boundary(cut) { cut -= 1; }
                e.truncate(cut);
            }
        }
        let rec = json!({
            "id": id, "engine": "octofhir-cql", "ok": ok,
            "result": if ok { Some(text) } else { None },
            "error": err, "phase": phase, "ms": t0.elapsed().as_millis() as u64,
        });
        writeln!(out, "{}", rec).unwrap();
        out.flush().unwrap();
    }
}
