"""In-Game UI Overflow, Format Hygiene, and Cross-Mod Terminology Consistency Linter (Pure Local Static QA).

Runs in milliseconds before packaging a resource pack to surface:
  1. UI Overflow Risks: Estimates Minecraft bitmap font pixel width against GUI button, tab, and title limits.
  2. Formatting / Color-Code Hygiene: Detects dangling `§` codes, unescaped newlines in single-line titles, or control chars.
  3. Cross-Mod Terminology Conflicts: Flags identical English item/block/concept names translated inconsistently
     across different mods in the same modpack (e.g. `Steel Dust` -> `钢粉` vs `钢铁粉末`).
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .registry import VerifiedModRegistry, normalize_locale
from .scanner import ModpackScanResult

COLOR_STRIP_RE = re.compile(r"[§&][0-9a-fk-or]", re.IGNORECASE)
DANGLING_SECTION_RE = re.compile(r"§(?![0-9a-fk-or])", re.IGNORECASE)
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# Minecraft default font approximate rendered pixel widths (px)
# GUI buttons/keybinds/tabs are typically ~150px wide; item/block names fit cleanly under ~220px
UI_WIDTH_LIMITS = (
    (("key.", "gui.", "menu.", "category.", "itemGroup.", "itemgroup.", "creativetab."), 155, "GUI 按钮/标签过长，可能超出边框"),
    (("advancement.", "advancements."), 210, "进度标题过长，弹窗可能截断"),
    (("item.", "block.", "entity.", "fluid."), 225, "物品/方块/生物名称过长，物品栏提示可能过宽"),
)


def estimate_mc_pixel_width(text: str) -> float:
    """Estimate rendered pixel width in Minecraft's default bitmap font (ignoring § color codes)."""
    clean = COLOR_STRIP_RE.sub("", text)
    width = 0.0
    for ch in clean:
        cp = ord(ch)
        if cp > 0x2E7F:  # CJK / full-width punctuation
            width += 9.0
        elif ch in "il.,':;!| ":
            width += 3.0
        elif ch in "mwMW@#%":
            width += 7.0
        else:
            width += 5.5
    return width


def _key_width_rule(key: str) -> tuple[int, str] | None:
    kl = key.lower()
    # Skip multi-line descriptions, tooltips, lore, summaries, config comments
    if any(tok in kl for tok in (".desc", ".description", ".tooltip", ".lore", ".info", ".comment", ".summary", ".text", ".jei", "book", "ponder", "quest")):
        return None
    if kl.startswith(("advancement.", "advancements.")) and not kl.endswith(".title"):
        return None
    for prefixes, limit_px, reason in UI_WIDTH_LIMITS:
        if kl.startswith(prefixes):
            return limit_px, reason
    return None


def run_modpack_qa_lint(
    scan: ModpackScanResult,
    registry: VerifiedModRegistry,
    *,
    mode: str = "all_verified",
    target_locale: str = "zh_cn",
    max_samples: int = 80,
) -> dict[str, Any]:
    """Run full static UI overflow + formatting + cross-mod terminology consistency QA on a scanned modpack."""
    loc = normalize_locale(target_locale)
    match_res = registry.match_instance_strict(scan, mode=mode, target_locale=loc)
    matched_lang = match_res["matched_lang"]
    tw_conv = registry.get_tw_converter() if loc == "zh_tw" else None

    overflow_warnings: list[dict[str, Any]] = []
    format_warnings: list[dict[str, Any]] = []
    # en_clean_lower -> {zh_clean: set(namespaces)}
    en_to_zh_mods: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    en_display_case: dict[str, str] = {}

    checked_keys = 0

    for ns in sorted(scan.mod_en.keys()):
        en_dict = scan.mod_en[ns]
        if loc == "zh_tw":
            effective = dict(scan.mod_zh_tw.get(ns, {}))
            if tw_conv is not None:
                for k, v in scan.mod_zh.get(ns, {}).items():
                    effective.setdefault(k, tw_conv.convert(v))
        else:
            effective = dict(scan.mod_zh.get(ns, {}))
        effective.update(matched_lang.get(ns, {}))

        for k, en_src in en_dict.items():
            zh_val = effective.get(k)
            if not zh_val or not isinstance(zh_val, str):
                continue
            checked_keys += 1

            # 1. Formatting / control char checks
            if DANGLING_SECTION_RE.search(zh_val):
                format_warnings.append({
                    "namespace": ns, "key": k, "code": "DANGLING_SECTION_SIGN",
                    "value": zh_val[:80], "detail": "检测到未配对的 § 格式符号",
                })
            elif CONTROL_CHAR_RE.search(zh_val):
                format_warnings.append({
                    "namespace": ns, "key": k, "code": "CONTROL_CHAR",
                    "value": repr(zh_val[:60]), "detail": "包含非法不可见控制字符",
                })

            # 2. UI width / overflow check
            rule = _key_width_rule(k)
            if rule is not None:
                limit_px, reason = rule
                if "\n" in zh_val:
                    format_warnings.append({
                        "namespace": ns, "key": k, "code": "NEWLINE_IN_SINGLE_LINE_UI",
                        "value": zh_val[:80], "detail": "单行名称/按钮包含换行符，可能导致 UI 错位",
                    })
                px = estimate_mc_pixel_width(zh_val)
                src_px = estimate_mc_pixel_width(en_src)
                # Flag only when translated text exceeds BOTH absolute pixel threshold AND is significantly wider than source
                if px > limit_px and px > src_px * 1.25:
                    overflow_warnings.append({
                        "namespace": ns,
                        "key": k,
                        "en": en_src[:80],
                        "zh": zh_val[:80],
                        "est_px": round(px, 1),
                        "limit_px": limit_px,
                        "reason": reason,
                    })

            # 3. Cross-mod terminology consistency (items, blocks, entities, fluids only)
            if k.startswith(("item.", "block.", "entity.", "fluid.")) and not any(
                k.endswith(suf) for suf in (".desc", ".description", ".tooltip", ".info")
            ):
                en_clean = COLOR_STRIP_RE.sub("", en_src).strip()
                zh_clean = COLOR_STRIP_RE.sub("", zh_val).strip()
                if 4 <= len(en_clean) <= 36 and "\n" not in en_clean and "%" not in en_clean and zh_clean:
                    low = en_clean.lower()
                    en_display_case.setdefault(low, en_clean)
                    en_to_zh_mods[low][zh_clean].add(ns)

    # Identify real cross-mod terminology conflicts (>=2 distinct translations across >=2 different mods)
    term_conflicts: list[dict[str, Any]] = []
    for low, variants in en_to_zh_mods.items():
        if len(variants) >= 2:
            all_nss = set().union(*variants.values())
            if len(all_nss) >= 2:
                term_conflicts.append({
                    "en": en_display_case[low],
                    "variant_count": len(variants),
                    "mod_count": len(all_nss),
                    "variants": [
                        {"zh": zv, "mods": sorted(ms)[:6], "mod_count": len(ms)}
                        for zv, ms in sorted(variants.items(), key=lambda x: (-len(x[1]), x[0]))
                    ],
                })

    overflow_warnings.sort(key=lambda x: -x["est_px"])
    term_conflicts.sort(key=lambda x: (-x["mod_count"], -x["variant_count"], x["en"]))

    # Compute a clean 0–100 health score
    penalty = min(40.0, len(format_warnings) * 2.0) + min(30.0, len(overflow_warnings) * 0.25) + min(30.0, len(term_conflicts) * 0.4)
    health_score = max(0, round(100.0 - penalty))

    return {
        "target_locale": loc,
        "checked_keys": checked_keys,
        "health_score": health_score,
        "overflow_count": len(overflow_warnings),
        "format_count": len(format_warnings),
        "conflict_count": len(term_conflicts),
        "overflow_samples": overflow_warnings[:max_samples],
        "format_samples": format_warnings[:max_samples],
        "conflict_samples": term_conflicts[:max_samples],
    }
