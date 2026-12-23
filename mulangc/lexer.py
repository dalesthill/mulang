"""Tokenizer for Inhabit (.inh) source files."""

from __future__ import annotations
from dataclasses import dataclass


class LexError(Exception):
    def __init__(self, message: str, line: int, col: int):
        super().__init__(f"Line {line}, col {col}: {message}")
        self.line = line
        self.col = col


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    col: int


KEYWORDS = {
    "type": "TYPE",
    "linear": "LINEAR",
    "distinct": "DISTINCT",
    "extern": "EXTERN",
    "synth": "SYNTH",
    "once": "ONCE",
    "import": "IMPORT",
    "within": "WITHIN",
}

SINGLE_CHARS = {
    "=": "EQ",
    ":": "COLON",
    ",": "COMMA",
    "|": "PIPE",
    "(": "LPAREN",
    ")": "RPAREN",
    "{": "LBRACE",
    "}": "RBRACE",
    ";": "SEMI",
    ".": "DOT",
}


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    n = len(source)
    line = 1
    col = 1

    while i < n:
        ch = source[i]

        # Whitespace
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "\n":
            i += 1
            line += 1
            col = 1
            continue

        # Single-line comment
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                i += 1
            continue

        # Arrow `->`
        if ch == "-" and i + 1 < n and source[i + 1] == ">":
            tokens.append(Token("ARROW", "->", line, col))
            i += 2
            col += 2
            continue

        # Single-char punctuation
        if ch in SINGLE_CHARS:
            tokens.append(Token(SINGLE_CHARS[ch], ch, line, col))
            i += 1
            col += 1
            continue

        # Multi-char operators (used in refinement predicates)
        if i + 1 < n and source[i:i + 2] in (">=", "<=", "==", "!=", "&&", "||"):
            tokens.append(Token("OP", source[i:i + 2], line, col))
            i += 2
            col += 2
            continue

        # Single-char operators (used in refinement predicates)
        if ch in "><+-*/%&!":
            tokens.append(Token("OP", ch, line, col))
            i += 1
            col += 1
            continue

        # Numbers (used in refinement predicates)
        if ch.isdigit():
            start = i
            start_col = col
            while i < n and (source[i].isdigit() or source[i] == "."):
                i += 1
                col += 1
            tokens.append(Token("NUMBER", source[start:i], line, start_col))
            continue

        # Identifiers / keywords
        if ch.isalpha() or ch == "_":
            start = i
            start_col = col
            while i < n and (source[i].isalnum() or source[i] in "_"):
                i += 1
                col += 1
            word = source[start:i]
            kind = KEYWORDS.get(word, "IDENT")
            tokens.append(Token(kind, word, line, start_col))
            continue

        raise LexError(f"Unexpected character {ch!r}", line, col)

    tokens.append(Token("EOF", "", line, col))
    return tokens
