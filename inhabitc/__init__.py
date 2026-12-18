"""Inhabit v0.1 — a hybrid type-only language and proof-search compiler."""

from .compiler import compile_source, compile_file, CompileResult, CompileError

__all__ = ["compile_source", "compile_file", "CompileResult", "CompileError"]
__version__ = "0.1.0"
