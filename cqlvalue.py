"""Parse, render and compare CQL values written as CQL literals / selectors.

Both sides of every comparison go through this module: the expected outputs of cql-tests (CQL literal text written by
the suite's authors) and the `result` strings the runners write (each runner turns its engine's runtime value into the
same literal syntax, see COMPARE.md). Nothing here evaluates CQL; it only reads the value notation:

    null  true  false  5  5L  -2.50  'text'  1.5 'cm'  3 days  1 'g':2 'g'
    @2014  @2014-01  @2014-01-01  @2014-01-01T  @2014-01-01T10:30:00.000+01:00  @T10:30  @T10:30:00.5
    {1, 2}  List<Integer>{}  Interval[1, 5)  Tuple { a: 1 }  { a: 1 }  Code { code: 'x', system: 'y' }

Parsed values are tuples whose first item is a kind:
    ('null',) ('bool', b) ('int', n) ('long', n) ('dec', Decimal) ('str', s) ('qty', Decimal, unit) ('ratio', q, q)
    ('date', comps) ('datetime', comps, offset_minutes|None) ('time', comps)
    ('list', [v...]) ('interval', low_closed, low, high, high_closed) ('tuple', {name: v}) ('instance', type, {name: v})
where comps is a tuple of the components present (year, month, day, hour, minute, second, millisecond) - its length is
the precision - and a fraction of a second is kept as milliseconds (Decimal, so `.5` and `.500` are the same value).
"""
from decimal import Decimal, getcontext
import re

getcontext().prec = 200  # exact arithmetic on every literal in the suite (negation, ms scaling)

CALENDAR = {
    'year': 'year', 'years': 'year', 'month': 'month', 'months': 'month', 'week': 'week', 'weeks': 'week',
    'day': 'day', 'days': 'day', 'hour': 'hour', 'hours': 'hour', 'minute': 'minute', 'minutes': 'minute',
    'second': 'second', 'seconds': 'second', 'millisecond': 'millisecond', 'milliseconds': 'millisecond',
}
# UCUM codes that CQL equates with calendar durations for comparison (CQL spec 5.6.2: days and smaller are
# definite; years and months are not equated with 'a' / 'mo'). Used only by the lenient rule.
UCUM_OF_CALENDAR = {'week': 'wk', 'day': 'd', 'hour': 'h', 'minute': 'min', 'second': 's', 'millisecond': 'ms'}


class ParseError(ValueError):
    pass


_TOKEN = re.compile(r'''
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<dt>@(?:\d{4}(?:-\d{2}(?:-\d{2})?)?(?:T(?:\d{2}(?::\d{2}(?::\d{2}(?:\.\d+)?)?)?)?(?:Z|[+-]\d{2}:\d{2})?)?
              |T\d{2}(?::\d{2}(?::\d{2}(?:\.\d+)?)?)?))
  | (?P<num>\d+(?:\.\d+)?L?)
  | (?P<str>'(?:[^'\\]|\\.)*')
  | (?P<qid>"(?:[^"\\]|\\.)*")
  | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<sym>[{}\[\]()<>,:.\-+])
''', re.X | re.S)

_ESC = {'n': '\n', 't': '\t', 'r': '\r', 'f': '\f', "'": "'", '"': '"', '\\': '\\', '`': '`', '/': '/'}


def unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s):
            n = s[i + 1]
            if n == 'u' and re.fullmatch(r'[0-9a-fA-F]{4}', s[i + 2:i + 6] or ''):
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            if n in _ESC:
                out.append(_ESC[n])
                i += 2
                continue
            raise ParseError(f'bad escape \\{n}')
        out.append(c)
        i += 1
    return ''.join(out)


def escape(s):
    r = []
    for c in s:
        if c == '\\':
            r.append('\\\\')
        elif c == "'":
            r.append("\\'")
        elif c == '\n':
            r.append('\\n')
        elif c == '\t':
            r.append('\\t')
        elif c == '\r':
            r.append('\\r')
        elif c == '\f':
            r.append('\\f')
        elif ord(c) < 0x20:
            r.append('\\u%04x' % ord(c))
        else:
            r.append(c)
    return "'" + ''.join(r) + "'"


def tokenize(text):
    toks, pos = [], 0
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise ParseError(f'unexpected character {text[pos]!r} at {pos}')
        pos = m.end()
        if m.lastgroup != 'ws':
            toks.append((m.lastgroup, m.group()))
    return toks


def _temporal(lit):
    s = lit[1:]
    if s.startswith('T'):
        return ('time', _clock(s[1:]))
    m = re.fullmatch(r'(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?(T(.*))?', s)
    ymd = tuple(int(x) for x in m.group(1, 2, 3) if x is not None)
    if m.group(4) is None:
        return ('date', ymd)
    rest = m.group(5)
    off = None
    om = re.search(r'(Z|[+-]\d{2}:\d{2})$', rest)
    if om:
        z = om.group(1)
        off = 0 if z == 'Z' else (1 if z[0] == '+' else -1) * (int(z[1:3]) * 60 + int(z[4:6]))
        rest = rest[:om.start()]
    return ('datetime', ymd + (_clock(rest) if rest else ()), off)


def _clock(s):
    m = re.fullmatch(r'(\d{2})(?::(\d{2}))?(?::(\d{2}))?(?:\.(\d+))?', s)
    if not m:
        raise ParseError(f'bad time {s!r}')
    comps = tuple(int(x) for x in m.group(1, 2, 3) if x is not None)
    if m.group(4) is not None:
        comps += (Decimal('0.' + m.group(4)) * 1000,)
    return comps


class _P:
    def __init__(self, text):
        self.t = tokenize(text)
        self.i = 0

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else (None, None)

    def take(self, val=None):
        tok = self.peek()
        if tok[0] is None or (val is not None and tok[1] != val):
            raise ParseError(f'expected {val!r}, got {tok[1]!r}')
        self.i += 1
        return tok

    def value(self):
        kind, v = self.peek()
        if kind == 'sym' and v == '(':
            self.take()
            r = self.value()
            self.take(')')
            return self._ratio_tail(r)
        if kind == 'sym' and v in '-+':
            self.take()
            r = self.value()
            if v == '+':
                return r
            return self._ratio_tail(_negate(r))
        if kind == 'num':
            self.take()
            if v.endswith('L'):
                return ('long', int(v[:-1]))
            if '.' in v:
                num = ('dec', Decimal(v))
            else:
                num = ('int', int(v))
            k2, v2 = self.peek()
            if k2 == 'str':
                self.take()
                return self._ratio_tail(('qty', Decimal(v), unescape(v2[1:-1])))
            if k2 == 'id' and v2 in CALENDAR:
                self.take()
                return self._ratio_tail(('qty', Decimal(v), v2))
            return self._ratio_tail(num)
        if kind == 'str':
            self.take()
            return ('str', unescape(v[1:-1]))
        if kind == 'dt':
            self.take()
            return _temporal(v)
        if kind == 'sym' and v == '{':
            return self.braces(None)
        if kind == 'id':
            if v == 'null':
                self.take()
                return ('null',)
            if v in ('true', 'false'):
                self.take()
                return ('bool', v == 'true')
            if v == 'Interval':
                self.take()
                return self.interval()
            if v == 'List':
                self.take()
                self.typespec_args()
                return self.braces('list')
            if v == 'Tuple':
                self.take()
                return self.braces('tuple')
            # instance selector: [Model.]Type { name: value, ... }
            self.take()
            name = v
            while self.peek() == ('sym', '.'):
                self.take()
                name += '.' + self.take()[1]
            if self.peek() == ('sym', '{'):
                b = self.braces('tuple')
                short = name.split('.')[-1]
                if short == 'Quantity':
                    f = b[1]
                    if set(f) - {'value', 'unit'} or f.get('value', ('null',))[0] not in ('dec', 'int'):
                        raise ParseError('unsupported Quantity selector')
                    unit = f.get('unit', ('str', '1'))
                    return ('qty', Decimal(f['value'][1]), unit[1])
                return ('instance', short, b[1])
            raise ParseError(f'unsupported identifier {v!r}')
        raise ParseError(f'unexpected token {v!r}')

    def _ratio_tail(self, r):
        if r[0] == 'qty' and self.peek() == ('sym', ':') and self.peek(1)[0] in ('num', 'sym'):
            self.take(':')
            d = self.value()
            if d[0] != 'qty':
                raise ParseError('ratio denominator is not a quantity')
            return ('ratio', r, d)
        return r

    def typespec_args(self):
        if self.peek() == ('sym', '<'):
            depth = 0
            while True:
                k, v = self.take()
                if v == '<':
                    depth += 1
                elif v == '>':
                    depth -= 1
                    if depth == 0:
                        return

    def interval(self):
        self.typespec_args()
        k, v = self.take()
        if v not in ('[', '('):
            raise ParseError('bad interval')
        low = self.value()
        self.take(',')
        high = self.value()
        k, c = self.take()
        if c not in (']', ')'):
            raise ParseError('bad interval end')
        return ('interval', v == '[', low, high, c == ']')

    def braces(self, want):
        self.take('{')
        if self.peek() == ('sym', '}'):
            self.take()
            return ('tuple', {}) if want == 'tuple' else ('list', [])
        if self.peek() == ('sym', ':') and want != 'list':  # { : } empty tuple
            self.take()
            self.take('}')
            return ('tuple', {})
        is_tuple = want == 'tuple' or (want is None and self.peek()[0] in ('id', 'qid') and self.peek(1) == ('sym', ':'))
        if is_tuple:
            elems = {}
            while True:
                k, name = self.take()
                if k == 'qid':
                    name = unescape(name[1:-1])
                elif k != 'id':
                    raise ParseError(f'bad tuple element name {name!r}')
                self.take(':')
                elems[name] = self.value()
                if self.peek() == ('sym', ','):
                    self.take()
                    continue
                self.take('}')
                return ('tuple', elems)
        items = []
        while True:
            items.append(self.value())
            if self.peek() == ('sym', ','):
                self.take()
                continue
            self.take('}')
            return ('list', items)


def _negate(v):
    if v[0] in ('int', 'long', 'dec'):
        return (v[0], -v[1])
    if v[0] == 'qty':
        return ('qty', -v[1], v[2])
    raise ParseError('cannot negate ' + v[0])


def parse(text):
    p = _P(text)
    v = p.value()
    if p.i != len(p.t):
        raise ParseError(f'trailing input at token {p.t[p.i][1]!r}')
    return v


# ---------------------------------------------------------------------------------------------------- rendering

def _num(d):
    s = format(d, 'f')
    return s


def _clock_str(comps):
    out = '%02d' % comps[0]
    if len(comps) > 1:
        out += ':%02d' % comps[1]
    if len(comps) > 2:
        out += ':%02d' % comps[2]
    if len(comps) > 3:
        ms = comps[3]
        out += '.' + ('%03d' % ms if ms == int(ms) else format(Decimal(ms) / 1000, 'f')[2:])
    return out


def render(v):
    k = v[0]
    if k == 'null':
        return 'null'
    if k == 'bool':
        return 'true' if v[1] else 'false'
    if k == 'int':
        return str(v[1])
    if k == 'long':
        return f'{v[1]}L'
    if k == 'dec':
        return _num(v[1])
    if k == 'str':
        return escape(v[1])
    if k == 'qty':
        u = v[2]
        return f"{_num(v[1])} {u if u in CALENDAR else escape(u)}"
    if k == 'ratio':
        return f'{render(v[1])}:{render(v[2])}'
    if k == 'date':
        c = v[1]
        return '@' + '-'.join(['%04d' % c[0]] + ['%02d' % x for x in c[1:]])
    if k == 'datetime':
        c, off = v[1], v[2]
        s = '@' + '-'.join(['%04d' % c[0]] + ['%02d' % x for x in c[1:3]]) + 'T'
        if len(c) > 3:
            s += _clock_str(c[3:])
        if off is not None:
            s += ('+' if off >= 0 else '-') + '%02d:%02d' % divmod(abs(off), 60)
        return s
    if k == 'time':
        return '@T' + _clock_str(v[1])
    if k == 'list':
        return '{' + ', '.join(render(x) for x in v[1]) + '}'
    if k == 'interval':
        return f"Interval{'[' if v[1] else '('}{render(v[2])}, {render(v[3])}{']' if v[4] else ')'}"
    if k == 'tuple':
        return 'Tuple { ' + ', '.join(f'{n}: {render(x)}' for n, x in v[1].items()) + ' }' if v[1] else 'Tuple { : }'
    if k == 'instance':
        return v[1] + ' { ' + ', '.join(f'{n}: {render(x)}' for n, x in v[2].items()) + ' }'
    raise ValueError(k)


# ---------------------------------------------------------------------------------------------------- comparison

EVAL_OFFSET = 0  # minutes; every runner evaluates with the evaluation timezone offset fixed to UTC (COMPARE.md)


def _unit_key(u, lenient):
    u = CALENDAR.get(u, u)
    if u == '':
        u = '1'
    if lenient:
        for cal, ucum in UCUM_OF_CALENDAR.items():
            if u == ucum:
                return cal
    return u


def _utc(comps, off):
    """Shift a datetime with at least hour precision to UTC; returns comps (same precision)."""
    import datetime as _dt
    y, mo, d, h = comps[:4]
    mi = comps[4] if len(comps) > 4 else 0
    t = _dt.datetime(y, mo, d, h, mi) - _dt.timedelta(minutes=off)
    return (t.year, t.month, t.day, t.hour, t.minute)[:min(len(comps), 5)] + tuple(comps[5:])


def equal(exp, act, lenient=False, notes=None):
    """True if act matches exp. With lenient=True the documented lenient rules apply too. `notes` (a set) collects
    the names of the lenient rules that were needed."""
    ke, ka = exp[0], act[0]
    if lenient:
        num = ('int', 'long', 'dec')
        if ke in num and ka in num and ke != ka:
            if Decimal(exp[1]) == Decimal(act[1]):
                _note(notes, 'numeric-type')
                return True
            return False
        if ke == 'list' and not exp[1] and ka == 'null':
            _note(notes, 'null-for-empty-list')
            return True
    if ke != ka:
        return False
    if ke == 'null':
        return True
    if ke in ('bool', 'int', 'long', 'str'):
        return exp[1] == act[1]
    if ke == 'dec':
        return exp[1] == act[1]  # Decimal equality: trailing zeros do not matter (COMPARE.md)
    if ke == 'qty':
        if exp[1] != act[1]:
            return False
        if _unit_key(exp[2], False) == _unit_key(act[2], False):
            return True
        if lenient and _unit_key(exp[2], True) == _unit_key(act[2], True):
            _note(notes, 'ucum-calendar-unit')
            return True
        return False
    if ke == 'ratio':
        return equal(exp[1], act[1], lenient, notes) and equal(exp[2], act[2], lenient, notes)
    if ke in ('date', 'time'):
        return exp[1] == act[1]
    if ke == 'datetime':
        ce, ca = exp[1], act[1]
        oe = EVAL_OFFSET if exp[2] is None else exp[2]
        oa = EVAL_OFFSET if act[2] is None else act[2]
        if len(ce) != len(ca):
            return False
        if ce == ca and oe == oa:
            return True
        if lenient and len(ce) >= 4 and oe != oa and _utc(ce, oe) == _utc(ca, oa):
            _note(notes, 'same-instant-other-offset')
            return True
        return False
    if ke == 'list':
        return len(exp[1]) == len(act[1]) and all(equal(a, b, lenient, notes) for a, b in zip(exp[1], act[1]))
    if ke == 'interval':
        if exp[1] == act[1] and exp[4] == act[4]:
            return equal(exp[2], act[2], lenient, notes) and equal(exp[3], act[3], lenient, notes)
        if lenient:
            ce, ca = _closed(exp), _closed(act)
            if ce and ca and equal(ce[2], ca[2], False) and equal(ce[3], ca[3], False):
                _note(notes, 'interval-open-closed-form')
                return True
        return False
    if ke == 'tuple':
        if set(exp[1]) != set(act[1]):
            return False
        return all(equal(exp[1][n], act[1][n], lenient, notes) for n in exp[1])
    if ke == 'instance':
        if exp[1] != act[1]:
            return False
        names = set(exp[2]) | set(act[2])
        return all(equal(exp[2].get(n, ('null',)), act[2].get(n, ('null',)), lenient, notes) for n in names)
    raise ValueError(ke)


def _note(notes, name):
    if notes is not None:
        notes.add(name)


def _closed(iv):
    """Closed form of an Integer/Long interval (open bound b -> b+1 / b-1); None for other point types."""
    _, lc, lo, hi, hc = iv
    out = [lo, hi]
    for idx, closed, step in ((0, lc, 1), (1, hc, -1)):
        b = out[idx]
        if b[0] == 'null':
            if not closed:
                return None
            continue
        if b[0] not in ('int', 'long'):
            return None
        if not closed:
            out[idx] = (b[0], b[1] + step)
    return ('interval', True, out[0], out[1], True)
