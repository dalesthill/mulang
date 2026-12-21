"""CLI entrypoint for mulingc."""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from .compiler import compile_file, CompileError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mulingc",
        description="Compile Muling (.mul) type-only programs into a zero-tooling container bundle (default), Rust, TypeScript, JavaScript, or Python.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    comp = sub.add_parser("compile", help="Synthesize and emit code from an .mul file.")
    comp.add_argument("input", help="Path to .mul source file")
    comp.add_argument("--target", "-t", choices=["container", "rs", "ts", "js", "py", "gha"], default="container")
    comp.add_argument("--out", "-o", help="Output file path (or bundle directory for --target container)")
    comp.add_argument("--allow-first", action="store_true", help="Pick the first valid proof if ambiguous")
    comp.add_argument("--max-depth", type=int, default=5, help="Maximum proof search depth")

    args = parser.parse_args(argv)

    try:
        result = compile_file(
            args.input,
            target=args.target,
            allow_first=args.allow_first,
            max_depth=args.max_depth,
        )
    except CompileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for w in result.warnings:
        print(f"warning: {w}", file=sys.stderr)

    if args.target == "container":
        out_dir = Path(args.out) if args.out else Path("dist") / Path(args.input).stem
        for rel, content in result.files.items():
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        tag = Path(args.input).stem.lower().replace("_", "-")
        print(f"Compiled {args.input} -> {out_dir}/ ({args.target})")
        print(f"Build with: docker build -t {tag} {out_dir}")
    elif args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result.code, encoding="utf-8")
        print(f"Compiled {args.input} -> {out_path} ({args.target})")
    else:
        print(result.code, end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
