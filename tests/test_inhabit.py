"""End-to-end tests for the Inhabit v0.1 compiler."""

import unittest
from pathlib import Path
from inhabitc import compile_source, compile_file, CompileError

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


class TestInhabitCompiler(unittest.TestCase):
    def test_combinators_compile_and_run_in_python(self):
        res = compile_file(EXAMPLES_DIR / "combinators.inh", target="py")
        ns = {}
        exec(res.code, ns)

        self.assertEqual(ns["id"](42), 42)
        self.assertEqual(ns["swap"](1, "a"), ("a", 1))
        self.assertEqual(ns["curry"](lambda a, b: a + b)(3)(4), 7)
        self.assertEqual(ns["uncurry"](lambda a: lambda b: a * b)(3, 5), 15)
        self.assertEqual(ns["fmap"](lambda x: x.upper())("hi", 99), ("HI", 99))

    def test_checkout_linear_ordering_and_exec(self):
        res = compile_file(EXAMPLES_DIR / "checkout.inh", target="py")
        ns = {}
        exec(res.code, ns)

        events = []

        def fake_charge(cart, permit):
            events.append(("charge", permit))
            if cart["total"] > 500:
                return {"tag": "Declined", "value": "over limit"}
            return {"tag": "Ok", "value": "receipt_tok_1"}

        def fake_mint():
            events.append(("mintOrder", None))
            return "ord_42"

        def fake_email(customer, order_id, receipt):
            events.append(("sendEmail", receipt))
            return {"customer": customer, "order": order_id}

        mod = ns["create_module"]({
            "charge": fake_charge,
            "mintOrder": fake_mint,
            "sendEmail": fake_email,
        })

        # Happy path
        out = mod["checkout"]({"customer": "cust_1", "total": 100}, "permit_1")
        self.assertEqual(out["tag"], "Ok")
        self.assertEqual(out["value"], {"customer": "cust_1", "order": "ord_42"})
        # Charge must strictly precede sendEmail
        names = [e[0] for e in events]
        self.assertLess(names.index("charge"), names.index("sendEmail"))

        # Declined path
        events.clear()
        out2 = mod["checkout"]({"customer": "cust_1", "total": 999}, "permit_2")
        self.assertEqual(out2, {"tag": "Declined", "value": "over limit"})
        self.assertNotIn("sendEmail", [e[0] for e in events])

    def test_auth_flow_ts_and_js_emit(self):
        ts_res = compile_file(EXAMPLES_DIR / "auth_flow.inh", target="ts")
        self.assertIn("export function createModule(externs: Externs)", ts_res.code)
        self.assertIn("function login(", ts_res.code)
        self.assertIn("verifyToken(", ts_res.code)

        js_res = compile_file(EXAMPLES_DIR / "auth_flow.inh", target="js")
        self.assertIn("export function createModule(externs)", js_res.code)

    def test_rejects_unconsumed_linear_token(self):
        src = """
        linear type Secret
        type Out = distinct Int
        extern getOut : () -> Out
        synth leak : (once s: Secret) -> Out
        """
        with self.assertRaises(CompileError) as ctx:
            compile_source(src)
        self.assertIn("Cannot inhabit 'leak", str(ctx.exception))

    def test_rejects_ambiguous_signature(self):
        src = """
        synth pick : (A, A) -> A
        """
        with self.assertRaises(CompileError) as ctx:
            compile_source(src)
        self.assertIn("Ambiguous signature", str(ctx.exception))

    def test_allow_first_resolves_ambiguity(self):
        src = """
        synth pick : (A, A) -> A
        """
        res = compile_source(src, target="py", allow_first=True)
        self.assertIn("def pick(", res.code)

    def test_distinct_types_prevent_swapping(self):
        src = """
        type UserId  = distinct String
        type OrderId = distinct String
        synth onlyOrder : (u: UserId, o: OrderId) -> OrderId
        """
        res = compile_source(src, target="py")
        ns = {}
        exec(res.code, ns)
        self.assertEqual(ns["onlyOrder"]("user_1", "order_9"), "order_9")

    def test_impossible_goal_reports_error(self):
        src = """
        type A = distinct Int
        type B = distinct String
        synth magic : A -> B
        """
        with self.assertRaises(CompileError) as ctx:
            compile_source(src)
        self.assertIn("no proof found", str(ctx.exception))

    def test_refinement_predicate_parses_with_warning(self):
        src = """
        type Cents = { n: Int | n >= 0 }
        synth keep : Cents -> Cents
        """
        res = compile_source(src, target="ts")
        self.assertTrue(len(res.warnings) > 0)
        self.assertIn("function keep(", res.code)


if __name__ == "__main__":
    unittest.main()


class TestStdLibIntrinsics(unittest.TestCase):
    def test_binary_search_compiles_and_executes_in_python(self):
        res = compile_file(EXAMPLES_DIR / "binary_search.inh", target="py")
        ns = {}
        exec(res.code, ns)
        bs = ns["binarySearch"]

        arr = [2, 5, 8, 12, 16, 23, 38, 56, 72, 91]
        self.assertEqual(bs(arr, 2), {"tag": "Found", "value": 0})
        self.assertEqual(bs(arr, 23), {"tag": "Found", "value": 5})
        self.assertEqual(bs(arr, 91), {"tag": "Found", "value": 9})
        self.assertEqual(bs(arr, 17), {"tag": "NotFound"})
        self.assertEqual(bs([], 5), {"tag": "NotFound"})

    def test_binary_search_emits_clean_ts_and_js(self):
        ts_res = compile_file(EXAMPLES_DIR / "binary_search.inh", target="ts")
        self.assertIn("export function binarySearch(arr: number[], target: number)", ts_res.code)
        self.assertIn("Math.floor((hi - lo) / 2)", ts_res.code)

        js_res = compile_file(EXAMPLES_DIR / "binary_search.inh", target="js")
        self.assertIn("export function binarySearch(arr, target)", js_res.code)

    def test_nonempty_head_intrinsic(self):
        src = """
        import std.{ NonEmpty }
        synth first : (items: NonEmpty<Int>) -> Int
        """
        res = compile_source(src, target="py")
        ns = {}
        exec(res.code, ns)
        self.assertEqual(ns["first"]([10, 20, 30]), 10)

    def test_rejects_unknown_std_import(self):
        src = """
        import std.{ DoesNotExist }
        synth id : A -> A
        """
        with self.assertRaises(CompileError) as ctx:
            compile_source(src)
        self.assertIn("Unknown standard type 'DoesNotExist'", str(ctx.exception))
