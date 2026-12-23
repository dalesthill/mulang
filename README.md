# Mulang

A **type-only programming language** and proof-search compiler (`mulangc`, `.mul` files). You write types, nominal wrappers, single-use linear capability tokens, `extern` host contracts, and `synth` signatures — **no function bodies**. `mulangc` synthesizes the unique valid proof and emits executable code.

By default, Mulang emits a **container build bundle** (`--target container`: `Dockerfile`, `.dockerignore`, `Cargo.toml`, `src/lib.rs`, `src/main.rs`) that compiles static `musl` Rust into a zero-tooling `FROM scratch` image so compiled programs run without Python, Node, or a Rust toolchain.

---

## Quickstart (Docker — no local Python or Rust needed)

Build the compiler image once from inside `mulang/`:

```powershell
docker build -t mulang .
```

### Compile an example to a `FROM scratch` container bundle (default target)

| Shell | Command |
| --- | --- |
| **PowerShell** | `docker run --rm -v "${PWD}:/work" mulang compile examples/tax_calculator/tax_calculator.mul --max-depth 12 --out dist/tax` |
| **Command Prompt (`cmd.exe`)** | `docker run --rm -v "%cd%:/work" mulang compile examples/tax_calculator/tax_calculator.mul --max-depth 12 --out dist/tax` |
| **Bash (macOS / Linux / WSL)** | `docker run --rm -v "$PWD:/work" mulang compile examples/tax_calculator/tax_calculator.mul --max-depth 12 --out dist/tax` |

Then build and run the emitted container:

```powershell
docker build -t tax-calc examples/tax_calculator/container
docker run --rm tax-calc 25000 NY
```

### Run the compiler test suite (optional local Python 3.11+, zero dependencies)

```bash
python3 -m unittest discover -s tests -v
```

---

## CLI Reference

```text
mulangc compile <input.mul> [options]
```

| Flag | Default | Description |
| --- | --- | --- |
| `--target`, `-t` | `container` | `container`, `rs`, `ts`, `js`, `py`, or `gha` |
| `--out`, `-o` | stdout (`./dist/<stem>` for `container`) | Output file path, or bundle directory for `--target container` |
| `--max-depth` | `5` (CLI) / `7` (API) | Maximum proof search depth (use `12`–`16` for 4–5 step chains) |
| `--allow-first` | `false` | Pick the first valid proof if a signature is ambiguous |

### Targets

| Target | Output |
| --- | --- |
| `container` *(default)* | Static `musl` Rust build bundle targeting `FROM scratch` |
| `rs` | Standalone Rust (`pub trait Externs`, `&T` borrows for non-linear inputs, move-only linear structs with no `Clone`/`Copy`) |
| `ts` | TypeScript with branded nominal types |
| `js` | Plain ES module JavaScript |
| `py` | Python 3 |
| `gha` | Least-privilege GitHub Actions YAML with `needs:` derived from linear token order |

---

## Language Tour (Basic → Complex)

### 1. Primitives & Unit
Built-in types: `Int`, `Float`, `String`, `Bool`, `()`.
```mulang
synth echo : (msg: String) -> String
```
In Rust: `Int → i64`, `Float → f64`, `String → String`, `Bool → bool`, `() → ()`.

### 2. `synth` (Type-Only Functions)
Declares a function signature with no body; `mulangc` finds the unique proof.
```mulang
synth id : A -> A
```
- **0 proofs** → compile error (impossible goal).
- **2+ proofs** → compile error (ambiguous, e.g. `(A, A) -> A`), unless `--allow-first` is set.

### 3. Pairs & Records ("AND" Types)
Combine fields with tuples `(A, B)` or records `{ ... }`. The solver projects fields automatically.
```mulang
type User = { name: String, age: Int }
synth getAge : (u: User) -> Int
```

### 4. Generics
Single uppercase letters (`A`, `B`, `C`) act as generic type variables.
```mulang
synth swap  : (A, B) -> (B, A)
synth curry : ((A, B) -> C) -> (A -> B -> C)
```

### 5. Tagged Unions ("OR" Types)
Model mutually exclusive cases with `|`. Returning or consuming a union emits exhaustive `match`/`switch` arms (fully qualified in Rust, e.g. `Outcome::Ok(...)`).
```mulang
type Outcome = | Ok(Int) | Failed(String)
synth keepOutcome : (o: Outcome) -> Outcome
```

### 6. Nominal `distinct` Types
Prevent values with the same base type from being swapped or forged.
```mulang
type UserId  = distinct String
type OrderId = distinct String
synth onlyOrder : (u: UserId, o: OrderId) -> OrderId
```
Marking a record `distinct` (`type Receipt = distinct { id: String }`) prevents the solver from fabricating one from loose fields.

### 7. `extern` Host Contracts
Keep I/O, databases, APIs, math, and LLM calls outside Mulang behind typed boundaries.
```mulang
type Rate = distinct Int
extern lookupRate : (String) -> Rate
synth getRate : (state: String) -> Rate
```
Compiles to Rust `pub trait Externs` with zero-overhead static dispatch (`<E: Externs>`).

### 8. Linear Capability Tokens (`linear type` + `once`)
A `linear type` parameter marked `once` must be consumed **exactly once** — never dropped, never duplicated. Chaining tokens forces strict execution order and automatic failure short-circuiting.
```mulang
linear type Request
linear type Approved

type CheckRes = | Ok(Approved) | Denied(String)
type Outcome  = | Done(Int)    | Denied(String)

extern approve : (once Request) -> CheckRes
extern run     : (once Approved) -> Int

synth execute : (once req: Request) -> Outcome
```
In Rust, linear structs omit `Clone` and `Copy` so the borrow/move checker enforces single-use at compile time, while unrestricted inputs are borrowed as `&T`.

### 9. Standard Library & Verified Intrinsics (`import std`, `within`)
Built-in `std` types (`Sorted`, `NonEmpty`, `Unique`, `Option`, `IndexIn`, `Absent`, `Email`, `Uuid`, `Cents`, `Percent`) pair with cost-bounded lowering rules (`within LogN(arr)`).
```mulang
import std.{ Sorted, IndexIn, Absent, LogN }

type SearchHit(arr: Sorted<Int>, target: Int) =
  | Found(IndexIn<arr, target>)
  | NotFound(Absent<arr, target>)

synth binarySearch : (arr: Sorted<Int>, target: Int) -> SearchHit(arr, target)
  within LogN(arr)
```

### 10. Refinement Predicates (Stage 2 Preview)
Value predicates parse today with a compiler warning; full verification awaits Z3 SMT integration.
```mulang
type Cents = { n: Int | n >= 0 }
synth keep : Cents -> Cents
```

---

## C# → Mulang Mental Model

| C# construct | Mulang equivalent | Notes |
| --- | --- | --- |
| `int`, `double`, `string`, `bool`, `void` | `Int`, `Float`, `String`, `Bool`, `()` | Lowered to Rust primitives |
| `record` / POCO | `type Foo = { a: Int, b: String }` | Borrowed as `&Foo` in Rust |
| `readonly record struct UserId(Guid)` | `type UserId = distinct Uuid` | Nominal wrapper prevents swaps |
| `enum` / `OneOf<T, E>` / exceptions | `type Res = \| Ok(T) \| Failed(Reason)` | No `throw`/`try`/`catch` |
| `interface IExterns` | `extern fn : (A, once Tok) -> B` | Emits `pub trait Externs` |
| Method body | `synth fn : (a: A) -> B` | Synthesized by proof search |
| `if` / `switch` on outcome | *Automatic* | Exhaustive match generated |
| `using` / `IDisposable` | `linear type Token` + `once` | Compile-time single-use enforcement |
| `for` / `while`, mutable `var`, `async` | *Outside Mulang* | Lives in `extern` host code |

---

## Examples

| Path | What it shows |
| --- | --- |
| `examples/combinators.mul` | Pure Curry-Howard combinators (`id`, `swap`, `curry`, `uncurry`, `fmap`) |
| `examples/binary_search.mul` | `std` `Sorted<Int>` + `LogN` intrinsic |
| `examples/auth_flow.mul` | Linear authentication state machine |
| `examples/checkout.mul` | Nominal IDs + linear `ChargePermit` / `ReceiptToken` |
| `examples/tax_calculator/` | Complete runnable `FROM scratch` Rust sales tax app (`CT`, `NY`, `OR`) |
| `examples/invoice_payout.mul` | 5-step B2B approval & payout workflow (`--max-depth 16`) |
| `examples/billing_api/` | Stripe-like Billing API (`billing.mul`, `.rs`, `.ts`, `.mjs`, `server.mjs`, `container/`) |
| `examples/web_api/` | Runnable Support Ticket HTTP API (`GET /health`, `GET /tickets`, `POST /tickets`, `POST /tickets/<id>/resolve`) |
| `examples/agent_pr_loop/` | CI-gated agentic PR cycle (`implement → runTestsAndLint → reviewPatch → openPr`) + `--target gha` YAML |
| `examples/patch_tool/` | Read-only Cursor CLI (`agent -p`) coding tool that emits only a validated unified diff patch |

### Running `examples/web_api` with Docker

```powershell
docker run --rm -p 3000:3000 -v "%cd%/examples/web_api:/app" -w /app node:20-alpine node server.mjs
```

Demo auth header: `Authorization: Bearer demo-admin-token`.

### Wiring local AI harnesses (e.g. Cursor CLI)

Model runners live inside `impl Externs`. For Cursor CLI (`agent -p`), pipe prompts on **stdin** (avoids Windows arg-length limits), use `--force` only on implementer steps, and omit `--force` on read-only reviewer or patch-emitter steps.

---

## Current Scope & Limitations

- **Stage 1 (active):** Deterministic Curry-Howard + linear token (`once`) proof search with multiset pruning, `std` intrinsics (`binary_search`, `nonempty_head`), and 6 codegen targets.
- **Stage 2 (planned):** Z3 SMT integration for refinement predicates (`{ n: Int | n >= 0 }`).
- **Orchestration boundary:** Mulang guarantees *step ordering, distinct IDs, and single-use tokens*. Distributed failure handling (transactional outboxes, retries, backoff, timeouts, durability) and concrete business math live inside your `extern` host implementations.
