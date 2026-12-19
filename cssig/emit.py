"""Turn a finished Program into a stylesheet and a nest of elements."""
from __future__ import annotations

from .compiler import Program


def stylesheet(prog: Program, root_rules: str = "", scope: str = "") -> str:
    prog.finalize()
    names_inh = sorted({s.name for s in prog.slots if s.inherited})
    names_tmp = sorted({s.name for lvl in prog.levels for s in lvl if not s.inherited and not s.macro})
    out = []
    for n in names_inh:
        out.append(f'@property --{n}{{syntax:"<integer>";inherits:true;initial-value:0}}')
    for n in names_tmp:
        out.append(f'@property --{n}{{syntax:"<integer>";inherits:false;initial-value:0}}')
    out.append(root_rules)
    for i, lvl in enumerate(prog.levels):
        body = ";".join(f"--{s.name}:{prog.css_text(s)}" for s in lvl)
        out.append(f"{scope}.L{i}{{{body}}}")
    return "\n".join(out)


def nest(prog: Program, inner: str = "", leaf_id: str = "out") -> str:
    """Level i is the parent of level i+1; the innermost element carries the results."""
    n = len(prog.levels)
    opening = "".join(f'<i class="L{i}"' + (f' id="{leaf_id}"' if i == n - 1 else "") + ">" for i in range(n))
    return opening + inner + "</i>" * n


def test_page(prog: Program) -> str:
    """Inputs fixed to their sample values, for checking against Python."""
    prog.finalize()
    assigns = ";".join(f"--{s.name}:{s.expr.val}" for group in prog.inputs.values() for s in group)
    css = stylesheet(prog, f"#root{{{assigns}}}")
    return f"<!doctype html><style>{css} i{{display:block}}</style><div id=root>{nest(prog)}</div>"
