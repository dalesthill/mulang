"""Stage 1 synthesizer: Curry-Howard proof search with linear capability tokens.

Supports:
- Distinct nominal types, primitives, type variables
- Products / pairs `(A, B)` and named records `{ k: T, ... }`
- Tagged unions / sum types `A | B` with automatic exhaustive case splitting
- Extern & previously synthesized function applications
- Linear capability tokens (`once T`) enforced to be consumed EXACTLY once
- Ambiguity detection (distinguishes 0, 1, or >=2 distinct proofs)
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
from .ast_nodes import (
    Type, UnitType, PrimType, NamedType, PairType, RecordType,
    UnionVariant, UnionType, Param, ArrowType, DistinctType,
    LinearType, RefinedType,
    Term, VarTerm, UnitTerm, FieldTerm, FstTerm, SndTerm,
    PairTerm, RecordTerm, VariantTerm, CallTerm, LambdaTerm,
    LetTerm, MatchBranch, MatchTerm,
)


class SynthesisError(Exception):
    def __init__(self, message: str, name: str, goal: Type):
        super().__init__(message)
        self.name = name
        self.goal = goal


@dataclass(frozen=True)
class Binding:
    term: Term
    type: Type
    is_linear: bool = False
    is_expanded: bool = False


@dataclass(frozen=True)
class FnEntry:
    name: str
    signature: ArrowType


class Solver:
    def __init__(
        self,
        env_functions: list[FnEntry],
        linear_types: set[str],
        max_depth: int = 8,
        max_proofs: int = 2,
    ):
        self.env_functions = env_functions
        self.linear_types = linear_types
        self.max_depth = max_depth
        self.max_proofs = max_proofs
        self._counter = 0

    def _fresh(self, prefix: str = "x") -> str:
        self._counter += 1
        return f"{prefix}{self._counter}"

    def synthesize(self, name: str, sig: ArrowType, allow_first: bool = False) -> Term:
        self._counter = 0
        param_names: list[str] = []
        unrestricted: list[Binding] = []
        linear: list[Binding] = []

        for i, p in enumerate(sig.params):
            pname = p.name or f"arg{i}"
            # Avoid duplicate parameter names
            if pname in param_names:
                pname = f"{pname}_{i}"
            param_names.append(pname)
            if p.linear or self._is_linear(p.type):
                linear.append(Binding(VarTerm(pname), p.type, is_linear=True))
            else:
                unrestricted.append(Binding(VarTerm(pname), p.type, is_linear=False))

        # Eagerly project fields of unrestricted records/pairs into context
        unrestricted = self._expand_unrestricted(unrestricted)

        results = self._prove(
            goal=sig.ret,
            unrestricted=tuple(unrestricted),
            linear=tuple(linear),
            used_calls=frozenset(),
            depth=0,
            require_empty_linear=True,
        )

        # Deduplicate by structural signature
        unique: dict[str, Term] = {}
        for term, rem_lin in results:
            if len(rem_lin) != 0:
                continue
            s = term.sig()
            if s not in unique:
                unique[s] = term

        proofs = list(unique.values())
        if not proofs:
            lin_desc = ", ".join(str(b.type) for b in linear) or "none"
            raise SynthesisError(
                f"Cannot inhabit '{name} : {sig}' — no proof found "
                f"(initial linear tokens: {lin_desc}; goal: {sig.ret}).",
                name=name,
                goal=sig.ret,
            )

        if len(proofs) > 1 and not allow_first:
            raise SynthesisError(
                f"Ambiguous signature for '{name} : {sig}' — found multiple distinct "
                f"implementations. Tighten the types with distinct/linear markers "
                f"or pass --allow-first.",
                name=name,
                goal=sig.ret,
            )

        return LambdaTerm(params=tuple(param_names), body=proofs[0])

    def _is_linear(self, t: Type) -> bool:
        if isinstance(t, LinearType):
            return True
        if isinstance(t, NamedType) and t.name in self.linear_types:
            return True
        return False

    def _expand_unrestricted(self, bindings: list[Binding]) -> list[Binding]:
        out: list[Binding] = []
        queue = list(bindings)
        seen_keys: set[tuple[str, str]] = set()
        while queue:
            b = queue.pop(0)
            sig_key = (b.term.sig(), b.type.key())
            if sig_key in seen_keys:
                continue
            seen_keys.add(sig_key)
            out.append(b)
            if isinstance(b.type, RecordType) and not b.is_expanded:
                for fname, ftype in b.type.fields:
                    if not self._is_linear(ftype):
                        queue.append(Binding(FieldTerm(b.term, fname), ftype))
            elif isinstance(b.type, PairType) and not b.is_expanded:
                if not self._is_linear(b.type.left):
                    queue.append(Binding(FstTerm(b.term), b.type.left))
                if not self._is_linear(b.type.right):
                    queue.append(Binding(SndTerm(b.term), b.type.right))
        return out

    def _prove(
        self,
        goal: Type,
        unrestricted: tuple[Binding, ...],
        linear: tuple[Binding, ...],
        used_calls: frozenset[str],
        depth: int,
        require_empty_linear: bool = False,
    ) -> list[tuple[Term, tuple[Binding, ...]]]:
        if depth > self.max_depth:
            return []

        solutions: list[tuple[Term, tuple[Binding, ...]]] = []
        seen_sigs: set[tuple[str, tuple[str, ...]]] = set()

        def add(term: Term, rem: tuple[Binding, ...]) -> None:
            if require_empty_linear and len(rem) > 0:
                return
            key = (term.sig(), tuple(b.type.key() for b in rem))
            if key not in seen_sigs:
                seen_sigs.add(key)
                solutions.append((term, rem))

        def enough() -> bool:
            return len(solutions) >= self.max_proofs

        # 1. Direct match in linear context (consume token once!)
        if self._is_linear(goal):
            for idx, b in enumerate(linear):
                if b.type.key() == goal.key():
                    rem = linear[:idx] + linear[idx + 1:]
                    add(b.term, rem)
                    if enough():
                        return solutions

        # 2. Direct match in unrestricted context (prefer shallowest binding)
        if not self._is_linear(goal):
            for b in unrestricted:
                if b.type.key() == goal.key():
                    add(b.term, linear)
                    if enough():
                        return solutions

        # 3. Direct Unit introduction
        if isinstance(goal, UnitType):
            add(UnitTerm(), linear)

        # 4. Pair introduction: prove left, then prove right with remaining linear tokens
        if isinstance(goal, PairType) and not any(len(rem) == len(linear) for _, rem in solutions):
            for lt, lin1 in self._prove(goal.left, unrestricted, linear, used_calls, depth + 1):
                for rt, lin2 in self._prove(goal.right, unrestricted, lin1, used_calls, depth + 1):
                    add(PairTerm(lt, rt), lin2)
                    if enough():
                        return solutions

        # 5. Record introduction: prove each field threading remaining linear tokens
        if isinstance(goal, RecordType) and not any(len(rem) == len(linear) for _, rem in solutions):
            def prove_fields(
                idx: int,
                acc: list[tuple[str, Term]],
                cur_lin: tuple[Binding, ...],
            ) -> None:
                if enough():
                    return
                if idx == len(goal.fields):
                    add(RecordTerm(tuple(acc)), cur_lin)
                    return
                fname, ftype = goal.fields[idx]
                for ft, nxt_lin in self._prove(ftype, unrestricted, cur_lin, used_calls, depth + 1):
                    prove_fields(idx + 1, acc + [(fname, ft)], nxt_lin)
                    if enough():
                        return

            prove_fields(0, [], linear)

        # 6. Union introduction: construct a matching variant
        # (Skip if linear tokens remain and a union-returning extern can consume them first)
        cur_lin_keys = {b.type.key() for b in linear}
        has_linear_union_fn = any(
            isinstance(fn.signature.ret, UnionType)
            and any((p.linear or self._is_linear(p.type)) and p.type.key() in cur_lin_keys for p in fn.signature.params)
            for fn in self.env_functions
        )
        if isinstance(goal, UnionType) and not (linear and has_linear_union_fn):
            for variant in goal.variants:
                if variant.payload is None:
                    # Direct tag match only if an identical unit/tag binding exists
                    continue
                # Also allow passing an already-constructed matching union value
                for vt, rem in self._prove(variant.payload, unrestricted, linear, used_calls, depth + 1):
                    add(VariantTerm(variant.tag, vt), rem)
                    if enough():
                        return solutions

        # 7. Arrow introduction (for higher-order combinators like curry/uncurry)
        if isinstance(goal, ArrowType):
            inner_params: list[str] = []
            inner_unres = list(unrestricted)
            inner_lin = list(linear)
            for i, p in enumerate(goal.params):
                pn = p.name or self._fresh("p")
                inner_params.append(pn)
                if p.linear or self._is_linear(p.type):
                    inner_lin.append(Binding(VarTerm(pn), p.type, is_linear=True))
                else:
                    inner_unres.append(Binding(VarTerm(pn), p.type, is_linear=False))
            inner_unres = self._expand_unrestricted(inner_unres)
            for body, rem in self._prove(
                goal.ret,
                tuple(inner_unres),
                tuple(inner_lin),
                used_calls,
                depth + 1,
            ):
                add(LambdaTerm(tuple(inner_params), body), rem)
                if enough():
                    return solutions

        # 8. Function application (externs, synths, and callable params in scope!)
        # If steps 1-7 already found a direct structural proof without needing calls,
        # prefer it over redundant detours through helper functions like `id`.
        if not any(len(rem) == 0 for _, rem in solutions) and not enough():
            # Prefer local callable parameters first, then extern/env functions.
            callables: list[tuple[str, ArrowType]] = []
            for b in unrestricted:
                if isinstance(b.type, ArrowType) and isinstance(b.term, VarTerm):
                    callables.append((b.term.name, b.type))
            for fn in self.env_functions:
                callables.append((fn.name, fn.signature))

            for fn_name, fn_sig in callables:
                # Stop before consulting global env functions if local params already proved it
                if any(len(rem) == 0 for _, rem in solutions) and any(fn.name == fn_name for fn in self.env_functions):
                    break
                # Only try functions that can help produce our goal OR advance a linear token / union
                can_help_goal = self._ret_mentions_goal(fn_sig.ret, goal)
                req_lin_keys = [p.type.key() for p in fn_sig.params if p.linear or self._is_linear(p.type)]
                uses_linear_param = len(req_lin_keys) > 0
                if not can_help_goal and not uses_linear_param:
                    continue
                if not uses_linear_param and not self._exact_ret_match(fn_sig.ret, goal):
                    continue
                if uses_linear_param:
                    avail_keys = [b.type.key() for b in linear]
                    # Quick multiset availability check before recursing into _prove_args
                    temp = list(avail_keys)
                    missing = False
                    for rk in req_lin_keys:
                        if rk in temp:
                            temp.remove(rk)
                        else:
                            missing = True
                            break
                    if missing:
                        continue

                # Synthesize all arguments threading linear tokens
                arg_sets = self._prove_args(fn_sig.params, unrestricted, linear, used_calls, depth + 1)
                for args, lin_after in arg_sets:
                    call_term = CallTerm(fn_name, tuple(args))
                    call_sig = call_term.sig()
                    if call_sig in used_calls:
                        continue
                    next_used = used_calls | {call_sig}

                    # Direct return type match
                    if fn_sig.ret.key() == goal.key():
                        add(call_term, lin_after)
                        if enough():
                            return solutions
                        continue

                    # If the call returns a Union, bind it to a local var and match exhaustively!
                    if isinstance(fn_sig.ret, UnionType):
                        res_name = self._fresh("res")
                        match_res = self._match_union(
                            scrutinee=VarTerm(res_name),
                            union_type=fn_sig.ret,
                            goal=goal,
                            unrestricted=unrestricted,
                            linear=lin_after,
                            used_calls=next_used,
                            depth=depth + 1,
                        )
                        for mterm, rem in match_res:
                            add(LetTerm(res_name, call_term, mterm), rem)
                            if enough():
                                return solutions
                        continue

                    # Forward-bind calls that produce linear tokens (state transitions).
                    # Non-linear helpers (e.g. mintOrder()) are pulled in directly at use sites
                    # so they never run speculatively on error branches.
                    if self._is_linear(fn_sig.ret):
                        tmp_name = self._fresh("val")
                        ext_lin = lin_after + (Binding(VarTerm(tmp_name), fn_sig.ret, is_linear=True),)
                        for body, rem in self._prove(goal, unrestricted, ext_lin, next_used, depth + 1):
                            add(LetTerm(tmp_name, call_term, body), rem)
                            if enough():
                                return solutions
                    elif isinstance(fn_sig.ret, ArrowType):
                        # Support curried application: bind intermediate `B -> C` and continue
                        tmp_name = self._fresh("fn")
                        ext_unres = unrestricted + (Binding(VarTerm(tmp_name), fn_sig.ret),)
                        for body, rem in self._prove(goal, ext_unres, lin_after, next_used, depth + 1):
                            add(LetTerm(tmp_name, call_term, body), rem)
                            if enough():
                                return solutions

        return solutions

    def _prove_args(
        self,
        params: tuple[Param, ...],
        unrestricted: tuple[Binding, ...],
        linear: tuple[Binding, ...],
        used_calls: frozenset[str],
        depth: int,
    ) -> list[tuple[list[Term], tuple[Binding, ...]]]:
        results: list[tuple[list[Term], tuple[Binding, ...]]] = []

        def rec(idx: int, acc: list[Term], cur_lin: tuple[Binding, ...]) -> None:
            if len(results) >= 2:
                return
            if idx == len(params):
                results.append((acc, cur_lin))
                return
            p = params[idx]
            if p.linear or self._is_linear(p.type):
                # Consume matching linear token directly from context
                for i, b in enumerate(cur_lin):
                    if b.type.key() == p.type.key():
                        nxt_lin = cur_lin[:i] + cur_lin[i + 1:]
                        rec(idx + 1, acc + [b.term], nxt_lin)
            else:
                # Non-linear argument: allow direct binding or shallow proof
                for t, nxt_lin in self._prove(p.type, unrestricted, cur_lin, used_calls, depth + 1):
                    rec(idx + 1, acc + [t], nxt_lin)
                    if len(results) >= 2:
                        return

        rec(0, [], linear)
        return results

    def _match_union(
        self,
        scrutinee: Term,
        union_type: UnionType,
        goal: Type,
        unrestricted: tuple[Binding, ...],
        linear: tuple[Binding, ...],
        used_calls: frozenset[str],
        depth: int,
    ) -> list[tuple[Term, tuple[Binding, ...]]]:
        # Every branch must prove `goal` and leave the same remaining linear context
        branch_options: list[list[tuple[MatchBranch, tuple[Binding, ...]]]] = []
        for variant in union_type.variants:
            b_opts: list[tuple[MatchBranch, tuple[Binding, ...]]] = []
            if variant.payload is None:
                # Payload-less tag (e.g. EmptyCart): can directly forward if tag exists in goal union
                if isinstance(goal, UnionType) and any(
                    gv.tag == variant.tag and gv.payload is None for gv in goal.variants
                ):
                    b_opts.append((MatchBranch(variant.tag, None, VariantTerm(variant.tag, None)), linear))
            else:
                vname = self._fresh("v")
                if self._is_linear(variant.payload):
                    ext_lin = linear + (Binding(VarTerm(vname), variant.payload, is_linear=True),)
                    ext_unres = unrestricted
                else:
                    ext_lin = linear
                    ext_unres = tuple(
                        self._expand_unrestricted(
                            list(unrestricted) + [Binding(VarTerm(vname), variant.payload)]
                        )
                    )
                for bterm, rem in self._prove(goal, ext_unres, ext_lin, used_calls, depth + 1):
                    b_opts.append((MatchBranch(variant.tag, vname, bterm), rem))
            if not b_opts:
                return []
            branch_options.append(b_opts)

        # Combine one option per branch where remaining linear contexts agree
        combined: list[tuple[Term, tuple[Binding, ...]]] = []
        first_opts = branch_options[0]
        for first_br, target_lin in first_opts:
            target_key = tuple(b.type.key() for b in target_lin)
            chosen = [first_br]
            ok = True
            for other_opts in branch_options[1:]:
                match = next(
                    (br for br, rl in other_opts if tuple(b.type.key() for b in rl) == target_key),
                    None,
                )
                if match is None:
                    ok = False
                    break
                chosen.append(match)
            if ok:
                combined.append((MatchTerm(scrutinee, tuple(chosen)), target_lin))
                if len(combined) >= self.max_proofs:
                    break
        return combined

    def _exact_ret_match(self, ret: Type, goal: Type) -> bool:
        if ret.key() == goal.key():
            return True
        if isinstance(ret, ArrowType):
            return self._exact_ret_match(ret.ret, goal)
        if isinstance(goal, UnionType):
            return any(v.payload and v.payload.key() == ret.key() for v in goal.variants)
        if isinstance(ret, UnionType):
            return any(v.payload and self._exact_ret_match(v.payload, goal) for v in ret.variants)
        return False

    def _ret_mentions_goal(self, ret: Type, goal: Type) -> bool:
        if self._exact_ret_match(ret, goal):
            return True
        if isinstance(ret, ArrowType):
            return self._ret_mentions_goal(ret.ret, goal)
        if isinstance(goal, RecordType):
            return any(ft.key() == ret.key() for _, ft in goal.fields)
        if isinstance(goal, PairType):
            return ret.key() in (goal.left.key(), goal.right.key())
        return False
