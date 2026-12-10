// Runner for cql-execution (npm, pinned in package.json; latest release 3.3.2, checked 2026-12-10; 4.0.0-beta.1 is a
// pre-release and is not used).
//
//   node run.mjs <cases.jsonl> <elm-exec.jsonl> <out.jsonl>
//
// cql-execution evaluates ELM only. The ELM is the one the reference translator (org.cqframework 5.8.0, Java runner,
// "exec" profile = the options of cql-execution's own test server for this suite) made for each case; a case whose
// expression the translator rejected is written with phase "translate" and the translator's message.
// Evaluation mirrors cql-execution's test server (test-server/src/operation.ts, v3.3.2): new Library(elm), an empty
// CodeService and PatientSource, Executor.exec(patientSource, executionDateTime) and the value of the definition in
// unfilteredResults. The execution date/time is fixed to 2026-01-01T12:00:00.000Z (offset 0), as for every runner.
//
// cql-execution represents Integer, Long and Decimal values all as JavaScript numbers, so the runner takes the type
// from the ELM's result type (EnableResultTypes), as the test server does; where the ELM type is Any or a choice it
// guesses from the value (an integral number is written as an Integer). Decimals are written from the number's
// shortest round-trip text (cql-execution keeps no decimal scale). An Uncertainty is written as its point if it is one,
// else as a closed Interval, as the test server does.
import fs from 'node:fs';
import cql from 'cql-execution';

const SYS = '{urn:hl7-org:elm-types:r1}';
const EVAL = cql.DateTime.fromJSDate(new Date(Date.UTC(2026, 0, 1, 12, 0, 0, 0)), 0);
const DEF = 'Test';

class SerializeError extends Error {}

function esc(s) {
  let r = "'";
  for (const ch of s) {
    const c = ch.codePointAt(0);
    if (ch === '\\') r += '\\\\';
    else if (ch === "'") r += "\\'";
    else if (ch === '\n') r += '\\n';
    else if (ch === '\t') r += '\\t';
    else if (ch === '\r') r += '\\r';
    else if (ch === '\f') r += '\\f';
    else if (c < 0x20) r += '\\u' + c.toString(16).padStart(4, '0');
    else r += ch;
  }
  return r + "'";
}

// exact decimal text of a JS number's shortest round-trip form, without exponent
function plain(n) {
  let s = String(n);
  if (!/e/i.test(s)) return s;
  const m = /^(-?)(\d)(?:\.(\d+))?e([+-]\d+)$/i.exec(s);
  const sign = m[1], digits = m[2] + (m[3] || ''), exp = parseInt(m[4], 10);
  const point = 1 + exp;
  if (point <= 0) return sign + '0.' + '0'.repeat(-point) + digits;
  if (point >= digits.length) return sign + digits + '0'.repeat(point - digits.length);
  return sign + digits.slice(0, point) + '.' + digits.slice(point);
}
function dec(n) {
  if (typeof n !== 'number') throw new SerializeError('Decimal is not a number: ' + typeof n);
  if (!Number.isFinite(n)) throw new SerializeError('non-finite decimal ' + n);
  const s = plain(n);
  return s.includes('.') ? s : s + '.0';
}
const p2 = n => String(n).padStart(2, '0');

function clock(t) {
  let s = '';
  if (t.hour == null) return s;
  s += p2(t.hour);
  if (t.minute != null) s += ':' + p2(t.minute);
  if (t.second != null) s += ':' + p2(t.second);
  if (t.millisecond != null) s += '.' + String(t.millisecond).padStart(3, '0');
  return s;
}

function offset(h) {
  if (h == null) return '';
  const mins = Math.round(h * 60);
  const a = Math.abs(mins);
  return (mins < 0 ? '-' : '+') + p2(Math.floor(a / 60)) + ':' + p2(a % 60);
}

function ymd(d) {
  let s = String(d.year).padStart(4, '0');
  if (d.month != null) s += '-' + p2(d.month);
  if (d.day != null) s += '-' + p2(d.day);
  return s;
}

function typeName(spec) {
  if (spec == null) return null;
  if (typeof spec === 'string') return spec;
  if (spec.type === 'NamedTypeSpecifier') return spec.name;
  return null;
}

function guess(v) {
  if (typeof v === 'boolean') return SYS + 'Boolean';
  if (typeof v === 'number') return Number.isInteger(v) ? SYS + 'Integer' : SYS + 'Decimal';
  if (typeof v === 'bigint') return SYS + 'Long';
  if (typeof v === 'string') return SYS + 'String';
  return null;
}

function lit(v, spec) {
  if (v == null) return 'null';
  if (v.isUncertainty) {
    if (v.isPoint()) return lit(v.low, spec);
    return 'Interval[' + lit(v.low, spec) + ', ' + lit(v.high, spec) + ']';
  }
  if (Array.isArray(v)) {
    const el = spec && spec.type === 'ListTypeSpecifier' ? spec.elementType : null;
    return '{' + v.map(x => lit(x, el)).join(', ') + '}';
  }
  if (v.isInterval) {
    const pt = spec && spec.type === 'IntervalTypeSpecifier' ? spec.pointType : null;
    return 'Interval' + (v.lowClosed ? '[' : '(') + lit(v.low, pt) + ', ' + lit(v.high, pt) + (v.highClosed ? ']' : ')');
  }
  if (v.isQuantity) return (v.value == null ? 'null' : dec(v.value)) + ' ' + esc(v.unit == null ? '1' : v.unit);
  if (v.isRatio) return lit(v.numerator) + ':' + lit(v.denominator);
  if ((v.isDateTime || v.isDate) && v.year == null && !(v.isDateTime && v.isTime())) {
    // e.g. DateTime(null): cql-execution returns a DateTime object with no components instead of null. There is no
    // literal for it; written as an empty instance selector so that it compares unequal to everything.
    return (v.isDateTime ? 'DateTime' : 'Date') + ' { }';
  }
  if (v.isDateTime) {
    if (v.isTime()) return '@T' + clock(v);
    return '@' + ymd(v) + 'T' + clock(v) + offset(v.timezoneOffset);
  }
  if (v.isDate) return '@' + ymd(v);
  if (v.isCode) return inst('Code', { code: v.code, system: v.system, version: v.version, display: v.display });
  if (v.isConcept) return inst('Concept', { codes: v.codes, display: v.display });
  let t = typeName(spec);
  if (t == null || t === SYS + 'Any') t = guess(v);
  switch (t) {
    case SYS + 'Boolean':
      if (typeof v !== 'boolean') throw new SerializeError('Boolean typed value is ' + typeof v);
      return String(v);
    case SYS + 'Integer':
      if (typeof v !== 'number') throw new SerializeError('Integer typed value is ' + typeof v);
      return Number.isInteger(v) ? String(v) : dec(v);
    case SYS + 'Long':
      // cql-execution keeps Long values as decimal strings
      if (typeof v === 'bigint' || (typeof v === 'number' && Number.isInteger(v)) || (typeof v === 'string' && /^-?\d+$/.test(v))) return String(v) + 'L';
      throw new SerializeError('Long typed value is ' + typeof v);
    case SYS + 'Decimal':
      return dec(v);
    case SYS + 'String':
      if (typeof v !== 'string') throw new SerializeError('String typed value is ' + typeof v);
      return esc(v);
  }
  if (typeof v === 'object' && v.constructor === Object) {
    // a tuple
    const els = spec && spec.type === 'TupleTypeSpecifier' ? spec.element || [] : [];
    const keys = Object.keys(v);
    if (!keys.length) return 'Tuple { : }';
    return 'Tuple { ' + keys.map(k => {
      const e = els.find(x => x.name === k);
      return nm(k) + ': ' + lit(v[k], e ? e.elementType || e.type : null);
    }).join(', ') + ' }';
  }
  throw new SerializeError('no literal form for ' + (v && v.constructor ? v.constructor.name : typeof v) + ' typed ' + t);
}

function inst(name, fields) {
  const parts = Object.entries(fields).filter(([, x]) => x != null).map(([k, x]) => k + ': ' + (Array.isArray(x) ? lit(x) : typeof x === 'string' ? esc(x) : lit(x)));
  return name + ' { ' + parts.join(', ') + ' }';
}
const nm = k => /^[A-Za-z_][A-Za-z0-9_]*$/.test(k) ? k : '"' + k.replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';

function withTimeout(p, ms) {
  let t;
  return Promise.race([p, new Promise((_, rej) => { t = setTimeout(() => rej(Object.assign(new Error('no answer within ' + ms / 1000 + ' s'), { phase: 'timeout' })), ms); })]).finally(() => clearTimeout(t));
}

async function main() {
  const [casesFile, elmFile, outFile] = process.argv.slice(2);
  const elms = new Map();
  for (const line of fs.readFileSync(elmFile, 'utf8').split('\n')) if (line.trim()) { const r = JSON.parse(line); elms.set(r.id, r); }
  const out = fs.openSync(outFile, 'w');
  const timeout = 1000 * parseInt(process.env.CASE_TIMEOUT || '20', 10);
  for (const line of fs.readFileSync(casesFile, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    const c = JSON.parse(line);
    const t0 = Date.now();
    const rec = { id: c.id, engine: 'cql-execution', ok: false, result: null, error: null, phase: null, ms: 0 };
    const e = elms.get(c.id);
    if (!e || !e.ok) {
      rec.phase = e ? e.phase || 'translate' : 'translate';
      rec.error = 'translator: ' + (e ? e.error : 'no ELM line');
    } else {
      try {
        const lib = new cql.Library(e.elm);
        const ex = new cql.Executor(lib, new cql.CodeService({}));
        const res = await withTimeout(ex.exec(new cql.PatientSource([]), EVAL), timeout);
        const def = e.elm.library.statements.def.find(d => d.name === DEF);
        const spec = def.resultTypeSpecifier || def.resultTypeName;
        try {
          rec.result = lit(res.unfilteredResults[DEF], spec);
          rec.ok = true;
        } catch (se) {
          rec.phase = se instanceof SerializeError ? 'serialize' : 'eval';
          rec.error = String(se && se.message || se);
        }
      } catch (err) {
        rec.phase = err && err.phase === 'timeout' ? 'timeout' : 'eval';
        rec.error = String(err && err.message || err).slice(0, 500);
      }
    }
    rec.ms = Date.now() - t0;
    fs.writeSync(out, JSON.stringify(rec) + '\n');
  }
  fs.closeSync(out);
}

main().catch(e => { console.error(e); process.exit(1); });
