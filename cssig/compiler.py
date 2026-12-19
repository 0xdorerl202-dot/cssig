"""A tiny compiler from straight-line integer programs to CSS.

You write the algorithm in Python against `Val` objects. Every operation is
traced twice: once as CSS text, once as an exact Python integer for a sample
input. The compiler tracks the range every value can take, so it can prove the
two will agree in the browser:

  * Inside one calc() Chrome computes in doubles: every intermediate must stay
    below 2**53 in magnitude.
  * A value that is *stored* in a registered custom property is kept with six
    significant digits, so stored integers must stay within +-999_999.
  * Resolving var() is recursive. A chain of stored values that is too deep
    on one element overflows the stack, so long chains are cut into nested
    elements. Values read across elements are registered as inherited.

Nothing here knows about cryptography; see field.py, sha512.py, ed25519.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field

INLINE_LIMIT = 2**53
STORE_LIMIT = 999_999
MAX_CHAIN = 700          # stored-value dependency depth allowed on one element
MAX_TEXT = 2400          # inline expressions longer than this are stored first


class RangeError(AssertionError):
    pass


@dataclass(eq=False)
class Val:
    css: str
    val: int
    lo: int
    hi: int
    refs: frozenset = frozenset()   # stored Slots this text reads
    slot: "Slot | None" = None      # set when the value lives in a property
    atomic: bool = False            # css needs no parentheses

    def bound(self) -> int:
        return max(abs(self.lo), abs(self.hi))

    # arithmetic ---------------------------------------------------------
    def __add__(self, other):
        return _bin(self, lift(other), "+")

    __radd__ = __add__

    def __sub__(self, other):
        return _bin(self, lift(other), "-")

    def __rsub__(self, other):
        return _bin(lift(other), self, "-")

    def __mul__(self, other):
        return _mul(self, lift(other))

    __rmul__ = __mul__

    def __neg__(self):
        return lift(0) - self

    def __rshift__(self, k: int):
        return floordiv_pow2(self, k)

    def __mod__(self, m: int):
        return mod(self, m)


@dataclass(eq=False)
class Slot:
    id: int
    level: int
    depth: int
    expr: Val
    name: str = ""
    inherited: bool = False
    macro: bool = False     # unregistered: holds text, expanded where it is read


def lift(x) -> Val:
    if isinstance(x, Val):
        return x
    x = int(x)
    css = str(x) if x >= 0 else f"({x})"
    return Val(css, x, x, x, atomic=True)


def _wrap(v: Val) -> str:
    return v.css if v.atomic else f"({v.css})"


def _check(v: Val) -> Val:
    if v.bound() >= INLINE_LIMIT:
        raise RangeError(f"inline value may reach {v.bound():.3e}: {v.css[:120]}")
    if not (v.lo <= v.val <= v.hi):
        raise RangeError(f"sample value {v.val} outside its range [{v.lo}, {v.hi}]")
    return v


def _const(v: Val) -> bool:
    return v.lo == v.hi and not v.refs


def _bin(a: Val, b: Val, op: str) -> Val:
    if _const(a) and _const(b):
        return lift(a.val + b.val if op == "+" else a.val - b.val)
    if b.lo == b.hi == 0:
        return a
    if a.lo == a.hi == 0 and op == "+":
        return b
    if op == "+":
        lo, hi, val = a.lo + b.lo, a.hi + b.hi, a.val + b.val
    else:
        lo, hi, val = a.lo - b.hi, a.hi - b.lo, a.val - b.val
    rhs = _wrap(b) if op == "-" else b.css
    return _check(Val(f"{a.css} {op} {rhs}", val, lo, hi, a.refs | b.refs))


def _mul(a: Val, b: Val) -> Val:
    if _const(a) and _const(b):
        return lift(a.val * b.val)
    if (a.lo == a.hi == 0) or (b.lo == b.hi == 0):
        return lift(0)
    if a.lo == a.hi == 1:
        return b
    if b.lo == b.hi == 1:
        return a
    corners = (a.lo * b.lo, a.lo * b.hi, a.hi * b.lo, a.hi * b.hi)
    return _check(Val(f"{_wrap(a)}*{_wrap(b)}", a.val * b.val, min(corners), max(corners), a.refs | b.refs))


def floordiv_pow2(a: Val, k: int) -> Val:
    if k == 0:
        return a
    d = 1 << k
    if _const(a):
        return lift(a.val // d)
    return _check(Val(f"round(down,{_wrap(a)}/{d})", a.val // d, a.lo // d, a.hi // d, a.refs, atomic=True))


def floordiv(a: Val, d: int) -> Val:
    """floor(a / d) for a small positive constant d.

    The quotient is computed in doubles, so a must be small enough that a / d
    can never land within one ulp of the next integer.
    """
    if d & (d - 1) == 0:
        return floordiv_pow2(a, d.bit_length() - 1)
    if _const(a):
        return lift(a.val // d)
    if a.bound() * d >= 2**50:
        raise RangeError("floordiv operand too large for an exact quotient")
    return _check(Val(f"round(down,{_wrap(a)}/{d})", a.val // d, a.lo // d, a.hi // d, a.refs, atomic=True))


def mod(a: Val, m: int) -> Val:
    if 0 <= a.lo and a.hi < m:
        return a
    if _const(a):
        return lift(a.val % m)
    return _check(Val(f"mod({a.css},{m})", a.val % m, 0, m - 1, a.refs, atomic=True))


def eq_const(a: Val, c: int) -> Val:
    """1 when the integer a equals c, else 0."""
    if _const(a):
        return lift(int(a.val == c))
    return _check(Val(f"max(0,1 - abs({a.css} - {c if c >= 0 else f'({c})'}))", int(a.val == c), 0, 1, a.refs, atomic=True))


def clamp01(a: Val) -> Val:
    if _const(a):
        return lift(min(1, max(0, a.val)))
    return _check(Val(f"clamp(0,{a.css},1)", min(1, max(0, a.val)), 0, 1, a.refs, atomic=True))


def clamp(a: Val, lo: int, hi: int) -> Val:
    """Clamp to [lo, hi]; also tells the range analysis what the caller knows."""
    if _const(a):
        return lift(min(hi, max(lo, a.val)))
    return _check(Val(f"clamp({lo},{a.css},{hi})", min(hi, max(lo, a.val)), lo, hi, a.refs, atomic=True))


def bit(a: Val, j: int) -> Val:
    return mod(floordiv_pow2(a, j), 2)


def total(vals) -> Val:
    vals = [lift(v) for v in vals]
    out = lift(0)
    for v in vals:
        out = out + v
    return out


@dataclass
class Program:
    slots: list[Slot] = field(default_factory=list)
    levels: list[list[Slot]] = field(default_factory=lambda: [[]])
    outputs: dict[str, list[Val]] = field(default_factory=dict)
    inputs: dict[str, list[Slot]] = field(default_factory=dict)

    @property
    def level(self) -> int:
        return len(self.levels) - 1

    def new_level(self) -> None:
        if self.levels[-1]:
            self.levels.append([])

    def input(self, group: str, values: list[int], lo: int, hi: int) -> list[Val]:
        """Values set from outside the nest, named `group` + index (e.g. --m17)."""
        out = []
        for i, v in enumerate(values):
            s = Slot(len(self.slots), -1, 0, lift(v), name=f"{group}{i}")
            self.slots.append(s)
            self.inputs.setdefault(group, []).append(s)
            out.append(Val(f"var(--{{{s.id}}})", v, lo, hi, frozenset({s}), s, atomic=True))
        return out

    def store(self, v: Val) -> Val:
        v = lift(v)
        if v.slot is not None or (v.lo == v.hi and v.atomic):
            return v
        if v.bound() > STORE_LIMIT:
            raise RangeError(f"stored value may reach {v.bound()}: {v.css[:160]}")
        depth = 1 + max((r.depth for r in v.refs if r.level == self.level), default=0)
        if depth > MAX_CHAIN:
            self.new_level()
            depth = 1
        s = Slot(len(self.slots), self.level, depth, v)
        self.slots.append(s)
        self.levels[-1].append(s)
        return Val(f"var(--{{{s.id}}})", v.val, v.lo, v.hi, frozenset({s}), s, atomic=True)

    def macro(self, v: Val) -> Val:
        """Name an expression without evaluating it.

        An unregistered custom property is substituted as text wherever it is
        read, so the expression is written once in the stylesheet but still
        evaluated in full double precision inside each reader's calc(). Nothing
        limits its range except the 2**53 rule that already holds inline.
        """
        v = lift(v)
        if v.slot is not None or v.atomic:
            return v
        depth = 1 + max((r.depth for r in v.refs if r.level == self.level), default=0)
        if depth > MAX_CHAIN:
            self.new_level()
            depth = 1
        s = Slot(len(self.slots), self.level, depth, v, macro=True)
        self.slots.append(s)
        self.levels[-1].append(s)
        return Val(f"var(--{{{s.id}}})", v.val, v.lo, v.hi, frozenset({s}), None, atomic=True)

    def keep(self, v: Val) -> Val:
        """Store when the text has grown large; otherwise leave inline."""
        return self.store(v) if len(v.css) > MAX_TEXT else v

    def output(self, name: str, vals: list[Val]) -> None:
        self.outputs[name] = [self.store(v) for v in vals]

    # emission -----------------------------------------------------------
    def finalize(self) -> None:
        for lvl, slots in enumerate(self.levels):
            for s in slots:
                for r in s.expr.refs:
                    if r.level != lvl and not r.macro:
                        r.inherited = True
        for vals in self.outputs.values():
            for v in vals:
                v.slot.inherited = True
        for group in self.inputs.values():
            for s in group:
                s.inherited = True
        # Inherited values need globally unique names. Values that live and die on
        # one element reuse a small pool of names, so the stylesheet registers few.
        for i, s in enumerate(x for x in self.slots if x.inherited and x.level >= 0):
            s.name = "g" + _b36(i)
        for slots in self.levels:
            n = m = 0
            for s in slots:
                if s.macro:
                    s.name = "m" + _b36(m)
                    m += 1
                elif not s.inherited:
                    s.name = "t" + _b36(n)
                    n += 1

    def css_text(self, s: Slot) -> str:
        text = s.expr.css
        for r in s.expr.refs:
            text = text.replace(f"--{{{r.id}}}", f"--{r.name}")
        if s.macro:
            return f"({text})"
        return text if s.expr.atomic and text.startswith(("var(", "mod(", "round(", "max(", "clamp(")) else f"calc({text})"


def _b36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        n, r = divmod(n, 36)
        out = digits[r] + out
        if n == 0:
            return out
