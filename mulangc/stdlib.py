"""Standard Type Library (`std`) and pre-verified intrinsic lowering rules."""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
from .ast_nodes import (
    Type, PrimType, NamedType, GenericType, UnionType, ArrowType,
    LambdaTerm, VarTerm, IntrinsicTerm,
)


@dataclass(frozen=True)
class StdTypeSpec:
    name: str
    arity: int
    description: str
    category: str


STD_TYPES: dict[str, StdTypeSpec] = {
    # Collections & invariants
    "Sorted":   StdTypeSpec("Sorted",   1, "Array sorted in non-decreasing order", "collection"),
    "NonEmpty": StdTypeSpec("NonEmpty", 1, "Array guaranteed to have length >= 1", "collection"),
    "Unique":   StdTypeSpec("Unique",   1, "Array with no duplicate elements", "collection"),
    "Option":   StdTypeSpec("Option",   1, "Optional value: Some(T) | None", "collection"),
    # Witness / proof types
    "IndexIn":  StdTypeSpec("IndexIn",  2, "Proof that index i lies in arr and arr[i] == target", "proof"),
    "Absent":   StdTypeSpec("Absent",   2, "Proof that target does not appear anywhere in arr", "proof"),
    # Domain & unit types
    "Email":    StdTypeSpec("Email",    0, "Validated email address string", "domain"),
    "Uuid":     StdTypeSpec("Uuid",     0, "Canonical UUID string", "domain"),
    "Cents":    StdTypeSpec("Cents",    0, "Non-negative integer currency amount", "domain"),
    "Percent":  StdTypeSpec("Percent",  0, "Integer percentage in [0, 100]", "domain"),
    # Cost & complexity bounds
    "Const":    StdTypeSpec("Const",    0, "O(1) constant-time complexity bound", "cost"),
    "LogN":     StdTypeSpec("LogN",     1, "O(log n) logarithmic-time complexity bound", "cost"),
    "Linear":   StdTypeSpec("Linear",   1, "O(n) linear-time complexity bound", "cost"),
}


def _unwrap_generic_name(t: Type) -> Optional[str]:
    if isinstance(t, GenericType):
        return t.name
    if isinstance(t, NamedType):
        return t.name
    return None


def _is_sorted_int_array(t: Type) -> bool:
    return (
        isinstance(t, GenericType)
        and t.name == "Sorted"
        and len(t.args) == 1
        and isinstance(t.args[0], PrimType)
        and t.args[0].name == "Int"
    )


def _is_nonempty_array(t: Type) -> bool:
    return isinstance(t, GenericType) and t.name == "NonEmpty" and len(t.args) == 1


def _is_int(t: Type) -> bool:
    return isinstance(t, PrimType) and t.name == "Int"


def match_intrinsic(
    name: str,
    sig: ArrowType,
    cost_bound: Optional[Type],
    imported_std: set[str],
) -> Optional[LambdaTerm]:
    """Match a `synth` signature against pre-verified `std` intrinsic lowering rules.

    Returns a LambdaTerm wrapping an IntrinsicTerm when matched, otherwise None so
    compilation falls through to Stage 1 Curry-Howard proof search.
    """
    # Rule 1: binary_search — (arr: Sorted<Int>, target: Int) -> Found(IndexIn<...>) | NotFound(Absent<...>)
    if (
        len(sig.params) == 2
        and "Sorted" in imported_std
        and "IndexIn" in imported_std
        and "Absent" in imported_std
        and _is_sorted_int_array(sig.params[0].type)
        and _is_int(sig.params[1].type)
        and isinstance(sig.ret, UnionType)
        and len(sig.ret.variants) == 2
    ):
        tags = {v.tag: v.payload for v in sig.ret.variants}
        if "Found" in tags and "NotFound" in tags:
            found_ok = _unwrap_generic_name(tags["Found"]) == "IndexIn" if tags["Found"] else False
            absent_ok = _unwrap_generic_name(tags["NotFound"]) == "Absent" if tags["NotFound"] else False
            if found_ok and absent_ok:
                # If a cost bound is given, require LogN (or Linear)
                if cost_bound is not None:
                    cname = _unwrap_generic_name(cost_bound)
                    if cname not in ("LogN", "Linear"):
                        return None
                p0 = sig.params[0].name or "arr"
                p1 = sig.params[1].name or "target"
                return LambdaTerm(
                    params=(p0, p1),
                    body=IntrinsicTerm("binary_search", (VarTerm(p0), VarTerm(p1))),
                )

    # Rule 2: nonempty_head — (items: NonEmpty<T>) -> T
    if (
        len(sig.params) == 1
        and "NonEmpty" in imported_std
        and _is_nonempty_array(sig.params[0].type)
        and sig.params[0].type.args[0].key() == sig.ret.key()
    ):
        p0 = sig.params[0].name or "items"
        return LambdaTerm(
            params=(p0,),
            body=IntrinsicTerm("nonempty_head", (VarTerm(p0),)),
        )

    return None
