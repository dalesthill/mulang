"""Compiler pipeline: parse -> resolve types -> synthesize proofs -> emit code."""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from .parser import parse, ParseError
from .lexer import LexError
from .ast_nodes import (
    Program, Type, UnitType, PrimType, NamedType, GenericType, PairType, RecordType,
    UnionVariant, UnionType, Param, ArrowType, DistinctType,
    LinearType, RefinedType, LambdaTerm,
)
from .solver import Solver, FnEntry, SynthesisError
from .stdlib import STD_TYPES, match_intrinsic


class CompileError(Exception):
    pass


@dataclass
class CompileResult:
    program: Program
    synthesized: dict[str, LambdaTerm]
    code: str
    target: str
    warnings: list[str] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)


def resolve_types(program: Program, warnings: list[str] | None = None) -> tuple[dict[str, Type], set[str]]:
    raw_map: dict[str, tuple[Type, bool, bool]] = {}
    linear_types: set[str] = set()
    for td in program.types:
        if td.is_linear:
            linear_types.add(td.name)
        raw_map[td.name] = (td.type, td.is_distinct, td.is_linear)

    memo: dict[str, Type] = {}
    visiting: set[str] = set()

    def res(t: Type) -> Type:
        if isinstance(t, (UnitType, PrimType, DistinctType, LinearType)):
            return t
        if isinstance(t, NamedType):
            if t.name in linear_types:
                return LinearType(t.name)
            if t.name not in raw_map:
                # Generic type variable (e.g. A, B, C)
                return t
            if t.name in memo:
                return memo[t.name]
            if t.name in visiting:
                raise CompileError(f"Recursive type alias '{t.name}' is not supported in v0.1.")
            visiting.add(t.name)
            body, is_distinct, _ = raw_map[t.name]
            resolved_body = res(body)
            visiting.remove(t.name)
            result = DistinctType(t.name, resolved_body) if is_distinct else resolved_body
            memo[t.name] = result
            return result
        if isinstance(t, GenericType):
            return GenericType(t.name, tuple(res(a) for a in t.args))
        if isinstance(t, PairType):
            return PairType(res(t.left), res(t.right))
        if isinstance(t, RecordType):
            return RecordType(tuple((k, res(v)) for k, v in t.fields))
        if isinstance(t, UnionType):
            return UnionType(tuple(
                UnionVariant(v.tag, res(v.payload) if v.payload else None)
                for v in t.variants
            ))
        if isinstance(t, ArrowType):
            return ArrowType(
                params=tuple(Param(res(p.type), p.name, p.linear) for p in t.params),
                ret=res(t.ret),
            )
        if isinstance(t, RefinedType):
            if warnings is not None:
                warnings.append(
                    f"Stage 2 refinement predicate '| {t.predicate}' parsed on '{t.var}' "
                    f"(Z3 solver not linked in v0.1; checked structurally)."
                )
            return RefinedType(t.var, res(t.base), t.predicate)
        return t

    resolved_map: dict[str, Type] = {}
    for td in program.types:
        if td.is_linear:
            resolved_map[td.name] = LinearType(td.name)
        else:
            resolved_map[td.name] = res(NamedType(td.name))

    return resolved_map, linear_types


def _resolve_arrow(sig: ArrowType, resolver) -> ArrowType:
    return ArrowType(
        params=tuple(Param(resolver(p.type), p.name, p.linear) for p in sig.params),
        ret=resolver(sig.ret),
    )


def compile_source(
    source: str,
    target: str = "container",
    allow_first: bool = False,
    max_depth: int = 7,
    crate_name: str = "muling_app",
) -> CompileResult:
    try:
        program = parse(source)
    except (LexError, ParseError) as exc:
        raise CompileError(str(exc)) from exc

    warnings: list[str] = []
    imported_std: set[str] = set()
    for imp in program.imports:
        if imp.module != "std":
            raise CompileError(f"Unknown module '{imp.module}' in import (only 'std' is built in).")
        for sym in imp.names:
            if sym not in STD_TYPES:
                raise CompileError(f"Unknown standard type '{sym}' in std library.")
            imported_std.add(sym)
    resolved_types, linear_types = resolve_types(program, warnings=warnings)

    def res_type(t: Type) -> Type:
        if isinstance(t, NamedType) and t.name in resolved_types:
            return res_type(resolved_types[t.name])
        if isinstance(t, GenericType):
            return GenericType(t.name, tuple(res_type(a) for a in t.args))
        if isinstance(t, PairType):
            return PairType(res_type(t.left), res_type(t.right))
        if isinstance(t, RecordType):
            return RecordType(tuple((k, res_type(v)) for k, v in t.fields))
        if isinstance(t, UnionType):
            return UnionType(tuple(
                UnionVariant(v.tag, res_type(v.payload) if v.payload else None)
                for v in t.variants
            ))
        if isinstance(t, ArrowType):
            return ArrowType(
                params=tuple(Param(res_type(p.type), p.name, p.linear) for p in t.params),
                ret=res_type(t.ret),
            )
        if isinstance(t, RefinedType):
            return res_type(t.base)
        return t

    # Register externs as available functions
    env_fns: list[FnEntry] = []
    for ext in program.externs:
        ext_sig = _resolve_arrow(ext.signature, res_type)
        env_fns.append(FnEntry(ext.name, ext_sig))

    synthesized: dict[str, LambdaTerm] = {}
    for syn in program.synths:
        syn_sig = _resolve_arrow(syn.signature, res_type)
        # Try pre-verified `std` intrinsic lowering before Stage 1 proof search
        intrinsic = match_intrinsic(syn.name, syn_sig, syn.cost_bound, imported_std)
        if intrinsic is not None:
            synthesized[syn.name] = intrinsic
            env_fns.append(FnEntry(syn.name, syn_sig))
            continue
        solver = Solver(
            env_functions=env_fns,
            linear_types=linear_types,
            max_depth=max_depth,
            max_proofs=2,
        )
        try:
            lam = solver.synthesize(syn.name, syn_sig, allow_first=allow_first)
        except SynthesisError as exc:
            raise CompileError(str(exc)) from exc
        synthesized[syn.name] = lam
        # Make synthesized function available to downstream synths!
        env_fns.append(FnEntry(syn.name, syn_sig))

    from .codegen import emit_rust, emit_typescript, emit_javascript, emit_python, emit_container_bundle, emit_github_actions

    files: dict[str, str] = {}
    if target == "container":
        files = emit_container_bundle(program, synthesized, resolved_types, crate_name=crate_name)
        code = files["Dockerfile"]
    elif target == "rs":
        code = emit_rust(program, synthesized, resolved_types)
    elif target == "ts":
        code = emit_typescript(program, synthesized, resolved_types)
    elif target == "js":
        code = emit_javascript(program, synthesized)
    elif target == "py":
        code = emit_python(program, synthesized)
    elif target == "gha":
        code = emit_github_actions(program, synthesized, resolved_types)
    else:
        raise CompileError(f"Unknown target '{target}'. Choose one of: container, rs, ts, js, py, gha.")

    return CompileResult(
        program=program,
        synthesized=synthesized,
        code=code,
        target=target,
        warnings=warnings,
        files=files,
    )


def compile_file(
    path: str | Path,
    target: str = "container",
    allow_first: bool = False,
    max_depth: int = 7,
) -> CompileResult:
    src = Path(path).read_text(encoding="utf-8")
    return compile_source(src, target=target, allow_first=allow_first, max_depth=max_depth, crate_name=Path(path).stem)
