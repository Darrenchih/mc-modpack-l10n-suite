"""Safe, lossless FTB Quests SNBT text extractor and patcher.

Targets user-visible text fields (`title`, `subtitle`, `description`, `text`) in
FTB Quests `.snbt` files without touching item IDs, coordinates, quest IDs, NBT
data, or formatting structure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Target field keys in FTB Quests SNBT that hold player-facing text
TRANSLATABLE_KEYS = {"title", "subtitle", "description"}


@dataclass
class SnbtSpan:
    span_id: str
    file_rel: str
    field: str
    start: int  # index of opening quote
    end: int    # index right after closing quote
    raw_value: str  # decoded string content


def _unescape_snbt_string(inner: str) -> str:
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        ch = inner[i]
        if ch == "\\" and i + 1 < n:
            nxt = inner[i + 1]
            if nxt == '"':
                out.append('"')
            elif nxt == "\\":
                out.append("\\")
            elif nxt == "n":
                out.append("\n")
            elif nxt == "t":
                out.append("\t")
            else:
                out.append("\\" + nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _escape_snbt_string(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\n", "\\n")
    )


def _read_quoted(text: str, pos: int) -> tuple[str, int]:
    """Read a double-quoted SNBT string starting at pos (where text[pos] == '\"')."""
    assert text[pos] == '"'
    i = pos + 1
    n = len(text)
    buf: list[str] = []
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            buf.append(ch)
            buf.append(text[i + 1])
            i += 2
            continue
        if ch == '"':
            return _unescape_snbt_string("".join(buf)), i + 1
        buf.append(ch)
        i += 1
    raise ValueError(f"Unterminated SNBT string at offset {pos}")


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    return pos


def extract_snbt_spans(text: str, file_rel: str) -> list[SnbtSpan]:
    """Extract all translatable `title`, `subtitle`, and `description` string spans."""
    spans: list[SnbtSpan] = []
    key_re = re.compile(r'(?<![A-Za-z0-9_])(title|subtitle|description)\s*:')
    idx = 0

    for m in key_re.finditer(text):
        # Skip matches that occur inside a quoted string by counting unescaped quotes on the same line
        line_start = text.rfind("\n", 0, m.start()) + 1
        prefix = text[line_start : m.start()]
        if prefix.count('"') % 2 == 1:
            continue

        field = m.group(1)
        pos = _skip_ws(text, m.end())
        if pos >= len(text):
            continue

        if text[pos] == '"':
            val, end_pos = _read_quoted(text, pos)
            if _should_translate_snbt_value(val):
                idx += 1
                spans.append(SnbtSpan(
                    span_id=f"{file_rel}#{idx:04d}",
                    file_rel=file_rel,
                    field=field,
                    start=pos,
                    end=end_pos,
                    raw_value=val,
                ))
        elif text[pos] == "[":
            # Array of strings (typical for description: [ "...", "..." ])
            pos += 1
            n = len(text)
            while pos < n:
                pos = _skip_ws(text, pos)
                if pos >= n or text[pos] == "]":
                    break
                if text[pos] == ",":
                    pos += 1
                    continue
                if text[pos] == '"':
                    val, end_pos = _read_quoted(text, pos)
                    if _should_translate_snbt_value(val):
                        idx += 1
                        spans.append(SnbtSpan(
                            span_id=f"{file_rel}#{idx:04d}",
                            file_rel=file_rel,
                            field=field,
                            start=pos,
                            end=end_pos,
                            raw_value=val,
                        ))
                    pos = end_pos
                else:
                    # Non-string element inside list; bail out of this list safely
                    break

    return spans


def _should_translate_snbt_value(val: str) -> bool:
    s = val.strip()
    if not s:
        return False
    # Skip FTB Quests pure image/directive/lang-key tags like "{image:...}" or "{@pagebreak}" or "{ftbquests...}"
    if s.startswith("{") and s.endswith("}"):
        if s.startswith(("{image:", "{@")) or " " not in s:
            return False
    # Skip pure color codes / separators
    stripped = re.sub(r"&[0-9a-fk-or]", "", s)
    stripped = re.sub(r"§[0-9a-fk-or]", "", stripped)
    if not re.search(r"[A-Za-z]", stripped):
        return False
    return True


def apply_snbt_translations(text: str, spans: list[SnbtSpan], translations: dict[str, str]) -> str:
    """Apply translated strings to SNBT content in reverse offset order (100% lossless)."""
    pieces = list(text)
    # Replace from back to front so earlier offsets remain exact
    out = text
    for sp in sorted(spans, key=lambda s: s.start, reverse=True):
        tr = translations.get(sp.span_id)
        if isinstance(tr, str) and tr.strip():
            encoded = '"' + _escape_snbt_string(tr) + '"'
            out = out[: sp.start] + encoded + out[sp.end :]
    return out


def validate_snbt_syntax(text: str) -> list[str]:
    """Basic structural validation: balanced quotes, braces, and brackets outside strings."""
    errors: list[str] = []
    stack: list[str] = []
    in_str = False
    i = 0
    n = len(text)
    line = 1
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch in "{[":
                stack.append(ch)
            elif ch in "}]":
                if not stack:
                    errors.append(f"Unmatched '{ch}' at line {line}")
                else:
                    top = stack.pop()
                    if (top == "{" and ch != "}") or (top == "[" and ch != "]"):
                        errors.append(f"Mismatched '{top}' vs '{ch}' at line {line}")
        i += 1
    if in_str:
        errors.append("Unterminated string literal at EOF")
    if stack:
        errors.append(f"Unclosed delimiters at EOF: {stack}")
    return errors
