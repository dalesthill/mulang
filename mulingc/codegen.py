"""Code generators for Muling: emits TypeScript, JavaScript, and Python."""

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
    lines = ["// Generated by mulingc v0.1 — do not edit manually.", ""]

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
    lines = ["// Generated by mulingc v0.1 — do not edit manually.", ""]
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
    lines = ['"""Generated by mulingc v0.1 — do not edit manually."""', ""]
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


# ---------------------------------------------------------------------------
# Rust emitter — zero-copy, move-semantic linear capability tokens, static dispatch
# ---------------------------------------------------------------------------

def _rs_snake(name: str) -> str:
    out = []
    for i, ch in enumerate(name):
        if ch.isupper() and i > 0 and name[i - 1].islower():
            out.append("_")
        out.append(ch.lower())
    return "".join(out)


def _rs_type(t: Type) -> str:
    if isinstance(t, UnitType):
        return "()"
    if isinstance(t, PrimType):
        return {"Int": "i64", "Float": "f64", "String": "String", "Bool": "bool"}.get(t.name, t.name)
    if isinstance(t, (DistinctType, LinearType, NamedType)):
        return t.name
    if isinstance(t, RefinedType):
        return _rs_type(t.base)
    if isinstance(t, GenericType):
        if t.name in ("Sorted", "NonEmpty", "Unique") and len(t.args) == 1:
            return f"&[{_rs_type(t.args[0])}]"
        if t.name == "IndexIn":
            return "usize"
        if t.name == "Absent":
            return "()"
        if t.name == "Option" and len(t.args) == 1:
            return f"Option<{_rs_type(t.args[0])}>"
        if t.name == "Email":
            return "String"
        if t.name == "Uuid":
            return "String"
        if t.name == "Cents":
            return "i64"
        if t.name == "Percent":
            return "u8"
        return t.name
    if isinstance(t, PairType):
        return f"({_rs_type(t.left)}, {_rs_type(t.right)})"
    if isinstance(t, RecordType):
        # Inline anonymous record rendered as tuple of fields in Rust
        return "(" + ", ".join(_rs_type(v) for _, v in t.fields) + ")"
    if isinstance(t, UnionType):
        return "/* union */ ()"
    if isinstance(t, ArrowType):
        ps = ", ".join(_rs_type(p.type) for p in t.params)
        return f"impl Fn({ps}) -> {_rs_type(t.ret)}"
    return "()"


def _rs_is_copy_or_slice(t: Type, resolved_types: dict[str, Type]) -> bool:
    if isinstance(t, UnitType):
        return True
    if isinstance(t, PrimType):
        return t.name in ("Int", "Float", "Bool")
    if isinstance(t, GenericType):
        if t.name in ("Sorted", "NonEmpty", "Unique"):
            return True
        if t.name in ("IndexIn", "Absent"):
            return True
    if isinstance(t, NamedType):
        if t.name in ("Cents", "Percent"):
            return True
        rt = resolved_types.get(t.name)
        if rt is not None and not isinstance(rt, (DistinctType, LinearType)):
            return _rs_is_copy_or_slice(rt, resolved_types)
    if isinstance(t, RefinedType):
        return _rs_is_copy_or_slice(t.base, resolved_types)
    return False


def _rs_is_borrowed_param(pt: Type, is_linear: bool, resolved_types: dict[str, Type]) -> bool:
    if is_linear or isinstance(pt, LinearType):
        return False
    if isinstance(pt, NamedType) and isinstance(resolved_types.get(pt.name), LinearType):
        return False
    if isinstance(pt, ArrowType):
        return False
    if _rs_is_copy_or_slice(pt, resolved_types):
        return False
    return True


def _rs_param_type(pt: Type, is_linear: bool, resolved_types: dict[str, Type]) -> str:
    base = _rs_type(pt)
    if _rs_is_borrowed_param(pt, is_linear, resolved_types):
        return f"&{base}"
    return base


def _rs_expr(term: Term, union_names: dict[str, str] | None = None, cur_ret_name: str = "") -> str:
    if isinstance(term, VarTerm):
        return term.name
    if isinstance(term, UnitTerm):
        return "()"
    if isinstance(term, FieldTerm):
        return f"{_rs_expr(term.target, union_names, cur_ret_name)}.{term.field}"
    if isinstance(term, FstTerm):
        return f"{_rs_expr(term.target, union_names, cur_ret_name)}.0"
    if isinstance(term, SndTerm):
        return f"{_rs_expr(term.target, union_names, cur_ret_name)}.1"
    if isinstance(term, PairTerm):
        return f"({_rs_expr(term.left, union_names, cur_ret_name)}, {_rs_expr(term.right, union_names, cur_ret_name)})"
    if isinstance(term, RecordTerm):
        inner = ", ".join(f"{k}: {_rs_expr(v, union_names, cur_ret_name)}" for k, v in term.fields)
        return f"{{ {inner} }}"
    if isinstance(term, VariantTerm):
        enum_prefix = f"{cur_ret_name}::" if cur_ret_name else ""
        if term.payload is None:
            return f"{enum_prefix}{term.tag}"
        return f"{enum_prefix}{term.tag}({_rs_expr(term.payload, union_names, cur_ret_name)})"
    if isinstance(term, CallTerm):
        fn = _rs_snake(term.fn)
        args = ", ".join(_rs_expr(a, union_names, cur_ret_name) for a in term.args)
        return f"externs.{fn}({args})"
    if isinstance(term, LambdaTerm):
        ps = ", ".join(term.params)
        return f"|{ps}| {_rs_expr(term.body, union_names, cur_ret_name)}"
    if isinstance(term, (LetTerm, MatchTerm)):
        return "{\n" + _rs_stmt(term, 8, union_names, cur_ret_name) + "\n    }"
    return "()"


def _rs_stmt(
    term: Term,
    indent: int = 4,
    union_names: dict[str, str] | None = None,
    cur_ret_name: str = "",
    local_callables: set[str] | None = None,
    extern_names: set[str] | None = None,
    extern_ret_types: dict[str, str] | None = None,
    extern_borrow_flags: dict[str, list[bool]] | None = None,
    var_types: dict[str, str] | None = None,
    borrowed_vars: set[str] | None = None,
) -> str:
    pad = " " * indent
    lc = local_callables or set()
    en = extern_names or set()
    ert = extern_ret_types or {}
    ebf = extern_borrow_flags or {}
    vt = var_types or {}
    bv = borrowed_vars or set()

    def call_arg_expr(a: Term, wants_borrow: bool) -> str:
        rendered = expr(a)
        if wants_borrow:
            if isinstance(a, VarTerm) and a.name in bv:
                return rendered
            return f"&{rendered}"
        return rendered

    def expr(t: Term) -> str:
        if isinstance(t, CallTerm) and t.fn in lc and t.fn not in en:
            args = ", ".join(expr(a) for a in t.args)
            return f"{t.fn}({args})"
        if isinstance(t, CallTerm) and t.fn in en:
            flags = ebf.get(t.fn, [False] * len(t.args))
            args = ", ".join(
                call_arg_expr(a, flags[i] if i < len(flags) else False)
                for i, a in enumerate(t.args)
            )
            return f"externs.{_rs_snake(t.fn)}({args})"
        if isinstance(t, VariantTerm):
            ep = f"{cur_ret_name}::" if cur_ret_name else ""
            if t.payload is None:
                return f"{ep}{t.tag}"
            return f"{ep}{t.tag}({expr(t.payload)})"
        if isinstance(t, PairTerm):
            return f"({expr(t.left)}, {expr(t.right)})"
        if isinstance(t, FieldTerm):
            return f"{expr(t.target)}.{t.field}"
        if isinstance(t, FstTerm):
            return f"{expr(t.target)}.0"
        if isinstance(t, SndTerm):
            return f"{expr(t.target)}.1"
        if isinstance(t, LambdaTerm):
            ps = ", ".join(t.params)
            if isinstance(t.body, (LetTerm, MatchTerm)):
                return (
                    f"move |{ps}| {{\n"
                    + _rs_stmt(t.body, indent + 4, union_names, cur_ret_name, lc, en, ert, ebf, vt, bv)
                    + f"\n{pad}}}"
                )
            return f"move |{ps}| {expr(t.body)}"
        if isinstance(t, (LetTerm, MatchTerm)):
            return (
                "{\n"
                + _rs_stmt(t, indent + 4, union_names, cur_ret_name, lc, en, ert, ebf, vt, bv)
                + f"\n{pad}}}"
            )
        return _rs_expr(t, union_names, cur_ret_name)

    if isinstance(term, LetTerm):
        nxt_lc = set(lc)
        nxt_vt = dict(vt)
        if isinstance(term.value, CallTerm):
            if term.name.startswith("fn"):
                nxt_lc.add(term.name)
            if term.value.fn in ert:
                nxt_vt[term.name] = ert[term.value.fn]
        return (
            f"{pad}let {term.name} = {expr(term.value)};\n"
            + _rs_stmt(term.body, indent, union_names, cur_ret_name, nxt_lc, en, ert, ebf, nxt_vt, bv)
        )

    if isinstance(term, MatchTerm):
        scrut = expr(term.scrutinee)
        scrut_enum = vt.get(scrut, "")
        if not scrut_enum and isinstance(term.scrutinee, CallTerm) and term.scrutinee.fn in ert:
            scrut_enum = ert[term.scrutinee.fn]
        lines = [f"{pad}match {scrut} {{"]
        for br in term.branches:
            enum_name = scrut_enum or (union_names or {}).get(br.tag, "")
            qual = f"{enum_name}::" if enum_name else ""
            if br.var_name:
                lines.append(f"{pad}    {qual}{br.tag}({br.var_name}) => {{")
            else:
                lines.append(f"{pad}    {qual}{br.tag} => {{")
            lines.append(_rs_stmt(br.body, indent + 8, union_names, cur_ret_name, lc, en, ert, ebf, vt, bv))
            lines.append(f"{pad}    }}")
        lines.append(f"{pad}}}")
        return "\n".join(lines)

    if isinstance(term, IntrinsicTerm):
        if term.kind == "binary_search":
            arr = expr(term.args[0])
            target = expr(term.args[1])
            ep = f"{cur_ret_name}::" if cur_ret_name else ""
            return "\n".join([
                f"{pad}let mut lo: usize = 0;",
                f"{pad}let mut hi: usize = {arr}.len();",
                f"{pad}while lo < hi {{",
                f"{pad}    let mid = lo + (hi - lo) / 2;",
                f"{pad}    if {arr}[mid] == {target} {{",
                f"{pad}        return {ep}Found(mid);",
                f"{pad}    }}",
                f"{pad}    if {arr}[mid] < {target} {{",
                f"{pad}        lo = mid + 1;",
                f"{pad}    }} else {{",
                f"{pad}        hi = mid;",
                f"{pad}    }}",
                f"{pad}}}",
                f"{pad}{ep}NotFound(())",
            ])
        if term.kind == "nonempty_head":
            return f"{pad}{expr(term.args[0])}[0]"

    return f"{pad}{expr(term)}"


def emit_rust(program: Program, synthesized: dict[str, LambdaTerm], resolved_types: dict[str, Type]) -> str:
    lines = [
        "// Generated by mulingc v0.1 — do not edit manually.",
        "// Linear capability tokens omit Clone/Copy so Rust enforces single-use natively.",
        "// Unrestricted parameters are borrowed (&T); only `once` capability tokens move.",
        "",
    ]

    # Emit stdlib type aliases when imported so generated Rust compiles with zero external crates
    std_alias_map = {
        "Email": "String",
        "Uuid": "String",
        "Cents": "i64",
        "Percent": "u8",
    }
    emitted_aliases: set[str] = set()
    for imp in program.imports:
        if imp.module == "std":
            for sym in imp.names:
                if sym in std_alias_map and sym not in emitted_aliases:
                    lines.append(f"pub type {sym} = {std_alias_map[sym]};")
                    emitted_aliases.add(sym)
    if emitted_aliases:
        lines.append("")

    extern_names = {e.name for e in program.externs}
    extern_ret_types: dict[str, str] = {}
    extern_borrow_flags: dict[str, list[bool]] = {}
    for ext in program.externs:
        if isinstance(ext.signature.ret, NamedType):
            extern_ret_types[ext.name] = ext.signature.ret.name
        extern_borrow_flags[ext.name] = [
            _rs_is_borrowed_param(p.type, p.linear, resolved_types)
            for p in ext.signature.params
        ]

    # Track union variant tags as a fallback when a scrutinee type isn't bound directly
    union_names: dict[str, str] = {}
    tag_counts: dict[str, int] = {}
    for td in program.types:
        if isinstance(td.type, UnionType):
            for v in td.type.variants:
                tag_counts[v.tag] = tag_counts.get(v.tag, 0) + 1
                union_names[v.tag] = td.name
    unique_union_names = {tag: name for tag, name in union_names.items() if tag_counts[tag] == 1}

    # Map each type declaration name to its generated Rust definition
    for td in program.types:
        rt = resolved_types[td.name]
        if td.is_linear:
            # No Clone, no Copy -> Rust move checker enforces `once` at compile time!
            lines.append("#[derive(Debug)]")
            lines.append(f"pub struct {td.name};")
            lines.append("")
        elif td.is_distinct:
            base_t = rt.base if isinstance(rt, DistinctType) else td.type
            if isinstance(base_t, RecordType):
                lines.append("#[derive(Debug, Clone)]")
                lines.append(f"pub struct {td.name} {{")
                for fk, ft in base_t.fields:
                    lines.append(f"    pub {fk}: {_rs_type(ft)},")
                lines.append("}")
            else:
                lines.append("#[derive(Debug, Clone, PartialEq, Eq)]")
                lines.append(f"pub struct {td.name}(pub {_rs_type(base_t)});")
            lines.append("")
        elif isinstance(td.type, RecordType):
            lines.append("#[derive(Debug, Clone)]")
            lines.append(f"pub struct {td.name} {{")
            for fk, ft in td.type.fields:
                lines.append(f"    pub {fk}: {_rs_type(ft)},")
            lines.append("}")
            lines.append("")
        elif isinstance(td.type, UnionType):
            lines.append("#[derive(Debug)]")
            lines.append(f"pub enum {td.name} {{")
            for v in td.type.variants:
                if v.payload is None:
                    lines.append(f"    {v.tag},")
                else:
                    lines.append(f"    {v.tag}({_rs_type(v.payload)}),")
            lines.append("}")
            lines.append("")

    # Build trait Externs with static dispatch (`E: Externs`) for zero-overhead calls
    if program.externs:
        lines.append("pub trait Externs {")
        for ext in program.externs:
            ps = ", ".join(
                f"{p.name or f'arg{i}'}: {_rs_param_type(p.type, p.linear, resolved_types)}"
                for i, p in enumerate(ext.signature.params)
            )
            ret = _rs_type(ext.signature.ret)
            self_arg = "&self, " if ps else "&self"
            lines.append(f"    fn {_rs_snake(ext.name)}({self_arg}{ps}) -> {ret};")
        lines.append("}")
        lines.append("")

    # Emit synthesized functions
    for syn in program.synths:
        lam = synthesized[syn.name]
        fn_name = _rs_snake(syn.name)
        ret_type = _rs_type(syn.signature.ret)
        ret_name = syn.signature.ret.name if isinstance(syn.signature.ret, NamedType) else ""

        # Collect generic type vars (single uppercase letters like A, B, C)
        generics: list[str] = []
        def collect_vars(t: Type) -> None:
            if isinstance(t, NamedType) and t.name not in resolved_types and len(t.name) == 1 and t.name.isupper():
                if t.name not in generics:
                    generics.append(t.name)
            elif isinstance(t, PairType):
                collect_vars(t.left); collect_vars(t.right)
            elif isinstance(t, ArrowType):
                for p in t.params: collect_vars(p.type)
                collect_vars(t.ret)
        collect_vars(syn.signature)

        gen_params = list(generics)
        if program.externs:
            gen_params.append("E: Externs")
        gen_str = f"<{', '.join(gen_params)}>" if gen_params else ""

        ps = []
        if program.externs:
            ps.append("externs: &E")
        local_callables: set[str] = set()
        borrowed_vars: set[str] = set()
        for i, pname in enumerate(lam.params):
            p = syn.signature.params[i]
            if isinstance(p.type, ArrowType):
                local_callables.add(pname)
            if _rs_is_borrowed_param(p.type, p.linear, resolved_types):
                borrowed_vars.add(pname)
            ps.append(f"{pname}: {_rs_param_type(p.type, p.linear, resolved_types)}")

        lines.append(f"// Synthesized from: synth {syn.name} : {syn.signature}")
        lines.append(f"pub fn {fn_name}{gen_str}({', '.join(ps)}) -> {ret_type} {{")
        lines.append(
            _rs_stmt(
                lam.body,
                indent=4,
                union_names=unique_union_names,
                cur_ret_name=ret_name,
                local_callables=local_callables,
                extern_names=extern_names,
                extern_ret_types=extern_ret_types,
                extern_borrow_flags=extern_borrow_flags,
                var_types={},
                borrowed_vars=borrowed_vars,
            )
        )
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def emit_container_bundle(
    program: Program,
    synthesized: dict[str, LambdaTerm],
    resolved_types: dict[str, Type],
    crate_name: str = "muling_app",
) -> dict[str, str]:
    """Emit a self-contained static-musl Rust -> FROM scratch container build bundle."""
    safe_name = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in crate_name.lower()).strip("_") or "muling_app"
    lib_rs = emit_rust(program, synthesized, resolved_types)

    cargo_toml = f"""[package]
name = "{safe_name}"
version = "0.1.0"
edition = "2021"

[profile.release]
opt-level = "z"
lto = true
codegen-units = 1
strip = true
"""

    dockerfile = f"""# Generated by mulingc v0.1 — static musl build into a zero-tooling scratch image.
FROM rust:1.83-alpine AS builder
RUN apk add --no-cache musl-dev
WORKDIR /src
COPY Cargo.toml ./
COPY src ./src
RUN cargo build --release --target x86_64-unknown-linux-musl

FROM scratch
COPY --from=builder /src/target/x86_64-unknown-linux-musl/release/{safe_name} /app
ENTRYPOINT ["/app"]
"""

    dockerignore = """target/
.git/
"""

    synth_names = ", ".join(syn.name for syn in program.synths) or "none"
    main_rs = f"""// Generated by mulingc v0.1 — entrypoint wrapper for container execution.
// Synthesized operations available in {safe_name}: {synth_names}
fn main() {{
    println!("{safe_name} container ready (synthesized: {synth_names})");
}}
"""

    return {
        "Dockerfile": dockerfile,
        ".dockerignore": dockerignore,
        "Cargo.toml": cargo_toml,
        "src/lib.rs": lib_rs,
        "src/main.rs": main_rs,
    }


def _extract_linear_chain(term: Term, out: list[str]) -> None:
    """Walk the happy-path branch of a synthesized term to extract ordered extern calls."""
    if isinstance(term, LetTerm):
        if isinstance(term.value, CallTerm):
            out.append(term.value.fn)
        _extract_linear_chain(term.body, out)
    elif isinstance(term, MatchTerm):
        if term.branches:
            # First branch in Muling union defs is conventionally the success/happy path
            _extract_linear_chain(term.branches[0].body, out)
    elif isinstance(term, VariantTerm):
        if term.payload is not None:
            _extract_linear_chain(term.payload, out)
    elif isinstance(term, CallTerm):
        out.append(term.fn)


def emit_github_actions(
    program: Program,
    synthesized: dict[str, LambdaTerm],
    resolved_types: dict[str, Type],
) -> str:
    """Emit a least-privilege GitHub Actions workflow YAML derived from synthesized proof order."""
    def kebab(name: str) -> str:
        return _rs_snake(name).replace("_", "-")

    lines = [
        "# Generated by mulingc v0.1 — do not edit manually.",
        "# Job DAG (`needs:`) is derived directly from linear capability dependencies.",
        "name: Muling Synthesized Workflow",
        "",
        "on:",
        "  workflow_dispatch:",
        "",
        "permissions:",
        "  contents: read",
        "",
        "jobs:",
    ]

    for syn in program.synths:
        steps: list[str] = []
        _extract_linear_chain(synthesized[syn.name].body, steps)
        prev_job: str | None = None
        for step in steps:
            job_id = kebab(step)
            lines.append(f"  {job_id}:")
            lines.append("    runs-on: ubuntu-latest")
            if prev_job is not None:
                lines.append(f"    needs: [{prev_job}]")
            if "pr" in step.lower():
                lines.append("    permissions:")
                lines.append("      contents: write")
                lines.append("      pull-requests: write")
            lines.append("    steps:")
            lines.append("      - uses: actions/checkout@v4")
            lines.append(f"      - name: Run {step}")
            lines.append(f"        run: echo "Execute extern '{step}'"")
            lines.append("")
            prev_job = job_id

    return "\n".join(lines).rstrip() + "\n"
