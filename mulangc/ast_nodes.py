"""AST definitions for Inhabit types, declarations, and synthesized proof terms."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

class Type:
    """Base class for all Inhabit type expressions."""

    def key(self) -> str:
        raise NotImplementedError


@dataclass(frozen=True)
class UnitType(Type):
    def key(self) -> str:
        return "()"

    def __str__(self) -> str:
        return "()"


@dataclass(frozen=True)
class PrimType(Type):
    name: str  # Int, String, Bool, Float

    def key(self) -> str:
        return f"prim:{self.name}"

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class NamedType(Type):
    name: str

    def key(self) -> str:
        return f"named:{self.name}"

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class GenericType(Type):
    """Parameterized type such as Sorted<Int> or IndexIn<arr, target>."""
    name: str
    args: tuple[Type, ...]

    def key(self) -> str:
        inner = ",".join(a.key() for a in self.args)
        return f"gen:{self.name}<{inner}>"

    def __str__(self) -> str:
        inner = ", ".join(str(a) for a in self.args)
        return f"{self.name}<{inner}>"


@dataclass(frozen=True)
class PairType(Type):
    left: Type
    right: Type

    def key(self) -> str:
        return f"pair({self.left.key()},{self.right.key()})"

    def __str__(self) -> str:
        return f"({self.left}, {self.right})"


@dataclass(frozen=True)
class RecordType(Type):
    fields: tuple[tuple[str, Type], ...]

    def key(self) -> str:
        inner = ",".join(f"{k}:{v.key()}" for k, v in self.fields)
        return f"rec({inner})"

    def __str__(self) -> str:
        inner = ", ".join(f"{k}: {v}" for k, v in self.fields)
        return f"{{ {inner} }}"


@dataclass(frozen=True)
class UnionVariant:
    tag: str
    payload: Optional[Type] = None

    def key(self) -> str:
        p = self.payload.key() if self.payload else "none"
        return f"{self.tag}:{p}"

    def __str__(self) -> str:
        return f"{self.tag}({self.payload})" if self.payload else self.tag


@dataclass(frozen=True)
class UnionType(Type):
    variants: tuple[UnionVariant, ...]

    def key(self) -> str:
        return "union(" + "|".join(v.key() for v in self.variants) + ")"

    def __str__(self) -> str:
        return " | ".join(str(v) for v in self.variants)


@dataclass(frozen=True)
class Param:
    type: Type
    name: Optional[str] = None
    linear: bool = False

    def key(self) -> str:
        lin = "once " if self.linear else ""
        return f"{lin}{self.type.key()}"

    def __str__(self) -> str:
        lin = "once " if self.linear else ""
        prefix = f"{self.name}: " if self.name else ""
        return f"{lin}{prefix}{self.type}"


@dataclass(frozen=True)
class ArrowType(Type):
    params: tuple[Param, ...]
    ret: Type

    def key(self) -> str:
        ps = ",".join(p.key() for p in self.params)
        return f"fn({ps})->{self.ret.key()}"

    def __str__(self) -> str:
        ps = ", ".join(str(p) for p in self.params)
        return f"({ps}) -> {self.ret}"


@dataclass(frozen=True)
class DistinctType(Type):
    """Nominal distinct wrapper around a base type (e.g. distinct String)."""
    name: str
    base: Type

    def key(self) -> str:
        return f"distinct:{self.name}"

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class LinearType(Type):
    """Opaque linear capability token that must be consumed exactly once."""
    name: str

    def key(self) -> str:
        return f"linear:{self.name}"

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class RefinedType(Type):
    """Base type annotated with an SMT predicate string (parsed for Stage 2)."""
    var: str
    base: Type
    predicate: str

    def key(self) -> str:
        return f"refined({self.var}:{self.base.key()}|{self.predicate})"

    def __str__(self) -> str:
        return f"{{ {self.var}: {self.base} | {self.predicate} }}"


# ---------------------------------------------------------------------------
# Top-level Declarations
# ---------------------------------------------------------------------------

@dataclass
class TypeDecl:
    name: str
    type: Type
    is_distinct: bool = False
    is_linear: bool = False
    line: int = 0


@dataclass
class ExternDecl:
    name: str
    signature: ArrowType
    line: int = 0


@dataclass
class ImportDecl:
    module: str
    names: tuple[str, ...]
    line: int = 0


@dataclass
class SynthDecl:
    name: str
    signature: ArrowType
    cost_bound: Optional[Type] = None
    line: int = 0


@dataclass
class Program:
    imports: list[ImportDecl] = field(default_factory=list)
    types: list[TypeDecl] = field(default_factory=list)
    externs: list[ExternDecl] = field(default_factory=list)
    synths: list[SynthDecl] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Proof Terms (Intermediate Representation emitted by the synthesizer)
# ---------------------------------------------------------------------------

class Term:
    def sig(self) -> str:
        """Canonical structural signature for deduplicating identical proofs."""
        raise NotImplementedError


@dataclass(frozen=True)
class VarTerm(Term):
    name: str

    def sig(self) -> str:
        return f"v({self.name})"


@dataclass(frozen=True)
class UnitTerm(Term):
    def sig(self) -> str:
        return "unit"


@dataclass(frozen=True)
class FieldTerm(Term):
    target: Term
    field: str

    def sig(self) -> str:
        return f"fld({self.target.sig()},{self.field})"


@dataclass(frozen=True)
class FstTerm(Term):
    target: Term

    def sig(self) -> str:
        return f"fst({self.target.sig()})"


@dataclass(frozen=True)
class SndTerm(Term):
    target: Term

    def sig(self) -> str:
        return f"snd({self.target.sig()})"


@dataclass(frozen=True)
class PairTerm(Term):
    left: Term
    right: Term

    def sig(self) -> str:
        return f"pair({self.left.sig()},{self.right.sig()})"


@dataclass(frozen=True)
class RecordTerm(Term):
    fields: tuple[tuple[str, Term], ...]

    def sig(self) -> str:
        return "rec(" + ",".join(f"{k}:{v.sig()}" for k, v in self.fields) + ")"


@dataclass(frozen=True)
class VariantTerm(Term):
    tag: str
    payload: Optional[Term] = None

    def sig(self) -> str:
        p = self.payload.sig() if self.payload else "none"
        return f"var({self.tag},{p})"


@dataclass(frozen=True)
class CallTerm(Term):
    fn: str
    args: tuple[Term, ...]

    def sig(self) -> str:
        return f"call({self.fn}," + ",".join(a.sig() for a in self.args) + ")"


@dataclass(frozen=True)
class LambdaTerm(Term):
    params: tuple[str, ...]
    body: Term

    def sig(self) -> str:
        return f"lam({','.join(self.params)}).{self.body.sig()}"


@dataclass(frozen=True)
class LetTerm(Term):
    name: str
    value: Term
    body: Term

    def sig(self) -> str:
        return f"let({self.name}={self.value.sig()}).{self.body.sig()}"


@dataclass(frozen=True)
class MatchBranch:
    tag: str
    var_name: Optional[str]
    body: Term

    def sig(self) -> str:
        v = self.var_name or "_"
        return f"{self.tag}({v})=>{self.body.sig()}"


@dataclass(frozen=True)
class MatchTerm(Term):
    scrutinee: Term
    branches: tuple[MatchBranch, ...]

    def sig(self) -> str:
        return f"match({self.scrutinee.sig()})[" + ";".join(b.sig() for b in self.branches) + "]"


@dataclass(frozen=True)
class IntrinsicTerm(Term):
    """Pre-verified lowering emitted by the standard type library."""
    kind: str
    args: tuple[Term, ...]

    def sig(self) -> str:
        return f"intrinsic({self.kind}," + ",".join(a.sig() for a in self.args) + ")"
