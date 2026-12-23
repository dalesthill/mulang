"""End-to-end tests for the Inhabit v0.1 compiler."""

import unittest
from pathlib import Path
from mulangc import compile_source, compile_file, CompileError

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


class TestInhabitCompiler(unittest.TestCase):
    def test_combinators_compile_and_run_in_python(self):
        res = compile_file(EXAMPLES_DIR / "combinators.mul", target="py")
        ns = {}
        exec(res.code, ns)

        self.assertEqual(ns["id"](42), 42)
        self.assertEqual(ns["swap"](1, "a"), ("a", 1))
        self.assertEqual(ns["curry"](lambda a, b: a + b)(3)(4), 7)
        self.assertEqual(ns["uncurry"](lambda a: lambda b: a * b)(3, 5), 15)
        self.assertEqual(ns["fmap"](lambda x: x.upper())("hi", 99), ("HI", 99))

    def test_checkout_linear_ordering_and_exec(self):
        res = compile_file(EXAMPLES_DIR / "checkout.mul", target="py")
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
        ts_res = compile_file(EXAMPLES_DIR / "auth_flow.mul", target="ts")
        self.assertIn("export function createModule(externs: Externs)", ts_res.code)
        self.assertIn("function login(", ts_res.code)
        self.assertIn("verifyToken(", ts_res.code)

        js_res = compile_file(EXAMPLES_DIR / "auth_flow.mul", target="js")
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
        res = compile_file(EXAMPLES_DIR / "binary_search.mul", target="py")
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
        ts_res = compile_file(EXAMPLES_DIR / "binary_search.mul", target="ts")
        self.assertIn("export function binarySearch(arr: number[], target: number)", ts_res.code)
        self.assertIn("Math.floor((hi - lo) / 2)", ts_res.code)

        js_res = compile_file(EXAMPLES_DIR / "binary_search.mul", target="js")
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


class TestBusinessWorkflows(unittest.TestCase):
    def test_invoice_payout_workflow_and_ordering(self):
        res = compile_file(EXAMPLES_DIR / "invoice_payout.mul", target="py", max_depth=16)
        ns = {}
        exec(res.code, ns)

        def run_case(sanctions="ok", approval="ok", reserve="ok"):
            events = []

            def check_sanctions(inv, submission):
                events.append("checkSanctions")
                if sanctions != "ok":
                    return {"tag": "Blocked", "value": sanctions}
                return {"tag": "Cleared", "value": "ticket_1"}

            def request_sign_off(inv, approver, ticket):
                events.append("requestSignOff")
                if approval != "ok":
                    return {"tag": "Blocked", "value": approval}
                return {"tag": "Approved", "value": "seal_1"}

            def hold_funds(tenant, total, seal):
                events.append("holdFunds")
                if reserve != "ok":
                    return {"tag": "Blocked", "value": reserve}
                return {"tag": "Reserved", "value": "funds_1"}

            def disburse(inv_id, total, funds):
                events.append("disburse")
                return "receipt_1"

            def record_ledger(inv_id, total, receipt):
                events.append("recordLedger")
                return "LEDGER-9001"

            mod = ns["create_module"]({
                "checkSanctions": check_sanctions,
                "requestSignOff": request_sign_off,
                "holdFunds": hold_funds,
                "disburse": disburse,
                "recordLedger": record_ledger,
            })
            inv = {
                "id": "inv-1",
                "tenant": "ten-1",
                "items": [{"sku": "A1", "unitPrice": 5000, "qty": 2}],
                "total": 10000,
                "vendorEmail": "ap@vendor.example",
            }
            out = mod["processInvoice"](inv, "mgr-7", "sub-1")
            return out, events

        # Happy path: all 5 steps execute in exact required order
        out, events = run_case()
        self.assertEqual(out, {"tag": "Paid", "value": "LEDGER-9001"})
        self.assertEqual(
            events,
            ["checkSanctions", "requestSignOff", "holdFunds", "disburse", "recordLedger"],
        )

        # Blocked at sanctions: never asks for sign-off, reserves funds, or disburses
        out, events = run_case(sanctions="OFAC hit")
        self.assertEqual(out, {"tag": "Blocked", "value": "OFAC hit"})
        self.assertEqual(events, ["checkSanctions"])

        # Blocked at approval: never reserves funds or disburses
        out, events = run_case(approval="missing PO")
        self.assertEqual(out, {"tag": "Blocked", "value": "missing PO"})
        self.assertEqual(events, ["checkSanctions", "requestSignOff"])

        # Blocked at funds hold: never disburses
        out, events = run_case(reserve="insufficient funds")
        self.assertEqual(out, {"tag": "Blocked", "value": "insufficient funds"})
        self.assertEqual(events, ["checkSanctions", "requestSignOff", "holdFunds"])

    def test_invoice_payout_emits_clean_typescript(self):
        res = compile_file(EXAMPLES_DIR / "invoice_payout.mul", target="ts", max_depth=16)
        self.assertIn("function processInvoice(", res.code)
        self.assertIn("checkSanctions(", res.code)
        self.assertIn("requestSignOff(", res.code)
        self.assertIn("holdFunds(", res.code)
        self.assertIn("disburse(", res.code)
        self.assertIn("recordLedger(", res.code)


class TestRustEmitter(unittest.TestCase):
    def test_checkout_emits_rust_with_linear_move_types(self):
        res = compile_file(EXAMPLES_DIR / "checkout.mul", target="rs")
        self.assertIn("pub struct ChargePermit;", res.code)
        self.assertNotIn("Clone, Copy", res.code)
        self.assertIn("pub trait Externs", res.code)
        self.assertIn("pub fn checkout<E: Externs>", res.code)
        self.assertIn("externs.charge(", res.code)

    def test_binary_search_emits_rust_slice_search(self):
        res = compile_file(EXAMPLES_DIR / "binary_search.mul", target="rs")
        self.assertIn("pub fn binary_search(arr: &[i64], target: i64) -> SearchHit", res.code)
        self.assertIn("lo + (hi - lo) / 2", res.code)
        self.assertIn("SearchHit::Found(mid)", res.code)
        self.assertIn("SearchHit::NotFound(())", res.code)

    def test_invoice_payout_emits_rust(self):
        res = compile_file(EXAMPLES_DIR / "invoice_payout.mul", target="rs", max_depth=16)
        self.assertIn("pub fn process_invoice<E: Externs>", res.code)
        self.assertIn("externs.check_sanctions(", res.code)
        self.assertIn("externs.record_ledger(", res.code)


    def test_billing_emits_qualified_matches_and_borrows(self):
        res = compile_file(EXAMPLES_DIR / "billing_api" / "billing.mul", target="rs", max_depth=12)
        self.assertIn("pub type Uuid = String;", res.code)
        self.assertIn("pub type Cents = i64;", res.code)
        self.assertIn("pub type Email = String;", res.code)
        self.assertIn("fn screen_fraud(&self, arg0: &ChargeRequest, arg1: ChargeIdempKey) -> RiskRes;", res.code)
        self.assertIn("RiskRes::Cleared(", res.code)
        self.assertIn("RiskRes::Failed(", res.code)
        self.assertIn("AuthRes::Authorized(", res.code)
        self.assertIn("AuthRes::Failed(", res.code)
        self.assertIn("CaptureRes::Captured(", res.code)
        self.assertIn("CaptureRes::Failed(", res.code)
        self.assertIn("RefAuthRes::Approved(", res.code)
        self.assertIn("CustRes::Verified(", res.code)
        self.assertIn("&req.customer", res.code)


class TestContainerTarget(unittest.TestCase):
    def test_container_is_default_target_and_emits_scratch_bundle(self):
        res = compile_file(EXAMPLES_DIR / "billing_api" / "billing.mul", max_depth=12)
        self.assertEqual(res.target, "container")
        expected = {"Dockerfile", ".dockerignore", "Cargo.toml", "src/lib.rs", "src/main.rs"}
        self.assertEqual(set(res.files.keys()), expected)
        self.assertIn("FROM scratch", res.files["Dockerfile"])
        self.assertIn("x86_64-unknown-linux-musl", res.files["Dockerfile"])
        self.assertIn('name = "billing"', res.files["Cargo.toml"])
        self.assertIn("pub fn create_charge", res.files["src/lib.rs"])
        self.assertIn("createCharge", res.files["src/main.rs"])

    def test_cli_writes_container_bundle_directory(self):
        import tempfile
        from mulangc.__main__ import main as cli_main

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "billing_img"
            rc = cli_main(["compile", str(EXAMPLES_DIR / "billing_api" / "billing.mul"), "--max-depth", "12", "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "Dockerfile").is_file())
            self.assertTrue((out_dir / "Cargo.toml").is_file())
            self.assertTrue((out_dir / "src" / "lib.rs").is_file())
            self.assertTrue((out_dir / "src" / "main.rs").is_file())


class TestAgentPrLoop(unittest.TestCase):
    def test_agent_pr_loop_emits_rust_with_ci_gate(self):
        res = compile_file(EXAMPLES_DIR / "agent_pr_loop" / "agent_pr_loop.mul", target="rs", max_depth=16)
        self.assertIn("externs.implement_task(", res.code)
        self.assertIn("externs.run_tests_and_lint(", res.code)
        self.assertIn("externs.review_patch(", res.code)
        self.assertIn("externs.open_pr(", res.code)
        self.assertIn("CheckRes::Passed(", res.code)
        self.assertIn("ReviewRes::Approved(", res.code)

    def test_agent_pr_loop_emits_gha_workflow_yaml(self):
        res = compile_file(EXAMPLES_DIR / "agent_pr_loop" / "agent_pr_loop.mul", target="gha", max_depth=16)
        self.assertIn("name: Mulang Synthesized Workflow", res.code)
        self.assertIn("implement-task:", res.code)
        self.assertIn("run-tests-and-lint:", res.code)
        self.assertIn("needs: [implement-task]", res.code)
        self.assertIn("needs: [run-tests-and-lint]", res.code)
        self.assertIn("needs: [review-patch]", res.code)
        self.assertIn("pull-requests: write", res.code)
