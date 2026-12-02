"""Validation helpers for Minecraft localization strings, JSON, SNBT, and Patchouli."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Minecraft / Java String.format placeholders: %s, %d, %.1f, %1$s, %2$d, %%
# Negative lookbehind (?<!\d) avoids mistaking English percentages like "25% speed" for printf flags.
PRINTF_RE = re.compile(r"(?<!\d)%(?:\d+\$)?[-+#0,]*\d*(?:\.\d+)?[sdifoxXegGaAbhHcCn%]")
# Curly brace placeholders like {0}, {name}, ${var}
BRACE_RE = re.compile(r"\$?\{[a-zA-Z0-9_.-]+\}")
# Minecraft formatting codes (§a, §l, §r, &a, etc.)
SECTION_COLOR_RE = re.compile(r"§[0-9a-fk-orx]")
# Patchouli formatting tags like $(l), $(item), $(l:entry), $()
PATCHOULI_TAG_RE = re.compile(r"\$\([^)]*\)")
# CJK character detector
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
# English word detector (3+ letters)
EN_WORD_RE = re.compile(r"\b[A-Za-z]{3,}\b")


def extract_printf_placeholders(text: str) -> Counter[str]:
    """Extract Java printf-style placeholders, ignoring literal %%."""
    tokens = [m.group(0) for m in PRINTF_RE.finditer(text) if m.group(0) != "%%"]
    return Counter(tokens)


def extract_brace_placeholders(text: str) -> Counter[str]:
    return Counter(m.group(0) for m in BRACE_RE.finditer(text))


def extract_patchouli_tags(text: str) -> list[str]:
    return [m.group(0) for m in PATCHOULI_TAG_RE.finditer(text)]


def validate_translation_pair(
    key: str,
    src: str,
    dst: str,
    *,
    is_patchouli: bool = False,
) -> list[dict[str, Any]]:
    """Validate a single (source, translated) string pair.

    Returns a list of issue dicts: {severity: 'error'|'warn', code: str, detail: str}.
    """
    issues: list[dict[str, Any]] = []
    if not isinstance(dst, str):
        issues.append({"severity": "error", "code": "NOT_STRING", "detail": f"Expected str, got {type(dst).__name__}"})
        return issues

    if src.strip() and not dst.strip():
        issues.append({"severity": "error", "code": "EMPTY_TRANSLATION", "detail": "Translation is empty"})
        return issues

    # 1. Printf placeholder parity
    src_pf = extract_printf_placeholders(src)
    dst_pf = extract_printf_placeholders(dst)
    if src_pf != dst_pf:
        issues.append({
            "severity": "error",
            "code": "PLACEHOLDER_MISMATCH",
            "detail": f"src={dict(src_pf)} vs dst={dict(dst_pf)}",
        })

    # 2. Brace placeholder parity
    src_br = extract_brace_placeholders(src)
    dst_br = extract_brace_placeholders(dst)
    if src_br != dst_br:
        issues.append({
            "severity": "error",
            "code": "BRACE_PLACEHOLDER_MISMATCH",
            "detail": f"src={dict(src_br)} vs dst={dict(dst_br)}",
        })

    # 3. Patchouli tag integrity (check balanced tags and preserved link targets)
    if is_patchouli:
        src_links = [t for t in extract_patchouli_tags(src) if t.startswith(("$(l:", "$(t:", "$(k:"))]
        dst_links = [t for t in extract_patchouli_tags(dst) if t.startswith(("$(l:", "$(t:", "$(k:"))]
        if Counter(src_links) != Counter(dst_links):
            issues.append({
                "severity": "error",
                "code": "PATCHOULI_LINK_MISMATCH",
                "detail": f"src={src_links} vs dst={dst_links}",
            })
        # Check for broken unclosed $(
        if dst.count("$(") != len(extract_patchouli_tags(dst)):
            issues.append({
                "severity": "error",
                "code": "PATCHOULI_UNCLOSED_TAG",
                "detail": "Unclosed $(...) tag detected",
            })

    # 4. Warn if translation still has zero CJK when source has substantial English prose
    # (Skip purely symbolic/code/URL strings)
    cleaned_src = PRINTF_RE.sub("", BRACE_RE.sub("", SECTION_COLOR_RE.sub("", src)))
    en_words = EN_WORD_RE.findall(cleaned_src)
    if len(en_words) >= 3 and not CJK_RE.search(dst) and "http" not in src.lower():
        issues.append({
            "severity": "warn",
            "code": "NO_CJK_IN_TRANSLATION",
            "detail": f"No Chinese characters found for: {src[:80]}",
        })

    # 5. Check newline count large mismatch (warning only)
    if src.count("\n") > 0 and dst.count("\n") == 0 and len(src) > 40:
        issues.append({
            "severity": "warn",
            "code": "NEWLINE_DROPPED",
            "detail": f"src has {src.count(chr(10))} newlines, dst has 0",
        })

    return issues


def validate_lang_dict(
    en_dict: dict[str, str],
    zh_dict: dict[str, str],
    namespace: str = "",
) -> dict[str, Any]:
    """Validate an entire namespace zh_cn dictionary against its en_us dictionary."""
    errors = []
    warnings = []
    missing_keys = []
    covered = 0

    for k, src in en_dict.items():
        if not isinstance(src, str) or not src.strip():
            continue
        if k not in zh_dict or not isinstance(zh_dict[k], str) or not zh_dict[k].strip():
            missing_keys.append(k)
            continue
        covered += 1
        pair_issues = validate_translation_pair(k, src, zh_dict[k])
        for iss in pair_issues:
            rec = {"namespace": namespace, "key": k, **iss}
            if iss["severity"] == "error":
                errors.append(rec)
            else:
                warnings.append(rec)

    total = covered + len(missing_keys)
    return {
        "namespace": namespace,
        "total_keys": total,
        "covered_keys": covered,
        "missing_count": len(missing_keys),
        "coverage_pct": round((covered / total * 100.0) if total else 100.0, 2),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "missing_keys": missing_keys,
    }
