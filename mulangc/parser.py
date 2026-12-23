"""Recursive-descent parser for Inhabit (.inh) source files."""

from __future__ import annotations
from .lexer import Token, tokenize
from .ast_nodes import (
    Type, UnitType, PrimType, NamedType, GenericType, PairType, RecordType,
    UnionVariant, UnionType, Param, ArrowType, RefinedType,
    ImportDecl, TypeDecl, ExternDecl, SynthDecl, Program,
)

PRIMITIVES = {"Int", "String", "Bool", "Float"}


class ParseError(Exception):
    def __init__(self, message: str, token: Token):
        super().__init__(f"Line {token.line}, col {token.col}: {message}")
        self.token = token


class Parser:
    def __init__(self, source: str):
        self.source = source
        self.tokens = tokenize(source)
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def expect(self, kind: str, msg: str | None = None) -> Token:
        tok = self.peek()
        if tok.kind != kind:
            raise ParseError(msg or f"Expected {kind}, got {tok.kind} ({tok.value!r})", tok)
        return self.advance()

    def parse_program(self) -> Program:
        prog = Program()
        while self.peek().kind != "EOF":
            tok = self.peek()
            if tok.kind == "IMPORT":
                prog.imports.append(self.parse_import_decl())
            elif tok.kind == "LINEAR":
                self.advance()
                self.expect("TYPE", "Expected 'type' after 'linear'")
                name = self.expect("IDENT", "Expected linear type name")
                prog.types.append(TypeDecl(
                    name=name.value,
                    type=NamedType(name.value),
                    is_linear=True,
                    line=tok.line,
                ))
            elif tok.kind == "TYPE":
                prog.types.append(self.parse_type_decl())
            elif tok.kind == "EXTERN":
                prog.externs.append(self.parse_extern_decl())
            elif tok.kind == "SYNTH":
                prog.synths.append(self.parse_synth_decl())
            else:
                raise ParseError(f"Unexpected top-level token {tok.value!r}", tok)
            if self.peek().kind == "SEMI":
                self.advance()
        return prog

    def parse_type_decl(self) -> TypeDecl:
        kw = self.expect("TYPE")
        name = self.expect("IDENT", "Expected type name")
        # Optional dependent type parameter list: `type Foo(a: T, b: U) = ...`
        if self.peek().kind == "LPAREN":
            self.advance()
            while self.peek().kind not in ("RPAREN", "EOF"):
                self.advance()
            self.expect("RPAREN", "Expected ')' to close type parameters")
        self.expect("EQ", "Expected '=' in type declaration")
        if self.peek().kind == "DISTINCT":
            self.advance()
            base = self.parse_type()
            return TypeDecl(name=name.value, type=base, is_distinct=True, line=kw.line)
        t = self.parse_type()
        return TypeDecl(name=name.value, type=t, line=kw.line)

    def parse_extern_decl(self) -> ExternDecl:
        kw = self.expect("EXTERN")
        name = self.expect("IDENT", "Expected extern function name")
        self.expect("COLON", "Expected ':' after extern name")
        sig = self.parse_signature()
        return ExternDecl(name=name.value, signature=sig, line=kw.line)

    def parse_import_decl(self) -> ImportDecl:
        kw = self.expect("IMPORT")
        mod = self.expect("IDENT", "Expected module name after 'import'").value
        self.expect("DOT", "Expected '.' after module name in import")
        self.expect("LBRACE", "Expected '{' in import list")
        names: list[str] = []
        while self.peek().kind != "RBRACE":
            names.append(self.expect("IDENT", "Expected imported symbol name").value)
            if self.peek().kind == "COMMA":
                self.advance()
            else:
                break
        self.expect("RBRACE", "Expected '}' to close import list")
        return ImportDecl(module=mod, names=tuple(names), line=kw.line)

    def parse_synth_decl(self) -> SynthDecl:
        kw = self.expect("SYNTH")
        name = self.expect("IDENT", "Expected synth function name")
        self.expect("COLON", "Expected ':' after synth name")
        sig = self.parse_signature()
        cost_bound = None
        if self.peek().kind == "WITHIN":
            self.advance()
            cost_bound = self.parse_atom()
            if isinstance(cost_bound, _VariantAtom):
                cost_bound = GenericType(cost_bound.tag, (cost_bound.payload,))
        return SynthDecl(name=name.value, signature=sig, cost_bound=cost_bound, line=kw.line)

    def parse_signature(self) -> ArrowType:
        t = self.parse_type()
        if isinstance(t, ArrowType):
            return t
        # Allow bare value synth/extern? Treat as 0-arg thunk only if explicit () -> T
        raise ParseError(f"Expected function type with '->', got {t}", self.peek())

    def parse_type(self) -> Type:
        return self.parse_arrow()

    def parse_arrow(self) -> Type:
        # Handle `(param, ...) -> ret` directly
        if self.peek().kind == "LPAREN":
            saved = self.pos
            params = self._try_parse_param_list()
            if params is not None and self.peek().kind == "ARROW":
                self.advance()
                ret = self.parse_arrow()
                return ArrowType(params=tuple(params), ret=ret)
            self.pos = saved

        # Handle `once T -> ret`
        if self.peek().kind == "ONCE":
            self.advance()
            t = self.parse_union()
            self.expect("ARROW", "Expected '->' after 'once' parameter")
            ret = self.parse_arrow()
            return ArrowType(params=(Param(type=t, linear=True),), ret=ret)

        left = self.parse_union()
        if self.peek().kind == "ARROW":
            self.advance()
            ret = self.parse_arrow()
            if isinstance(left, PairType):
                # Keep single-pair parameter vs multi-param consistent:
                # `((A, B) -> C)` already goes through _try_parse_param_list,
                # so bare `(A, B) -> C` does too.
                return ArrowType(params=(Param(type=left),), ret=ret)
            return ArrowType(params=(Param(type=left),), ret=ret)
        return left

    def _try_parse_param_list(self) -> list[Param] | None:
        if self.peek().kind != "LPAREN":
            return None
        self.advance()
        if self.peek().kind == "RPAREN":
            self.advance()
            return []
        params: list[Param] = []
        while True:
            try:
                is_linear = False
                if self.peek().kind == "ONCE":
                    is_linear = True
                    self.advance()
                pname = None
                if self.peek().kind == "IDENT" and self.peek(1).kind == "COLON":
                    pname = self.advance().value
                    self.advance()
                ptype = self.parse_type()
                params.append(Param(type=ptype, name=pname, linear=is_linear))
            except ParseError:
                return None
            if self.peek().kind == "COMMA":
                self.advance()
                if self.peek().kind == "RPAREN":
                    self.advance()
                    return params
                continue
            if self.peek().kind == "RPAREN":
                self.advance()
                return params
            return None

    def parse_union(self) -> Type:
        # Optional leading `|`
        has_leading_pipe = False
        if self.peek().kind == "PIPE":
            has_leading_pipe = True
            self.advance()

        first = self.parse_atom()
        if not has_leading_pipe and self.peek().kind != "PIPE":
            if isinstance(first, _VariantAtom):
                return NamedType(first.tag)
            return first

        variants = [self._to_variant(first)]
        while self.peek().kind == "PIPE":
            self.advance()
            nxt = self.parse_atom()
            variants.append(self._to_variant(nxt))
        return UnionType(variants=tuple(variants))

    def _to_variant(self, t: Type) -> UnionVariant:
        # When written as `Tag(Payload)`, parse_atom records it specially
        if isinstance(t, _VariantAtom):
            return UnionVariant(tag=t.tag, payload=t.payload)
        if isinstance(t, (NamedType, PrimType, GenericType)):
            return UnionVariant(tag=t.name, payload=None)
        raise ParseError(f"Union variant must be a tag or Tag(Type), got {t}", self.peek())

    def parse_atom(self) -> Type:
        tok = self.peek()

        # Unit `()` or Pair `(A, B)` or parenthesized type `(T)`
        if tok.kind == "LPAREN":
            self.advance()
            if self.peek().kind == "RPAREN":
                self.advance()
                return UnitType()
            first = self.parse_type()
            if self.peek().kind == "COMMA":
                self.advance()
                second = self.parse_type()
                while self.peek().kind == "COMMA":
                    self.advance()
                    nxt = self.parse_type()
                    second = PairType(left=second, right=nxt)
                self.expect("RPAREN", "Expected ')' to close pair type")
                return PairType(left=first, right=second)
            self.expect("RPAREN", "Expected ')'")
            return first

        # Record `{ a: T, b: U }` OR Refinement `{ x: Base | pred }`
        if tok.kind == "LBRACE":
            return self.parse_record_or_refinement()

        # Identifier (primitive, named type, Generic<...>, or Tag(Payload))
        if tok.kind == "IDENT":
            ident = self.advance().value
            # Generic type application: Sorted<Int>, IndexIn<arr, target>
            if self.peek().kind == "OP" and self.peek().value == "<":
                self.advance()
                gargs: list[Type] = []
                while True:
                    gargs.append(self.parse_type())
                    if self.peek().kind == "COMMA":
                        self.advance()
                        continue
                    break
                close = self.peek()
                if close.kind != "OP" or close.value != ">":
                    raise ParseError(f"Expected '>' to close generic type {ident}", close)
                self.advance()
                return GenericType(name=ident, args=tuple(gargs))
            if self.peek().kind == "LPAREN":
                self.advance()
                if self.peek().kind == "RPAREN":
                    self.advance()
                    return _VariantAtom(tag=ident, payload=UnitType())
                payload = self.parse_type()
                while self.peek().kind == "COMMA":
                    self.advance()
                    nxt = self.parse_type()
                    payload = PairType(left=payload, right=nxt)
                self.expect("RPAREN", "Expected ')' after union variant payload")
                return _VariantAtom(tag=ident, payload=payload)
            if ident in PRIMITIVES:
                return PrimType(ident)
            return NamedType(ident)

        raise ParseError(f"Expected type expression, got {tok.value!r}", tok)

    def parse_record_or_refinement(self) -> Type:
        self.expect("LBRACE")
        if self.peek().kind == "RBRACE":
            self.advance()
            return RecordType(fields=())

        first_name = self.expect("IDENT", "Expected field or refinement variable name").value
        self.expect("COLON", "Expected ':' after field name")
        first_type = self.parse_atom()

        # Refinement type: `{ x: Int | x >= 0 }`
        if self.peek().kind == "PIPE":
            self.advance()
            start_tok = self.peek()
            # Scan raw source until matching `}`
            depth = 1
            while self.peek().kind != "EOF" and depth > 0:
                if self.peek().kind == "LBRACE":
                    depth += 1
                elif self.peek().kind == "RBRACE":
                    depth -= 1
                    if depth == 0:
                        break
                self.advance()
            end_tok = self.expect("RBRACE", "Expected '}' to close refinement type")
            pred = self._slice_between(start_tok, end_tok).strip()
            return RefinedType(var=first_name, base=first_type, predicate=pred)

        fields = [(first_name, first_type)]
        while self.peek().kind == "COMMA":
            self.advance()
            if self.peek().kind == "RBRACE":
                break
            fname = self.expect("IDENT", "Expected field name").value
            self.expect("COLON", "Expected ':' after field name")
            ftype = self.parse_type()
            fields.append((fname, ftype))

        self.expect("RBRACE", "Expected '}' to close record type")
        return RecordType(fields=tuple(fields))

    def _slice_between(self, start: Token, end: Token) -> str:
        # Compute character offsets from (line, col)
        lines = self.source.splitlines(keepends=True)

        def offset(tok: Token) -> int:
            return sum(len(lines[i]) for i in range(tok.line - 1)) + (tok.col - 1)

        return self.source[offset(start):offset(end)]


class _VariantAtom(Type):
    """Internal helper while parsing `Tag(Payload)` inside a union."""

    def __init__(self, tag: str, payload: Type):
        self.tag = tag
        self.payload = payload

    def key(self) -> str:
        return f"vatom:{self.tag}({self.payload.key()})"


def parse(source: str) -> Program:
    return Parser(source).parse_program()
