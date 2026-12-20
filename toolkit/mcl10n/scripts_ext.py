"""Extended Modpack Localization Engine: KubeJS (lang + scripts), FancyMenu UI, and Patchouli Books.

Eliminates localization blind spots outside standard mod `.jar` files:
  1. KubeJS (`kubejs/assets/<ns>/lang/*.json` + `kubejs/client_scripts|startup_scripts/*.js` tooltips/names)
  2. FancyMenu (`config/fancymenu/customization/*.txt` button labels & hover labels)
  3. Patchouli Books (`patchouli_books/` missing target locale inside mods or kubejs)

All write operations are non-destructive:
  - KubeJS lang writes lossless `lang/{target_locale}.json` without mutating `en_us.json`.
  - FancyMenu patches always create clean backups + `RESTORE_ORIGINAL.ps1` rollback script.
  - Supports both `zh_cn` and `zh_tw` (with one-click KubeJS `zh_cn -> zh_tw` Taiwan adaptation).
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from .packager import backup_file_if_needed, write_rollback_script
from .registry import VerifiedModRegistry, has_traditional_chinese, normalize_locale
from .scanner import safe_load_json_bytes, scan_instance
from .validator import validate_translation_pair
from .zh_tw import has_simplified_chinese

# FancyMenu translatable properties in customization/*.txt
FANCYMENU_PROP_RE = re.compile(
    r"^(\s*(?:label|hoverlabel|title|button_label|tooltip|text)\s*=\s*)(.+?)\s*$",
    re.IGNORECASE,
)

# KubeJS & PonderJS safe string extraction patterns (tooltips / display names / Ponder scene.text / player.tell / Text.of / Component.literal)
KUBEJS_CALL_RE = re.compile(
    r"""(?:\.(?:displayName|tooltip|add|addAdvanced|text|title|tell|renameItem|setStatusMessage)\s*\([^)]*?|Text\.of\s*\(|Component\.literal\s*\()(['"])((?:\\.|(?!\1)[^\\\n]){3,240})\1""",
)

# Skip pure MC IDs, tags, file paths, placeholders, or JS code snippets
_ID_LIKE_RE = re.compile(r"^[#@]?[a-z0-9_.-]+:[a-z0-9_./-]+$|^[a-z0-9_./\\-]+\.(?:png|ogg|json|txt|mcmeta)$", re.IGNORECASE)


def _has_english_words(text: str) -> bool:
    s = text.strip()
    if not s or _ID_LIKE_RE.match(s):
        return False
    if s.startswith(("{", "[", "$(")) and s.endswith(("}", "]", "$()")):
        return False
    cleaned = re.sub(r"[&§][0-9a-fk-or]|%(?:\d+\$)?[.\d]*[sdif]|%[A-Za-z0-9_]+%", "", s)
    return bool(re.search(r"[A-Za-z]{2,}", cleaned))


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def scan_modpack_extras(
    instance_dir: str,
    *,
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Scan KubeJS lang & scripts, FancyMenu customization files, and Patchouli books for missing translations."""
    loc = normalize_locale(target_locale)
    inst = os.path.abspath(instance_dir)

    # 1. KubeJS assets/*/lang/
    kjs_lang_missing: dict[str, dict[str, str]] = {}
    kjs_lang_total = 0
    kjs_lang_has_target = 0
    kjs_cn_files_count = 0
    kjs_assets = os.path.join(inst, "kubejs", "assets")
    if os.path.isdir(kjs_assets):
        for ns in sorted(os.listdir(kjs_assets)):
            lang_dir = os.path.join(kjs_assets, ns, "lang")
            en_fp = os.path.join(lang_dir, "en_us.json")
            if not os.path.isfile(en_fp):
                continue
            with open(en_fp, "rb") as f:
                en_data = safe_load_json_bytes(f.read())
            if not isinstance(en_data, dict):
                continue
            en_clean = {str(k): v for k, v in en_data.items() if isinstance(v, str) and v.strip()}
            if not en_clean:
                continue

            cn_fp = os.path.join(lang_dir, "zh_cn.json")
            if os.path.isfile(cn_fp):
                kjs_cn_files_count += 1
            tgt_fp = os.path.join(lang_dir, f"{loc}.json")
            tgt_data: dict[str, str] = {}
            if os.path.isfile(tgt_fp):
                with open(tgt_fp, "rb") as f:
                    parsed = safe_load_json_bytes(f.read())
                if isinstance(parsed, dict):
                    tgt_data = {str(k): v for k, v in parsed.items() if isinstance(v, str) and v.strip()}

            miss = {}
            for k, v in en_clean.items():
                kjs_lang_total += 1
                if k in tgt_data and (_has_cjk(tgt_data[k]) or not _has_english_words(v)):
                    kjs_lang_has_target += 1
                elif _has_english_words(v):
                    miss[k] = v
                else:
                    kjs_lang_has_target += 1
            if miss:
                kjs_lang_missing[ns] = miss

    # 2. KubeJS client_scripts, startup_scripts & server_scripts string literals (tooltips / PonderJS / chat messages)
    kjs_script_hits: dict[str, dict[str, str]] = {}
    kjs_script_files = 0
    kjs_script_strings = 0
    for sub in ("client_scripts", "startup_scripts", "server_scripts"):
        sdir = os.path.join(inst, "kubejs", sub)
        if not os.path.isdir(sdir):
            continue
        for r, _, fs in os.walk(sdir):
            for fn in sorted(fs):
                if not fn.lower().endswith(".js"):
                    continue
                fp = os.path.join(r, fn)
                rel = os.path.relpath(fp, inst).replace("\\", "/")
                kjs_script_files += 1
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read()
                except Exception:
                    continue
                found: dict[str, str] = {}
                for idx, m in enumerate(KUBEJS_CALL_RE.finditer(content)):
                    val = m.group(2)
                    if _has_english_words(val) and not _has_cjk(val):
                        found[f"line_{content.count(chr(10), 0, m.start()) + 1}_{idx}"] = val
                if found:
                    kjs_script_hits[rel] = found
                    kjs_script_strings += len(found)

    # 3. FancyMenu customization/*.txt
    fm_missing: dict[str, dict[str, str]] = {}
    fm_files_total = 0
    fm_entries_missing = 0
    fm_dir = os.path.join(inst, "config", "fancymenu", "customization")
    if os.path.isdir(fm_dir):
        for r, _, fs in os.walk(fm_dir):
            for fn in sorted(fs):
                if not fn.lower().endswith(".txt"):
                    continue
                fp = os.path.join(r, fn)
                rel = os.path.relpath(fp, inst).replace("\\", "/")
                fm_files_total += 1
                try:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()
                except Exception:
                    continue
                file_miss: dict[str, str] = {}
                for line_no, line in enumerate(lines, 1):
                    m = FANCYMENU_PROP_RE.match(line)
                    if not m:
                        continue
                    val = m.group(2).strip()
                    # Skip FancyMenu dynamic placeholders like {"placeholder":"..."} or %...% only
                    if val.startswith("{") and '"placeholder"' in val:
                        continue
                    if _has_english_words(val) and not _has_cjk(val):
                        file_miss[f"L{line_no}"] = val
                if file_miss:
                    fm_missing[rel] = file_miss
                    fm_entries_missing += len(file_miss)

    # 4. Patchouli Books missing target locale
    scan = scan_instance(inst, include_rp_overrides=False)
    book_flag = "has_builtin_zh_tw" if loc == "zh_tw" else "has_builtin_zh"
    patchouli_missing = [b for b in scan.patchouli_books if not b.get(book_flag)]

    return {
        "instance_dir": inst,
        "target_locale": loc,
        "kubejs_lang": {
            "namespaces_missing": len(kjs_lang_missing),
            "total_keys": kjs_lang_total,
            "already_localized": kjs_lang_has_target,
            "missing_keys": sum(len(v) for v in kjs_lang_missing.values()),
            "has_zh_cn_files": kjs_cn_files_count,
            "missing_by_ns": kjs_lang_missing,
        },
        "kubejs_scripts": {
            "files_scanned": kjs_script_files,
            "files_with_english": len(kjs_script_hits),
            "translatable_strings": kjs_script_strings,
            "by_file": kjs_script_hits,
        },
        "fancymenu": {
            "files_scanned": fm_files_total,
            "files_with_english": len(fm_missing),
            "missing_entries": fm_entries_missing,
            "missing_by_file": fm_missing,
        },
        "patchouli": {
            "total_en_pages": len(scan.patchouli_books),
            "missing_pages": len(patchouli_missing),
            "namespaces": sorted({b["namespace"] for b in patchouli_missing}),
        },
    }


def convert_kubejs_cn_to_tw(
    instance_dir: str,
    registry: VerifiedModRegistry,
    *,
    overwrite_existing_tw: bool = False,
) -> dict[str, Any]:
    """One-click adapt existing `kubejs/assets/*/lang/zh_cn.json` into authentic Taiwan `zh_tw.json`."""
    inst = os.path.abspath(instance_dir)
    kjs_assets = os.path.join(inst, "kubejs", "assets")
    if not os.path.isdir(kjs_assets):
        raise ValueError(f"未在 {inst} 中找到 kubejs/assets 目录")

    tw_conv = registry.get_tw_converter()
    converted_ns = 0
    converted_keys = 0

    for ns in sorted(os.listdir(kjs_assets)):
        lang_dir = os.path.join(kjs_assets, ns, "lang")
        cn_fp = os.path.join(lang_dir, "zh_cn.json")
        if not os.path.isfile(cn_fp):
            continue
        with open(cn_fp, "rb") as f:
            cn_data = safe_load_json_bytes(f.read())
        if not isinstance(cn_data, dict) or not cn_data:
            continue

        tw_fp = os.path.join(lang_dir, "zh_tw.json")
        existing_tw: dict[str, str] = {}
        if os.path.isfile(tw_fp):
            with open(tw_fp, "rb") as f:
                parsed = safe_load_json_bytes(f.read())
            if isinstance(parsed, dict):
                existing_tw = {str(k): v for k, v in parsed.items() if isinstance(v, str)}

        changed = False
        for k, v in cn_data.items():
            if not isinstance(v, str) or not v.strip():
                continue
            if not overwrite_existing_tw and k in existing_tw:
                continue
            existing_tw[str(k)] = tw_conv.convert(v)
            converted_keys += 1
            changed = True

        if changed:
            if os.path.isfile(tw_fp):
                backup_file_if_needed(inst, tw_fp)
            with open(tw_fp, "w", encoding="utf-8") as f:
                json.dump(existing_tw, f, ensure_ascii=False, indent=2, sort_keys=True)
            converted_ns += 1

    return {
        "converted_namespaces": converted_ns,
        "converted_keys": converted_keys,
        "tw_engine": tw_conv.engine_name,
    }


def export_extras_ai_bundle(
    instance_dir: str,
    out_dir: str,
    registry: VerifiedModRegistry,
    *,
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Export KubeJS lang + FancyMenu missing texts into an AI-ready translation task bundle."""
    loc = normalize_locale(target_locale)
    res = scan_modpack_extras(instance_dir, target_locale=loc)
    os.makedirs(out_dir, exist_ok=True)

    kjs_dir = os.path.join(out_dir, "pending_kubejs_lang")
    fm_dir = os.path.join(out_dir, "pending_fancymenu")
    os.makedirs(kjs_dir, exist_ok=True)
    os.makedirs(fm_dir, exist_ok=True)

    all_texts: list[str] = []
    for ns, kv in sorted(res["kubejs_lang"]["missing_by_ns"].items()):
        with open(os.path.join(kjs_dir, f"{ns}.json"), "w", encoding="utf-8") as f:
            json.dump(kv, f, ensure_ascii=False, indent=2, sort_keys=True)
        all_texts.extend(kv.values())

    for rel, kv in sorted(res["fancymenu"]["missing_by_file"].items()):
        safe = rel.replace("/", "__").replace("\\", "__") + ".json"
        with open(os.path.join(fm_dir, safe), "w", encoding="utf-8") as f:
            json.dump({"file": rel, "entries": kv}, f, ensure_ascii=False, indent=2)
        all_texts.extend(kv.values())

    glossary_block = registry.load_glossaries().format_prompt_block(all_texts, max_terms=100)
    if loc == "zh_tw" and glossary_block:
        glossary_block = registry.get_tw_converter().convert(glossary_block)

    lang_desc = "台灣正體繁體中文 (zh_tw)" if loc == "zh_tw" else "纯简体中文 (zh_cn)"
    prompt_md = f"""# 给你的 AI 的整合包脚本与界面文案汉化任务包（KubeJS + FancyMenu）

- 目标整合包：`{res['instance_dir']}`
- 目标语言：**{lang_desc}**
- 待译 KubeJS 语言命名空间：**{res['kubejs_lang']['namespaces_missing']}** 个（{res['kubejs_lang']['missing_keys']} 条，位于 `pending_kubejs_lang/*.json`）
- 待译 FancyMenu 菜单文件：**{res['fancymenu']['files_with_english']}** 个（{res['fancymenu']['missing_entries']} 条，位于 `pending_fancymenu/*.json`）

## 输出规范
1. 将翻译好的 KubeJS 语言 JSON 原名存入同级目录 `translated_kubejs_lang/`；FancyMenu JSON 原名存入 `translated_fancymenu/`。
2. 严禁修改任何键名、行号键（`L12`）、`%s`/`&x`/`§x`/`\\n` 占位符及格式码。
3. 完成后运行：`python -m mcl10n extras-apply "{res['instance_dir']}" "{os.path.abspath(out_dir)}" --locale {loc}` 自动校验、备份并写入！

{glossary_block}
"""
    prompt_path = os.path.join(out_dir, "PROMPT_FOR_YOUR_AI_EXTRAS.md")
    with open(prompt_path, "w", encoding="utf-8") as f:
        f.write(prompt_md)

    return {
        "out_dir": os.path.abspath(out_dir),
        "prompt_file": prompt_path,
        "target_locale": loc,
        "kubejs_missing_keys": res["kubejs_lang"]["missing_keys"],
        "fancymenu_missing_entries": res["fancymenu"]["missing_entries"],
        "kubejs_script_strings": res["kubejs_scripts"]["translatable_strings"],
        "patchouli_missing_pages": res["patchouli"]["missing_pages"],
    }


def apply_extras_translations(
    instance_dir: str,
    bundle_dir: str,
    *,
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Validate and safely write translated KubeJS lang JSONs & FancyMenu txt patches (with full backup)."""
    loc = normalize_locale(target_locale)
    inst = os.path.abspath(instance_dir)
    kjs_in = os.path.join(bundle_dir, "translated_kubejs_lang")
    fm_in = os.path.join(bundle_dir, "translated_fancymenu")

    kjs_written_ns = 0
    kjs_written_keys = 0
    fm_patched_files = 0
    fm_patched_lines = 0
    rejected: list[dict[str, str]] = []

    def _check_purity(val: str) -> str | None:
        if loc == "zh_tw" and has_simplified_chinese(val):
            return "SIMPLIFIED_CHINESE_DETECTED"
        if loc == "zh_cn" and has_traditional_chinese(val):
            return "TRADITIONAL_CHINESE_DETECTED"
        return None

    # 1. Apply KubeJS lang files
    if os.path.isdir(kjs_in):
        for fn in sorted(os.listdir(kjs_in)):
            if not fn.endswith(".json"):
                continue
            ns = fn[:-5]
            with open(os.path.join(kjs_in, fn), "r", encoding="utf-8-sig") as f:
                tr_data = json.load(f)
            if not isinstance(tr_data, dict):
                continue
            lang_dir = os.path.join(inst, "kubejs", "assets", ns, "lang")
            en_fp = os.path.join(lang_dir, "en_us.json")
            en_data: dict[str, str] = {}
            if os.path.isfile(en_fp):
                with open(en_fp, "rb") as f:
                    parsed = safe_load_json_bytes(f.read())
                if isinstance(parsed, dict):
                    en_data = {str(k): v for k, v in parsed.items() if isinstance(v, str)}

            tgt_fp = os.path.join(lang_dir, f"{loc}.json")
            existing: dict[str, str] = {}
            if os.path.isfile(tgt_fp):
                with open(tgt_fp, "rb") as f:
                    parsed = safe_load_json_bytes(f.read())
                if isinstance(parsed, dict):
                    existing = {str(k): v for k, v in parsed.items() if isinstance(v, str)}

            added = 0
            for k, v in tr_data.items():
                if not isinstance(v, str) or not v.strip():
                    continue
                perr = _check_purity(v)
                if perr:
                    rejected.append({"scope": f"kubejs:{ns}", "key": str(k), "error": perr})
                    continue
                if k in en_data:
                    hard = [x for x in validate_translation_pair(str(k), en_data[k], v) if x["severity"] == "error"]
                    if hard:
                        rejected.append({"scope": f"kubejs:{ns}", "key": str(k), "error": hard[0]["code"]})
                        continue
                existing[str(k)] = v
                added += 1

            if added > 0:
                os.makedirs(lang_dir, exist_ok=True)
                if os.path.isfile(tgt_fp):
                    backup_file_if_needed(inst, tgt_fp)
                with open(tgt_fp, "w", encoding="utf-8") as f:
                    json.dump(existing, f, ensure_ascii=False, indent=2, sort_keys=True)
                kjs_written_ns += 1
                kjs_written_keys += added

    # 2. Apply FancyMenu patches safely by line number
    if os.path.isdir(fm_in):
        for fn in sorted(os.listdir(fm_in)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(fm_in, fn), "r", encoding="utf-8-sig") as f:
                obj = json.load(f)
            if not isinstance(obj, dict) or "file" not in obj or not isinstance(obj.get("entries"), dict):
                continue
            rel = obj["file"].replace("\\", "/")
            target_fp = os.path.join(inst, rel.replace("/", os.sep))
            if not os.path.isfile(target_fp):
                continue

            backup_fp = backup_file_if_needed(inst, target_fp)
            with open(backup_fp, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            changed_here = 0
            for lk, new_val in obj["entries"].items():
                if not isinstance(new_val, str) or not new_val.strip() or not lk.startswith("L"):
                    continue
                perr = _check_purity(new_val)
                if perr:
                    rejected.append({"scope": rel, "key": lk, "error": perr})
                    continue
                try:
                    idx = int(lk[1:]) - 1
                except ValueError:
                    continue
                if 0 <= idx < len(lines):
                    m = FANCYMENU_PROP_RE.match(lines[idx])
                    if m:
                        eol = "\r\n" if lines[idx].endswith("\r\n") else "\n"
                        lines[idx] = f"{m.group(1)}{new_val.replace(chr(10), ' ')}{eol}"
                        changed_here += 1

            if changed_here > 0:
                with open(target_fp, "w", encoding="utf-8") as f:
                    f.writelines(lines)
                fm_patched_files += 1
                fm_patched_lines += changed_here

    rollback = write_rollback_script(inst) if (kjs_written_ns > 0 or fm_patched_files > 0) else ""
    return {
        "target_locale": loc,
        "kubejs_written_namespaces": kjs_written_ns,
        "kubejs_written_keys": kjs_written_keys,
        "fancymenu_patched_files": fm_patched_files,
        "fancymenu_patched_lines": fm_patched_lines,
        "rejected_count": len(rejected),
        "rejected_samples": rejected[:15],
        "rollback_script": rollback,
    }
