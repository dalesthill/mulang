# Muling

A **type-only programming language** and proof-search compiler (`mulingc`). Programs are written entirely as type definitions, linear capability tokens, `extern` contracts, and `synth` targets—no function bodies required.

By default, Muling emits **high-performance Rust** (`--target rs`) with static trait dispatch (`E: Externs`) and **move-only linear capability structs** (no `Clone`, no `Copy`) so single-use guarantees are enforced natively by Rust's borrow checker. It also supports TypeScript (`--target ts`), JavaScript (`--target js`), and Python (`--target py`).

## Quickstart (Docker — no local Python needed)

```bash
docker build -t muling .

# Emit high-performance Rust (default)
docker run --rm -v "$PWD:/work" muling compile examples/checkout.mul --out checkout.rs

# Emit Rust binary search (std intrinsic)
docker run --rm muling compile /opt/muling/examples/binary_search.mul --target rs

# Emit TypeScript / JavaScript / Python
docker run --rm -v "$PWD:/work" muling compile examples/checkout.mul --target ts --out checkout.ts
```

## Quickstart (Python 3.11+, zero dependencies)

```bash
python3 -m unittest discover -s tests -v
python3 -m mulingc compile examples/binary_search.mul --target rs
python3 -m mulingc compile examples/invoice_payout.mul --target rs --max-depth 16
```

## Examples

- `examples/combinators.mul` — pure Curry-Howard combinators (`id`, `swap`, `curry`, `uncurry`, `fmap`)
- `examples/binary_search.mul` — `std` library `Sorted<Int>` + `LogN` intrinsic
- `examples/checkout.mul` — nominal types + linear `ChargePermit` / `ReceiptToken`
- `examples/auth_flow.mul` — linear authentication state machine
- `examples/invoice_payout.mul` — 5-step B2B approval & payout workflow
- `examples/web_api/` — runnable Support Ticket HTTP API (`support_api.mul` + `server.mjs`)
