# Muling

A **type-only programming language** and proof-search compiler (`mulingc`). Programs are written entirely as type definitions, linear capability tokens, `extern` contracts, and `synth` targets—no function bodies required.

By default, Muling emits a **container build bundle** (`--target container`: `Dockerfile`, `Cargo.toml`, `src/lib.rs`, `src/main.rs`) that compiles static `musl` Rust into a zero-tooling `FROM scratch` runtime image. It also supports emitting standalone Rust (`--target rs`), TypeScript (`--target ts`), JavaScript (`--target js`), and Python (`--target py`).

## Quickstart (Docker — no local Python needed)

```bash
# Build the mulingc compiler image once
docker build -t muling .

# Emit a FROM scratch container bundle (default target)
docker run --rm -v "$PWD:/work" muling compile examples/billing_api/billing.mul --max-depth 12 --out dist/billing

# Build the emitted zero-tooling runtime image
docker build -t billing dist/billing

# Emit standalone Rust / TypeScript / JavaScript / Python
docker run --rm -v "$PWD:/work" muling compile examples/checkout.mul --target rs --out checkout.rs
docker run --rm -v "$PWD:/work" muling compile examples/checkout.mul --target ts --out checkout.ts
```

On Windows PowerShell, replace `"$PWD:/work"` with `"${PWD}:/work"`.

## Quickstart (Python 3.11+, zero dependencies)

```bash
python3 -m unittest discover -s tests -v
python3 -m mulingc compile examples/binary_search.mul --out dist/binary_search
python3 -m mulingc compile examples/billing_api/billing.mul --max-depth 12 --out examples/billing_api/container
```

## Examples

- `examples/combinators.mul` — pure Curry-Howard combinators (`id`, `swap`, `curry`, `uncurry`, `fmap`)
- `examples/binary_search.mul` — `std` library `Sorted<Int>` + `LogN` intrinsic
- `examples/checkout.mul` — nominal types + linear `ChargePermit` / `ReceiptToken`
- `examples/auth_flow.mul` — linear authentication state machine
- `examples/invoice_payout.mul` — 5-step B2B approval & payout workflow
- `examples/billing_api/` — Stripe-like Billing API (`billing.mul`, `billing.rs`, `billing.ts`, `billing.mjs`, `server.mjs`, `container/`)
- `examples/web_api/` — runnable Support Ticket HTTP API (`support_api.mul` + `server.mjs`)
