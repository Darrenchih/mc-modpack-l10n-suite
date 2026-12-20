"""Validation helpers for Minecraft localization strings, JSON, SNBT, MiniMessage, and Patchouli."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

# Minecraft / Java String.format placeholders: %s, %d, %.1f, %1$s, %2$d, %%
# Negative lookbehind (?<!\d) avoids mistaking English percentages like "25% speed" for printf flags.
PRINTF_RE = re.compile(r"(?<!\d)%(?:\d+\$)?[-+#0,]*\d*(?:\.\d+)?[sdifoxXegGaAbhHcCn%]")
# Strictly detects any printf token INCLUDING %% (used to check stray single % in String.format contexts)
ANY_PRINTF_TOKEN_RE = re.compile(r"%%|%(?:\d+\$)?[-+#0,]*\d*(?:\.\d+)?[sdifoxXegGaAbhHcCn]")
# Curly brace placeholders like {0}, {name}, ${var}
BRACE_RE = re.compile(r"\$?\{[a-zA-Z0-9_.-]+\}")
# Minecraft formatting codes (§a, §l, §r, etc.)
SECTION_COLOR_RE = re.compile(r"§[0-9a-fk-orx]", re.IGNORECASE)
# Ampersand formatting codes (&a, &l, &r — used in FTB Quests / FancyMenu / Spigot)
AMP_COLOR_RE = re.compile(r"&[0-9a-fk-or]", re.IGNORECASE)
DANGLING_AMP_RE = re.compile(r"&(?![0-9a-fk-or\s&;]|amp;|lt;|gt;|quot;)", re.IGNORECASE)
# Patchouli formatting tags like $(l), $(item), $(l:entry), $()
PATCHOULI_TAG_RE = re.compile(r"\$\([^)]*\)")
# Adventure MiniMessage known formatting tags (strict allowlist + hex color <#rrggbb> to avoid false positives)
MINIMESSAGE_TAG_RE = re.compile(
    r"</?(?:"
    r"black|dark_blue|dark_green|dark_aqua|dark_red|dark_purple|gold|gray|dark_gray|blue|green|aqua|red|light_purple|yellow|white|"
    r"bold|b|italic|i|em|underlined|u|strikethrough|st|obfuscated|obf|reset|newline|br|"
    r"color(?::[^>\s]+)?|colour(?::[^>\s]+)?|c(?::[^>\s]+)?|"
    r"gradient(?::[^>\s]+)?|rainbow(?::[^>\s]+)?|transition(?::[^>\s]+)?|"
    r"hover:[^>]+|click:[^>]+|insertion:[^>]+|font:[^>]+|key:[^>]+|lang:[^>]+|"
    r"#[0-9a-fA-F]{6}"
    r")>",
    re.IGNORECASE,
)
# Dotted Minecraft translation key heuristic (for detecting key-as-value leakage)
DOTTED_KEY_RE = re.compile(r"^[a-z0-9_-]+(?:\.[a-z0-9_/-]+){2,}$")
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


def extract_minimessage_tags(text: str) -> Counter[str]:
    """Extract normalized Adventure MiniMessage tags (preserving tag structure, lowercased)."""
    return Counter(m.group(0).lower() for m in MINIMESSAGE_TAG_RE.finditer(text))


def has_unescaped_percent_in_format_string(src: str, dst: str) -> bool:
    """Detect stray single `%` in `dst` when `src` explicitly uses `%%` (Java String.format literal percent)."""
    if "%%" not in src:
        return False
    # Strip all valid %% and printf specifiers from dst; any remaining '%' will crash String.format
    remainder = ANY_PRINTF_TOKEN_RE.sub("", dst)
    return "%" in remainder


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

    # 0. Key leaked as value (translator accidentally pasted/left raw translation key as value)
    if (
        isinstance(key, str)
        and DOTTED_KEY_RE.match(key)
        and dst.strip() == key
        and src.strip() != key
    ):
        issues.append({
            "severity": "error",
            "code": "KEY_LEAKED_AS_VALUE",
            "detail": f"译文与键名完全相同（疑似键名泄露）: {key}",
        })

    # 1. Printf placeholder parity
    src_pf = extract_printf_placeholders(src)
    dst_pf = extract_printf_placeholders(dst)
    if src_pf != dst_pf:
        issues.append({
            "severity": "error",
            "code": "PLACEHOLDER_MISMATCH",
            "detail": f"src={dict(src_pf)} vs dst={dict(dst_pf)}",
        })

    # 1b. Literal %% / stray unescaped % check (prevents Java UnknownFormatConversionException)
    if has_unescaped_percent_in_format_string(src, dst):
        issues.append({
            "severity": "error",
            "code": "LITERAL_PERCENT_BROKEN",
            "detail": "检测到未转义的孤立 `%`（在格式化模板中应写作 `%%`）",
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

    # 2b. MiniMessage tag parity
    src_mm = extract_minimessage_tags(src)
    if src_mm:
        dst_mm = extract_minimessage_tags(dst)
        if src_mm != dst_mm:
            issues.append({
                "severity": "error",
                "code": "MINIMESSAGE_TAG_MISMATCH",
                "detail": f"src={dict(src_mm)} vs dst={dict(dst_mm)}",
            })

    # 2c. Ampersand color code hygiene (when source uses &a/&l formatting codes)
    if AMP_COLOR_RE.search(src) and DANGLING_AMP_RE.search(dst):
        issues.append({
            "severity": "error",
            "code": "AMPERSAND_COLOR_BROKEN",
            "detail": "检测到损坏或不合法的 & 颜色/样式代码",
        })

    # 3. Patchouli tag integrity (check both explicit Patchouli files AND lang strings containing $(...) macros)
    check_patchouli = is_patchouli or bool(PATCHOULI_TAG_RE.search(src))
    if check_patchouli:
        src_links = [t for t in extract_patchouli_tags(src) if t.startswith(("$(l:", "$(t:", "$(k:"))]
        dst_links = [t for t in extract_patchouli_tags(dst) if t.startswith(("$(l:", "$(t:", "$(k:"))]
        if Counter(src_links) != Counter(dst_links):
            issues.append({
                "severity": "error",
                "code": "PATCHOULI_LINK_MISMATCH",
                "detail": f"src={src_links} vs dst={dst_links}",
            })
        if dst.count("$(") != len(extract_patchouli_tags(dst)):
            issues.append({
                "severity": "error",
                "code": "PATCHOULI_UNCLOSED_TAG",
                "detail": "Unclosed $(...) tag detected",
            })

    # 4. Warn if translation still has zero CJK when source has substantial English prose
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
    *,
    is_patchouli: bool = False,
) -> dict[str, Any]:
    """Validate an entire translated dictionary against its en_us source."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    unknown_keys: list[str] = []

    for k, v in zh_dict.items():
        if k not in en_dict:
            unknown_keys.append(k)
            continue
        pair_issues = validate_translation_pair(k, en_dict[k], v, is_patchouli=is_patchouli)
        for iss in pair_issues:
            rec = {"key": k, **iss}
            if iss["severity"] == "error":
                errors.append(rec)
            else:
                warnings.append(rec)

    return {
        "ok": len(errors) == 0,
        "checked_keys": len(zh_dict) - len(unknown_keys),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "unknown_key_count": len(unknown_keys),
        "errors": errors[:100],
        "warnings": warnings[:100],
        "unknown_keys": unknown_keys[:50],
    }
