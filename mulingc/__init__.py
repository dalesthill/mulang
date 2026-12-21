"""Muling v0.1 — a type-only language and proof-search compiler with Rust emission."""

from .compiler import compile_source, compile_file, CompileResult, CompileError

__all__ = ["compile_source", "compile_file", "CompileResult", "CompileError"]
__version__ = "0.1.0"
