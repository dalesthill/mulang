"""Code generators for Inhabit: emits TypeScript, JavaScript, and Python."""

from __future__ import annotations
from .ast_nodes import (
    Program, Type, UnitType, PrimType, NamedType, GenericType, PairType, RecordType,
    UnionType, ArrowType, DistinctType, LinearType, RefinedType,
    Term, VarTerm, UnitTerm, FieldTerm, FstTerm, SndTerm,
    PairTerm, RecordTerm, VariantTerm, CallTerm, LambdaTerm,
    LetTerm, MatchTerm, IntrinsicTerm,
)


def _ts_type(t: Type) -> str:
    if isinstance(t, UnitType):
        return "void"
    if isinstance(t, PrimType):
        return {"Int": "number", "Float": "number", "String": "string", "Bool": "boolean"}.get(t.name, t.name)
    if isinstance(t, DistinctType):
        return t.name
    if isinstance(t, LinearType):
        return t.name
    if isinstance(t, NamedType):
        return t.name
    if isinstance(t, GenericType):
        if t.name in ("Sorted", "NonEmpty", "Unique") and len(t.args) == 1:
            return f"{_ts_type(t.args[0])}[]"
        if t.name == "IndexIn":
            return "number"
        if t.name == "Absent":
            return "undefined"
        if t.name == "Option" and len(t.args) == 1:
            return f"{_ts_type(t.args[0])} | null"
        return t.name
    if isinstance(t, RefinedType):
        return _ts_type(t.base)
    if isinstance(t, PairType):
        return f"[{_ts_type(t.left)}, {_ts_type(t.right)}]"
    if isinstance(t, RecordType):
        inner = "; ".join(f"{k}: {_ts_type(v)}" for k, v in t.fields)
        return f"{{ {inner} }}"
    if isinstance(t, UnionType):
        parts = []
        for v in t.variants:
            if v.payload is None:
                parts.append(f'{{ tag: "{v.tag}" }}')
            else:
                parts.append(f'{{ tag: "{v.tag}"; value: {_ts_type(v.payload)} }}')
        return " | ".join(parts)
    if isinstance(t, ArrowType):
        ps = ", ".join(f"{p.name or f'arg{i}'}: {_ts_type(p.type)}" for i, p in enumerate(t.params))
        return f"({ps}) => {_ts_type(t.ret)}"
    return "unknown"


def _emit_js_expr(term: Term) -> str:
    if isinstance(term, VarTerm):
        return term.name
    if isinstance(term, UnitTerm):
        return "undefined"
    if isinstance(term, FieldTerm):
        return f"{_emit_js_expr(term.target)}.{term.field}"
    if isinstance(term, FstTerm):
        return f"{_emit_js_expr(term.target)}[0]"
    if isinstance(term, SndTerm):
        return f"{_emit_js_expr(term.target)}[1]"
    if isinstance(term, PairTerm):
        return f"[{_emit_js_expr(term.left)}, {_emit_js_expr(term.right)}]"
    if isinstance(term, RecordTerm):
        inner = ", ".join(f"{k}: {_emit_js_expr(v)}" for k, v in term.fields)
        return f"{{ {inner} }}"
    if isinstance(term, VariantTerm):
        if term.payload is None:
            return f'{{ tag: "{term.tag}" }}'
        return f'{{ tag: "{term.tag}", value: {_emit_js_expr(term.payload)} }}'
    if isinstance(term, CallTerm):
        args = ", ".join(_emit_js_expr(a) for a in term.args)
        return f"{term.fn}({args})"
    if isinstance(term, LambdaTerm):
        ps = ", ".join(term.params)
        if isinstance(term.body, (LetTerm, MatchTerm)):
            return f"({ps}) => {{\n{_emit_js_stmt(term.body, indent=2)}\n}}"
        return f"({ps}) => {_emit_js_expr(term.body)}"
    if isinstance(term, (LetTerm, MatchTerm)):
        return f"(() => {{\n{_emit_js_stmt(term, indent=2)}\n}})()"
    raise ValueError(f"Unsupported term: {term!r}")


def _emit_js_stmt(term: Term, indent: int = 2) -> str:
    pad = " " * indent
    if isinstance(term, LetTerm):
        return f"{pad}const {term.name} = {_emit_js_expr(term.value)};\n{_emit_js_stmt(term.body, indent)}"
    if isinstance(term, MatchTerm):
        scrut = _emit_js_expr(term.scrutinee)
        lines = [f"{pad}switch ({scrut}.tag) {{"]
        for br in term.branches:
            lines.append(f'{pad}  case "{br.tag}": {{')
            if br.var_name is not None:
                lines.append(f"{pad}    const {br.var_name} = {scrut}.value;")
            lines.append(_emit_js_stmt(br.body, indent + 4))
            lines.append(f"{pad}  }}")
        lines.append(f"{pad}}}")
        return "\n".join(lines)
    if isinstance(term, IntrinsicTerm):
        if term.kind == "binary_search":
            arr = _emit_js_expr(term.args[0])
            target = _emit_js_expr(term.args[1])
            return "\n".join([
                f"{pad}let lo = 0;",
                f"{pad}let hi = {arr}.length - 1;",
                f"{pad}while (lo <= hi) {{",
                f"{pad}  const mid = lo + Math.floor((hi - lo) / 2);",
                f"{pad}  if ({arr}[mid] === {target}) {{",
                f'{pad}    return {{ tag: "Found", value: mid }};',
                f"{pad}  }}",
                f"{pad}  if ({arr}[mid] < {target}) {{",
                f"{pad}    lo = mid + 1;",
                f"{pad}  }} else {{",
                f"{pad}    hi = mid - 1;",
                f"{pad}  }}",
                f"{pad}}}",
                f'{pad}return {{ tag: "NotFound" }};',
            ])
        if term.kind == "nonempty_head":
            arr = _emit_js_expr(term.args[0])
            return f"{pad}return {arr}[0];"
    return f"{pad}return {_emit_js_expr(term)};"


def emit_typescript(program: Program, synthesized: dict[str, LambdaTerm], resolved_types: dict[str, Type]) -> str:
    lines = ["// Generated by inhabitc v0.1 — do not edit manually.", ""]

    # Emit type definitions
    for td in program.types:
        rt = resolved_types[td.name]
        if td.is_linear:
            lines.append(f"export type {td.name} = {{ readonly __linear: \"{td.name}\" }};")
        elif td.is_distinct:
            base_ts = _ts_type(rt.base) if isinstance(rt, DistinctType) else _ts_type(rt)
            lines.append(f'export type {td.name} = {base_ts} & {{ readonly __brand: "{td.name}" }};')
        else:
            lines.append(f"export type {td.name} = {_ts_type(td.type)};")

    if program.types:
        lines.append("")

    # Emit extern host contract interface
    if program.externs:
        lines.append("export interface Externs {")
        for ext in program.externs:
            ps = ", ".join(f"{p.name or f'arg{i}'}: {_ts_type(p.type)}" for i, p in enumerate(ext.signature.params))
            lines.append(f"  {ext.name}({ps}): {_ts_type(ext.signature.ret)};")
        lines.append("}")
        lines.append("")

    # Emit synthesized module factory (if externs exist) or standalone functions
    if program.externs:
        lines.append("export function createModule(externs: Externs) {")
        destruct = ", ".join(ext.name for ext in program.externs)
        lines.append(f"  const {{ {destruct} }} = externs;")
        indent = 4
        prefix = "  "
    else:
        indent = 2
        prefix = ""

    for syn in program.synths:
        lam = synthesized[syn.name]
        ps = ", ".join(
            f"{pname}: {_ts_type(syn.signature.params[i].type)}"
            for i, pname in enumerate(lam.params)
        )
        ret = _ts_type(syn.signature.ret)
        export = "" if program.externs else "export "
        lines.append(f"{prefix}// Synthesized from: synth {syn.name} : {syn.signature}")
        lines.append(f"{prefix}{export}function {syn.name}({ps}): {ret} {{")
        lines.append(_emit_js_stmt(lam.body, indent=indent))
        lines.append(f"{prefix}}}")
        lines.append("")

    if program.externs:
        names = ", ".join(s.name for s in program.synths)
        lines.append(f"  return {{ {names} }};")
        lines.append("}")

    return "\n".join(lines) + "\n"


def emit_javascript(program: Program, synthesized: dict[str, LambdaTerm]) -> str:
    lines = ["// Generated by inhabitc v0.1 — do not edit manually.", ""]
    if program.externs:
        lines.append("export function createModule(externs) {")
        destruct = ", ".join(ext.name for ext in program.externs)
        lines.append(f"  const {{ {destruct} }} = externs;")
        indent = 4
        prefix = "  "
    else:
        indent = 2
        prefix = ""

    for syn in program.synths:
        lam = synthesized[syn.name]
        ps = ", ".join(lam.params)
        export = "" if program.externs else "export "
        lines.append(f"{prefix}// Synthesized from: synth {syn.name} : {syn.signature}")
        lines.append(f"{prefix}{export}function {syn.name}({ps}) {{")
        lines.append(_emit_js_stmt(lam.body, indent=indent))
        lines.append(f"{prefix}}}")
        lines.append("")

    if program.externs:
        names = ", ".join(s.name for s in program.synths)
        lines.append(f"  return {{ {names} }};")
        lines.append("}")

    return "\n".join(lines) + "\n"


def _emit_py_expr(term: Term) -> str:
    if isinstance(term, VarTerm):
        return term.name
    if isinstance(term, UnitTerm):
        return "None"
    if isinstance(term, FieldTerm):
        return f'{_emit_py_expr(term.target)}["{term.field}"]'
    if isinstance(term, FstTerm):
        return f"{_emit_py_expr(term.target)}[0]"
    if isinstance(term, SndTerm):
        return f"{_emit_py_expr(term.target)}[1]"
    if isinstance(term, PairTerm):
        return f"({_emit_py_expr(term.left)}, {_emit_py_expr(term.right)})"
    if isinstance(term, RecordTerm):
        inner = ", ".join(f'"{k}": {_emit_py_expr(v)}' for k, v in term.fields)
        return f"{{{inner}}}"
    if isinstance(term, VariantTerm):
        if term.payload is None:
            return f'{{"tag": "{term.tag}"}}'
        return f'{{"tag": "{term.tag}", "value": {_emit_py_expr(term.payload)}}}'
    if isinstance(term, CallTerm):
        args = ", ".join(_emit_py_expr(a) for a in term.args)
        return f"{term.fn}({args})"
    if isinstance(term, LambdaTerm):
        ps = ", ".join(term.params)
        # Flatten simple LetTerm(name, val, body) inside Python lambda via default-arg binding
        if isinstance(term.body, LetTerm):
            inner = term.body
            return f"lambda {ps}: (lambda {inner.name}: {_emit_py_expr(inner.body)})({_emit_py_expr(inner.value)})"
        return f"lambda {ps}: {_emit_py_expr(term.body)}"
    raise ValueError(f"Expression form not supported directly in Python expr: {term!r}")


def _emit_py_stmt(term: Term, indent: int = 4) -> str:
    pad = " " * indent
    if isinstance(term, LetTerm):
        return f"{pad}{term.name} = {_emit_py_expr(term.value)}\n{_emit_py_stmt(term.body, indent)}"
    if isinstance(term, MatchTerm):
        scrut = _emit_py_expr(term.scrutinee)
        lines = []
        for idx, br in enumerate(term.branches):
            kw = "if" if idx == 0 else "elif"
            lines.append(f'{pad}{kw} {scrut}["tag"] == "{br.tag}":')
            if br.var_name is not None:
                lines.append(f'{pad}    {br.var_name} = {scrut}["value"]')
            lines.append(_emit_py_stmt(br.body, indent + 4))
        return "\n".join(lines)
    if isinstance(term, IntrinsicTerm):
        if term.kind == "binary_search":
            arr = _emit_py_expr(term.args[0])
            target = _emit_py_expr(term.args[1])
            return "\n".join([
                f"{pad}lo = 0",
                f"{pad}hi = len({arr}) - 1",
                f"{pad}while lo <= hi:",
                f"{pad}    mid = lo + (hi - lo) // 2",
                f"{pad}    if {arr}[mid] == {target}:",
                f'{pad}        return {{"tag": "Found", "value": mid}}',
                f"{pad}    if {arr}[mid] < {target}:",
                f"{pad}        lo = mid + 1",
                f"{pad}    else:",
                f"{pad}        hi = mid - 1",
                f'{pad}return {{"tag": "NotFound"}}',
            ])
        if term.kind == "nonempty_head":
            arr = _emit_py_expr(term.args[0])
            return f"{pad}return {arr}[0]"
    if isinstance(term, VariantTerm) and isinstance(term.payload, LetTerm):
        lt = term.payload
        return f"{pad}{lt.name} = {_emit_py_expr(lt.value)}\n{_emit_py_stmt(VariantTerm(term.tag, lt.body), indent)}"
    return f"{pad}return {_emit_py_expr(term)}"


def emit_python(program: Program, synthesized: dict[str, LambdaTerm]) -> str:
    lines = ['"""Generated by inhabitc v0.1 — do not edit manually."""', ""]
    if program.externs:
        lines.append("def create_module(externs):")
        for ext in program.externs:
            lines.append(f'    {ext.name} = externs["{ext.name}"]')
        lines.append("")
        indent = 8
        prefix = "    "
    else:
        indent = 4
        prefix = ""

    for syn in program.synths:
        lam = synthesized[syn.name]
        ps = ", ".join(lam.params)
        lines.append(f"{prefix}# Synthesized from: synth {syn.name} : {syn.signature}")
        lines.append(f"{prefix}def {syn.name}({ps}):")
        lines.append(_emit_py_stmt(lam.body, indent=indent))
        lines.append("")

    if program.externs:
        ret_map = ", ".join(f'"{s.name}": {s.name}' for s in program.synths)
        lines.append(f"    return {{{ret_map}}}")

    return "\n".join(lines) + "\n"
