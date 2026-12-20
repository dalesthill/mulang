# Inhabit

A minimal **type-only programming language** and proof-search compiler (`inhabitc`). Programs are written entirely as type definitions, linear capability tokens, `extern` contracts, and `synth` targets—no function bodies required.

## Why it works

Inhabit uses the **Curry-Howard correspondence** (*types are propositions, programs are proofs*) extended with **linear capability tokens** (`once T`) to enforce strict side-effect ordering:

- `type Name = distinct Base` — nominal wrappers so IDs/units can never be swapped.
- `linear type Token` — capability tokens that must be consumed **exactly once**.
- `extern fn : (...) -> ...` — typed host boundary implemented in TypeScript/JavaScript/Python.
- `synth fn : (...) -> ...` — tells `inhabitc` to search for a unique proof and emit code.

If zero proofs exist, compilation fails with the missing obligation. If multiple proofs exist, compilation fails as **ambiguous** unless you tighten the types (or pass `--allow-first`).

## Quickstart (zero dependencies, Python 3.11+)

```bash
# Run the test suite
python3 -m unittest discover -s tests -v

# Compile combinators to Python
python3 -m inhabitc compile examples/combinators.inh --target py

# Compile checkout pipeline to TypeScript
python3 -m inhabitc compile examples/checkout.inh --target ts --out checkout.generated.ts
```

## Example (`examples/checkout.inh`)

```text
type CustomerId = distinct String
type Amount     = distinct Int
type OrderId    = distinct String
type Reason     = distinct String

type Cart      = { customer: CustomerId, total: Amount }
type SentProof = { customer: CustomerId, order: OrderId }

linear type ChargePermit
linear type ReceiptToken

type ChargeResult = | Ok(ReceiptToken) | Declined(Reason)
type Outcome      = | Ok(SentProof) | Declined(Reason)

extern charge    : (Cart, once ChargePermit) -> ChargeResult
extern mintOrder : () -> OrderId
extern sendEmail : (CustomerId, OrderId, once ReceiptToken) -> SentProof

synth checkout : (cart: Cart, once permit: ChargePermit) -> Outcome
```

The compiler guarantees that `charge` runs before `sendEmail`, `ChargePermit` cannot be leaked or spent twice, and the `Declined` error branch propagates cleanly.

## Architecture

- `inhabitc/lexer.py` — Tokenizer
- `inhabitc/parser.py` — Recursive-descent parser (types, records, unions, refinements, `linear`, `extern`, `synth`)
- `inhabitc/ast_nodes.py` — Type AST and proof-term IR
- `inhabitc/solver.py` — Stage 1 Curry-Howard + linear token proof synthesizer
- `inhabitc/codegen.py` — TypeScript, JavaScript, and Python emitters
- `inhabitc/compiler.py` — Type resolution, orchestration, and diagnostics

## Roadmap

- **Stage 2:** Wire refinement predicates (`{ n: Int | n >= 0 }`) into Z3 / SyGuS synthesis
- **Stage 3:** Optional LLM-backed hole filling gated by the Stage 1/2 verifier

## Run with Docker (no local Python required)

Build the image once:

```bash
docker build -t inhabit .
```

Compile any local `.inh` file by mounting your current directory to `/work`:

```bash
# macOS / Linux
docker run --rm -v "$PWD:/work" inhabit compile examples/checkout.inh --target ts --out checkout.ts

# Windows PowerShell (Docker Desktop)
docker run --rm -v "${PWD}:/work" inhabit compile examples/checkout.inh --target ts --out checkout.ts
```

Or run one of the bundled examples directly inside the image:

```bash
docker run --rm inhabit compile /opt/inhabit/examples/binary_search.inh --target ts
```
