"""Universal FTB Quests Localization Engine (v1.16-1.20 inline SNBT + v1.21+ multi-language lang/ SNBT).

Key innovations:
  1. Auto-detects FTB Quests architecture:
     - `lang_v21`: Modern `config/ftbquests/quests/lang/en_us/` -> writes lossless `lang/zh_cn/`
       without touching quest logic files (players can switch EN/ZH live in-game).
     - `inline_legacy`: Classic `config/ftbquests/quests/chapters/*.snbt` -> lossless offset patcher
       with automatic full backup and rollback script.
  2. Mod-Aware Item/Block/Entity Grounding:
     Cross-references the instance's actual mods + external `mc-l10n-library` to inject the EXACT
     in-game Chinese names of items/blocks/entities/biomes mentioned in quest prose, preventing
     mismatch between quest text and JEI/inventory names!
  3. Cross-Modpack Translation Memory (`mc-l10n-library/ftb_tm/tm_zh_cn.json`):
     Hashes normalized English quest sentences so modpack updates (e.g. ATM10 8.6 -> 8.7) or shared
     chapters across packs reuse verified translations automatically at zero cost.
  4. Strict FTB Format Guard:
     Preserves `{image:...}`, `{@pagebreak}`, `&x`/`§x` color codes, `\\n` line breaks, quotes,
     and validates SNBT balanced braces/brackets before writing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any

from .packager import backup_file_if_needed, write_rollback_script
from .registry import VerifiedModRegistry, has_traditional_chinese, normalize_locale
from .scanner import scan_instance
from .snbt import (
    _escape_snbt_string,
    _read_quoted,
    _skip_ws,
    apply_snbt_translations,
    extract_snbt_spans,
    validate_snbt_syntax,
)
from .zh_tw import TaiwanTraditionalConverter, has_simplified_chinese

COLOR_CODE_RE = re.compile(r"[&§][0-9a-fk-or]", re.IGNORECASE)
IMAGE_TAG_RE = re.compile(r"\{(?:image:|@)[^}]*\}")
FTB_LANG_KEY_RE = re.compile(r'(?<![A-Za-z0-9_.\-])([A-Za-z0-9_.\-]+)\s*:')


def normalize_for_tm(text: str) -> str:
    """Normalize whitespace for exact TM lookup while keeping formatting codes intact."""
    return re.sub(r"\s+", " ", text.strip())


def tm_hash(text: str) -> str:
    return hashlib.sha256(normalize_for_tm(text).encode("utf-8")).hexdigest()[:16]


def detect_ftb_layout(instance_dir: str) -> tuple[str, str]:
    """Return (layout_type, quests_root_dir).

    layout_type in {'lang_v21', 'inline_legacy', 'none'}.
    """
    quests_dir = os.path.join(os.path.abspath(instance_dir), "config", "ftbquests", "quests")
    if not os.path.isdir(quests_dir):
        # Allow pointing directly to the `quests/` folder itself
        if os.path.isdir(os.path.join(instance_dir, "chapters")) or os.path.isdir(os.path.join(instance_dir, "lang")):
            quests_dir = os.path.abspath(instance_dir)
        else:
            return "none", ""

    lang_en = os.path.join(quests_dir, "lang", "en_us")
    if os.path.isdir(lang_en):
        return "lang_v21", quests_dir
    if os.path.isdir(os.path.join(quests_dir, "chapters")):
        return "inline_legacy", quests_dir
    return "none", ""


def parse_ftb_lang_snbt(text: str) -> dict[str, str | list[str]]:
    """Parse an FTB Quests v21+ `lang/<locale>/**/*.snbt` key-value file into {key: str | list[str]}."""
    result: dict[str, str | list[str]] = {}
    i = 0
    n = len(text)
    # Find opening '{'
    brace = text.find("{")
    if brace == -1:
        return result
    i = brace + 1

    while i < n:
        i = _skip_ws(text, i)
        if i >= n or text[i] == "}":
            break
        if text[i] == ",":
            i += 1
            continue
        # Skip // comments
        if text[i : i + 2] == "//":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue

        # Read key (quoted or unquoted up to ':')
        if text[i] == '"':
            key, i = _read_quoted(text, i)
        else:
            colon = text.find(":", i)
            if colon == -1:
                break
            key = text[i:colon].strip()
            i = colon

        i = _skip_ws(text, i)
        if i < n and text[i] == ":":
            i += 1
        i = _skip_ws(text, i)
        if i >= n:
            break

        if text[i] == '"':
            val, i = _read_quoted(text, i)
            result[key] = val
        elif text[i] == "[":
            i += 1
            arr: list[str] = []
            while i < n:
                i = _skip_ws(text, i)
                if i >= n or text[i] == "]":
                    i += 1
                    break
                if text[i] == ",":
                    i += 1
                    continue
                if text[i] == '"':
                    s, i = _read_quoted(text, i)
                    arr.append(s)
                else:
                    # Skip unexpected token safely
                    break
            result[key] = arr
        else:
            # Skip non-string value to end of line
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1

    return result


def serialize_ftb_lang_snbt(entries: dict[str, str | list[str]]) -> str:
    """Serialize {key: str | list[str]} cleanly back into valid FTB Quests v21+ SNBT format."""
    lines = ["{"]
    for k in sorted(entries.keys()):
        v = entries[k]
        if isinstance(v, list):
            if len(v) == 1:
                enc = '"' + _escape_snbt_string(v[0]) + '"'
                lines.append(f"\t{k}: [{enc}]")
            else:
                lines.append(f"\t{k}: [")
                for item in v:
                    enc = '"' + _escape_snbt_string(item) + '"'
                    lines.append(f"\t\t{enc}")
                lines.append("\t]")
        else:
            enc = '"' + _escape_snbt_string(str(v)) + '"'
            lines.append(f"\t{k}: {enc}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _is_translatable_ftb_text(s: str) -> bool:
    st = s.strip()
    if not st:
        return False
    if st.startswith("{") and st.endswith("}") and (st.startswith(("{image:", "{@")) or " " not in st):
        return False
    cleaned = COLOR_CODE_RE.sub("", st)
    return bool(re.search(r"[A-Za-z]", cleaned))


def validate_ftb_translation(src: str, dst: str, *, target_locale: str = "zh_cn") -> list[str]:
    """Strict FTB Quests format guard (locale-aware for zh_cn & zh_tw)."""
    loc = normalize_locale(target_locale)
    errs: list[str] = []
    if not isinstance(dst, str) or not dst.strip():
        return ["EMPTY_TRANSLATION"]
    if loc == "zh_tw":
        if has_simplified_chinese(dst):
            errs.append("SIMPLIFIED_CHINESE_DETECTED")
    else:
        if has_traditional_chinese(dst):
            errs.append("TRADITIONAL_CHINESE_DETECTED")
    src_imgs = IMAGE_TAG_RE.findall(src)
    dst_imgs = IMAGE_TAG_RE.findall(dst)
    if src_imgs != dst_imgs:
        errs.append(f"IMAGE_OR_DIRECTIVE_TAG_MISMATCH: src={src_imgs} vs dst={dst_imgs}")
    return errs


class FtbTranslationMemory:
    """Cross-modpack persistent FTB Quests sentence translation memory stored in external mc-l10n-library/ftb_tm/."""

    def __init__(
        self,
        library_dir: str,
        *,
        target_locale: str = "zh_cn",
        tw_converter: TaiwanTraditionalConverter | None = None,
    ):
        self.loc = normalize_locale(target_locale)
        self.tw_converter = tw_converter
        self.tm_dir = os.path.join(library_dir, "ftb_tm")
        self.tm_path = os.path.join(self.tm_dir, f"tm_{self.loc}.json")
        self.entries: dict[str, dict[str, str]] = {}
        self.cn_fallback: dict[str, dict[str, str]] = {}
        if os.path.isfile(self.tm_path):
            try:
                with open(self.tm_path, "r", encoding="utf-8") as f:
                    self.entries = json.load(f)
            except Exception:
                self.entries = {}
        if self.loc == "zh_tw":
            cn_path = os.path.join(self.tm_dir, "tm_zh_cn.json")
            if os.path.isfile(cn_path):
                try:
                    with open(cn_path, "r", encoding="utf-8") as f:
                        self.cn_fallback = json.load(f)
                except Exception:
                    self.cn_fallback = {}

    def lookup(self, en_text: str) -> str | None:
        h = tm_hash(en_text)
        norm = normalize_for_tm(en_text)
        rec = self.entries.get(h)
        if rec and rec.get("en") == norm:
            return rec.get(self.loc) or rec.get("zh_cn")
        if self.loc == "zh_tw" and self.tw_converter is not None:
            cn_rec = self.cn_fallback.get(h)
            if cn_rec and cn_rec.get("en") == norm and cn_rec.get("zh_cn"):
                return self.tw_converter.convert(cn_rec["zh_cn"])
        return None

    def add(self, en_text: str, zh_text: str, *, source: str = "") -> None:
        if not en_text.strip() or not zh_text.strip():
            return
        if validate_ftb_translation(en_text, zh_text, target_locale=self.loc):
            return
        self.entries[tm_hash(en_text)] = {
            "en": normalize_for_tm(en_text),
            self.loc: zh_text,
            "source": source,
        }

    def save(self) -> None:
        os.makedirs(self.tm_dir, exist_ok=True)
        with open(self.tm_path, "w", encoding="utf-8") as f:
            json.dump(self.entries, f, ensure_ascii=False, indent=2, sort_keys=True)


def build_mod_item_grounding_table(
    instance_dir: str,
    registry: VerifiedModRegistry,
    *,
    mode: str = "all_verified",
    target_locale: str = "zh_cn",
) -> dict[str, str]:
    """Build an English -> exact in-game Chinese name map from the instance's installed mods + external library.

    Covers items, blocks, entities, biomes, enchantments, and effects so FTB Quests descriptions
    reference the EXACT Chinese names players see in JEI and their inventory!
    """
    loc = normalize_locale(target_locale)
    tw_conv = registry.get_tw_converter() if loc == "zh_tw" else None
    grounding: dict[str, str] = {}
    if not os.path.isdir(os.path.join(instance_dir, "mods")):
        return grounding

    scan = scan_instance(instance_dir, include_rp_overrides=False)
    allowed = registry.get_allowed_namespaces(mode=mode, target_locale=loc)
    VALID_PREFIXES = ("item.", "block.", "entity.", "biome.", "enchantment.", "effect.", "fluid.")

    for ns, en_dict in scan.mod_en.items():
        if loc == "zh_tw":
            zh_dict = dict(scan.mod_zh_tw.get(ns, {}))
            if ns in allowed:
                lib_tw = registry.load_namespace_translations(ns, mode=mode, target_locale="zh_tw")
                for k, v in lib_tw.items():
                    zh_dict.setdefault(k, v)
            if tw_conv is not None:
                for k, v in scan.mod_zh.get(ns, {}).items():
                    if k not in zh_dict:
                        zh_dict[k] = tw_conv.convert(v)
        else:
            zh_dict = dict(scan.mod_zh.get(ns, {}))
            if ns in allowed:
                lib_zh = registry.load_namespace_translations(ns, mode=mode, target_locale="zh_cn")
                for k, v in lib_zh.items():
                    zh_dict.setdefault(k, v)
        for k, en_name in en_dict.items():
            if not k.startswith(VALID_PREFIXES):
                continue
            if k.endswith((".desc", ".description", ".tooltip", ".info")):
                continue
            zh_name = zh_dict.get(k)
            if not zh_name or not isinstance(en_name, str):
                continue
            en_clean = COLOR_CODE_RE.sub("", en_name).strip()
            zh_clean = COLOR_CODE_RE.sub("", zh_name).strip()
            # Only index clean 4-40 char names (avoid single common words like "Air" or full sentences)
            if 4 <= len(en_clean) <= 40 and "\n" not in en_clean and "%" not in en_clean and zh_clean:
                grounding.setdefault(en_clean.lower(), f"{en_clean} => {zh_clean}")

    return grounding


def match_grounding_for_texts(grounding_map: dict[str, str], texts: list[str], max_items: int = 120) -> list[str]:
    """Find exact mod item/block/entity names mentioned inside a chapter's quest texts."""
    if not grounding_map or not texts:
        return []
    # Strip formatting codes so "&7Holystone&r Weapons" matches "holystone"!
    blob = " " + COLOR_CODE_RE.sub("", "\n".join(texts)).lower() + " "
    hits: list[str] = []
    # Sort longest names first so "diamond sword" matches before "diamond"
    for en_low in sorted(grounding_map.keys(), key=len, reverse=True):
        if len(en_low) < 5:
            continue
        if en_low in blob:
            # Verify word boundary
            if re.search(r"(?<![a-z])" + re.escape(en_low) + r"(?![a-z])", blob):
                hits.append(grounding_map[en_low])
                if len(hits) >= max_items:
                    break
    return hits


def scan_ftb_quests(
    instance_dir: str,
    registry: VerifiedModRegistry | None = None,
    *,
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Universal FTB Quests scanner supporting both v21+ `lang/<locale>/` and legacy inline `.snbt`."""
    loc = normalize_locale(target_locale)
    layout, quests_dir = detect_ftb_layout(instance_dir)
    if layout == "none":
        return {
            "layout": "none",
            "target_locale": loc,
            "quests_dir": "",
            "files_total": 0,
            "entries_total": 0,
            "already_zh": 0,
            "tm_reusable": 0,
            "missing_entries": 0,
            "has_zh_cn_files": 0,
            "coverage_pct": 0.0,
            "chapters": [],
            "missing_by_file": {},
            "tm_hits_by_file": {},
        }

    tw_conv = registry.get_tw_converter() if (registry and loc == "zh_tw") else None
    tm = FtbTranslationMemory(registry.registry_dir, target_locale=loc, tw_converter=tw_conv) if registry else None
    chapters_info: list[dict[str, Any]] = []
    missing_by_file: dict[str, dict[str, str]] = {}
    tm_hits_by_file: dict[str, dict[str, str]] = {}

    total_entries = 0
    already_zh = 0
    tm_reusable = 0
    missing_entries = 0
    has_zh_cn_files = 0

    if layout == "lang_v21":
        en_root = os.path.join(quests_dir, "lang", "en_us")
        zh_root = os.path.join(quests_dir, "lang", loc)
        cn_root = os.path.join(quests_dir, "lang", "zh_cn")
        for r, _, fs in os.walk(en_root):
            for fn in sorted(fs):
                if not fn.endswith(".snbt"):
                    continue
                en_fp = os.path.join(r, fn)
                rel = os.path.relpath(en_fp, en_root).replace("\\", "/")
                zh_fp = os.path.join(zh_root, rel.replace("/", os.sep))
                if os.path.isfile(os.path.join(cn_root, rel.replace("/", os.sep))):
                    has_zh_cn_files += 1

                with open(en_fp, encoding="utf-8", errors="replace") as f_en:
                    en_map = parse_ftb_lang_snbt(f_en.read())
                if os.path.isfile(zh_fp):
                    with open(zh_fp, encoding="utf-8", errors="replace") as f_zh:
                        zh_map = parse_ftb_lang_snbt(f_zh.read())
                else:
                    zh_map = {}

                f_tot = f_zh = f_tm = f_miss = 0
                for k, v in en_map.items():
                    if isinstance(v, list):
                        zh_list = zh_map.get(k) if isinstance(zh_map.get(k), list) else []
                        for idx, line in enumerate(v):
                            if not _is_translatable_ftb_text(line):
                                continue
                            f_tot += 1
                            total_entries += 1
                            flat_key = f"{k}[{idx}]"
                            if idx < len(zh_list) and isinstance(zh_list[idx], str) and re.search(r"[\u4e00-\u9fff]", zh_list[idx]):
                                f_zh += 1
                                already_zh += 1
                            elif tm and tm.lookup(line):
                                f_tm += 1
                                tm_reusable += 1
                                tm_hits_by_file.setdefault(rel, {})[flat_key] = tm.lookup(line) or ""
                            else:
                                f_miss += 1
                                missing_entries += 1
                                missing_by_file.setdefault(rel, {})[flat_key] = line
                    elif isinstance(v, str):
                        if not _is_translatable_ftb_text(v):
                            continue
                        f_tot += 1
                        total_entries += 1
                        zv = zh_map.get(k)
                        if isinstance(zv, str) and re.search(r"[\u4e00-\u9fff]", zv):
                            f_zh += 1
                            already_zh += 1
                        elif tm and tm.lookup(v):
                            f_tm += 1
                            tm_reusable += 1
                            tm_hits_by_file.setdefault(rel, {})[k] = tm.lookup(v) or ""
                        else:
                            f_miss += 1
                            missing_entries += 1
                            missing_by_file.setdefault(rel, {})[k] = v

                chapters_info.append({
                    "file": rel,
                    "total": f_tot,
                    "already_zh": f_zh,
                    "tm_reusable": f_tm,
                    "missing": f_miss,
                })
    else:
        # inline_legacy (MC 1.16-1.20.1)
        for r, _, fs in os.walk(quests_dir):
            for fn in sorted(fs):
                if not fn.endswith(".snbt"):
                    continue
                fp = os.path.join(r, fn)
                rel = os.path.relpath(fp, quests_dir).replace("\\", "/")
                with open(fp, encoding="utf-8", errors="replace") as f_src:
                    txt = f_src.read()
                spans = extract_snbt_spans(txt, rel)
                f_tot = f_zh = f_tm = f_miss = 0
                for sp in spans:
                    f_tot += 1
                    total_entries += 1
                    if re.search(r"[\u4e00-\u9fff]", sp.raw_value):
                        f_zh += 1
                        already_zh += 1
                    elif tm and tm.lookup(sp.raw_value):
                        f_tm += 1
                        tm_reusable += 1
                        tm_hits_by_file.setdefault(rel, {})[sp.span_id] = tm.lookup(sp.raw_value) or ""
                    else:
                        f_miss += 1
                        missing_entries += 1
                        missing_by_file.setdefault(rel, {})[sp.span_id] = sp.raw_value
                if f_tot > 0:
                    chapters_info.append({
                        "file": rel,
                        "total": f_tot,
                        "already_zh": f_zh,
                        "tm_reusable": f_tm,
                        "missing": f_miss,
                    })

    return {
        "layout": layout,
        "target_locale": loc,
        "quests_dir": quests_dir,
        "files_total": len(chapters_info),
        "entries_total": total_entries,
        "already_zh": already_zh,
        "tm_reusable": tm_reusable,
        "missing_entries": missing_entries,
        "has_zh_cn_files": has_zh_cn_files,
        "coverage_pct": round((already_zh + tm_reusable) / total_entries * 100.0, 2) if total_entries else 100.0,
        "chapters": sorted(chapters_info, key=lambda x: (-x["missing"], x["file"])),
        "missing_by_file": missing_by_file,
        "tm_hits_by_file": tm_hits_by_file,
    }


def convert_ftb_cn_to_tw(
    instance_dir: str,
    registry: VerifiedModRegistry,
    *,
    overwrite_existing_tw: bool = False,
) -> dict[str, Any]:
    """One-click adapt existing FTB Quests v21+ `lang/zh_cn/` into authentic Taiwan Traditional `lang/zh_tw/`."""
    layout, quests_dir = detect_ftb_layout(instance_dir)
    if layout != "lang_v21":
        raise ValueError("一键简中转台湾正体仅适用于 1.21+ 原生多语言 (lang/) 架构的 FTB Quests")
    cn_root = os.path.join(quests_dir, "lang", "zh_cn")
    if not os.path.isdir(cn_root):
        raise ValueError(f"未在 {quests_dir} 中找到 lang/zh_cn/ 源目录")

    tw_root = os.path.join(quests_dir, "lang", "zh_tw")
    tw_conv = registry.get_tw_converter()
    converted_files = 0
    converted_entries = 0
    syntax_errors: list[dict[str, Any]] = []

    for r, _, fs in os.walk(cn_root):
        for fn in sorted(fs):
            if not fn.endswith(".snbt"):
                continue
            cn_fp = os.path.join(r, fn)
            rel = os.path.relpath(cn_fp, cn_root).replace("\\", "/")
            tw_fp = os.path.join(tw_root, rel.replace("/", os.sep))

            with open(cn_fp, encoding="utf-8", errors="replace") as f_cn:
                cn_map = parse_ftb_lang_snbt(f_cn.read())
            if os.path.isfile(tw_fp):
                with open(tw_fp, encoding="utf-8", errors="replace") as f_tw:
                    tw_map = parse_ftb_lang_snbt(f_tw.read())
            else:
                tw_map = {}

            changed = False
            for k, v in cn_map.items():
                if not overwrite_existing_tw and k in tw_map:
                    continue
                if isinstance(v, list):
                    tw_map[k] = [tw_conv.convert(item) for item in v]
                    converted_entries += len(v)
                    changed = True
                elif isinstance(v, str):
                    tw_map[k] = tw_conv.convert(v)
                    converted_entries += 1
                    changed = True

            if changed:
                out_text = serialize_ftb_lang_snbt(tw_map)
                syn = validate_snbt_syntax(out_text)
                if syn:
                    syntax_errors.append({"file": rel, "errors": syn})
                    continue
                if os.path.isfile(tw_fp):
                    backup_file_if_needed(instance_dir, tw_fp)
                os.makedirs(os.path.dirname(tw_fp), exist_ok=True)
                with open(tw_fp, "w", encoding="utf-8") as f:
                    f.write(out_text)
                converted_files += 1

    return {
        "layout": layout,
        "target_locale": "zh_tw",
        "tw_engine": tw_conv.engine_name,
        "converted_files": converted_files,
        "converted_entries": converted_entries,
        "syntax_errors": syntax_errors,
        "tw_dir": tw_root,
    }


def export_ftb_ai_task_bundle(
    instance_dir: str,
    out_dir: str,
    registry: VerifiedModRegistry,
    *,
    chapter_filter: str = "",
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Export an AI-ready FTB Quests translation task bundle enriched with Mod Item Grounding + Glossaries."""
    loc = normalize_locale(target_locale)
    scan_res = scan_ftb_quests(instance_dir, registry, target_locale=loc)
    if scan_res["layout"] == "none":
        raise ValueError(f"未在 {instance_dir} 中找到 FTB Quests 目录")

    os.makedirs(out_dir, exist_ok=True)
    pending_dir = os.path.join(out_dir, "pending_ftb")
    os.makedirs(pending_dir, exist_ok=True)

    grounding_map = build_mod_item_grounding_table(instance_dir, registry, target_locale=loc)
    glossary = registry.load_glossaries()

    exported_files: list[dict[str, Any]] = []
    all_texts: list[str] = []

    for rel, kv in sorted(scan_res["missing_by_file"].items()):
        if chapter_filter and chapter_filter.lower() not in rel.lower():
            continue
        safe_fn = rel.replace("/", "__").replace("\\", "__") + ".json"
        with open(os.path.join(pending_dir, safe_fn), "w", encoding="utf-8") as f:
            json.dump({"file": rel, "entries": kv}, f, ensure_ascii=False, indent=2)
        exported_files.append({"file": rel, "json": safe_fn, "keys": len(kv)})
        all_texts.extend(kv.values())

    grounding_hits = match_grounding_for_texts(grounding_map, all_texts, max_items=150)
    glossary_block = glossary.format_prompt_block(all_texts, max_terms=120)
    if loc == "zh_tw" and glossary_block:
        glossary_block = registry.get_tw_converter().convert(glossary_block)

    meta = {
        "instance_dir": os.path.abspath(instance_dir),
        "layout": scan_res["layout"],
        "target_locale": loc,
        "quests_dir": scan_res["quests_dir"],
        "files_exported": len(exported_files),
        "keys_exported": len(all_texts),
        "tm_reusable_keys": scan_res["tm_reusable"],
        "grounding_items_matched": len(grounding_hits),
        "files": exported_files,
    }
    with open(os.path.join(out_dir, "ftb_task_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    if loc == "zh_tw":
        grounding_section = (
            "## 【遊戲內真實物品/方塊/生物台灣正體中文名對照表（必須嚴格一致，確保玩家在 JEI 搜得到）】\n"
            + "\n".join(f"- {x}" for x in grounding_hits)
            if grounding_hits
            else ""
        )
        prompt_md = f"""# 給你的 AI 的通用 FTB Quests 任務書繁體中文（台灣正體 zh_tw）漢化任務包

- 目標整合包：`{os.path.abspath(instance_dir)}`
- 目標語言：**繁體中文（台灣正體 `zh_tw`）**
- 偵測到的 FTB Quests 格式：**`{scan_res['layout']}`**（`lang_v21` = 1.21+ 原生無損多語言；`inline_legacy` = 1.16–1.20 內聯 SNBT）
- 待翻譯章節/檔案數：**{len(exported_files)}** 個（位於 `pending_ftb/*.json`）
- 待翻譯詞條總數：**{len(all_texts)}** 條（已自動跳過已有繁中及跨包句庫記憶命中詞條）

## 輸出要求
1. 逐個翻譯 `pending_ftb/*.json` 中 `entries` 裡的所有值，保持原 JSON 結構 `{{"file": "...", "entries": {{key: "台灣正體繁體中文譯文"}}}}`。
2. 將翻譯好的檔案儲存到同級目錄 `translated_ftb/`（檔名保持不變）。
3. **格式絕對紅線**：
   - 純台灣正體繁體中文（如：獄髓、終界龍、界伏盒、生態域、地獄、設定），自然流暢 RPG/指南敘事口吻，嚴禁簡體字殘留。
   - **100% 保留所有 `&a`/`&6`/`&l`/`&r`/`§x` 顏色與樣式碼、`\\n` 換行符、`{{image:...}}` 與 `{{@pagebreak}}` 標籤**！
   - 譯完後執行：`python -m mcl10n ftb-apply "{os.path.abspath(instance_dir)}" "{os.path.join(os.path.abspath(out_dir), 'translated_ftb')}" --locale zh_tw` 即可自動校驗、寫入 `lang/zh_tw/` 並沉澱進跨包翻譯記憶庫！

{grounding_section}

{glossary_block}
"""
    else:
        grounding_section = (
            "## 【游戏内真实物品/方块/生物中文名对照表（必须严格一致，确保玩家在 JEI 搜得到）】\n"
            + "\n".join(f"- {x}" for x in grounding_hits)
            if grounding_hits
            else ""
        )
        prompt_md = f"""# 给你的 AI 的通用 FTB Quests 任务书汉化任务包

- 目标整合包：`{os.path.abspath(instance_dir)}`
- 目标语言：**简体中文 (`zh_cn`)**
- 检测到的 FTB Quests 格式：**`{scan_res['layout']}`**（`lang_v21` = 1.21+ 原生无损多语言；`inline_legacy` = 1.16–1.20 内联 SNBT）
- 待翻译章节/文件数：**{len(exported_files)}** 个（位于 `pending_ftb/*.json`）
- 待翻译词条总数：**{len(all_texts)}** 条（已自动跳过自带中文及翻译记忆库命中词条）

## 输出要求
1. 逐个翻译 `pending_ftb/*.json` 中 `entries` 里的所有值，保持原 JSON 结构 `{{"file": "...", "entries": {{key: "简体中文译文"}}}}`。
2. 将翻译好的文件保存到同级目录 `translated_ftb/`（文件名保持不变）。
3. **格式绝对红线**：
   - 纯简体中文，自然流畅 RPG/指南叙事口吻，严禁机翻腔与繁体字。
   - **100% 保留所有 `&a`/`&6`/`&l`/`&r`/`§x` 颜色与样式码、`\\n` 换行符、`{{image:...}}` 与 `{{@pagebreak}}` 标签**！
   - 译完后运行：`python -m mcl10n ftb-apply "{os.path.abspath(instance_dir)}" "{os.path.join(os.path.abspath(out_dir), 'translated_ftb')}"` 即可自动校验、写入并沉淀进跨包翻译记忆库！

{grounding_section}

{glossary_block}
"""
    prompt_path = os.path.join(out_dir, "PROMPT_FOR_YOUR_AI_FTB.md")
    with open(prompt_path, "w", encoding="utf-8") as f:
        f.write(prompt_md)

    return {
        "out_dir": os.path.abspath(out_dir),
        "prompt_file": prompt_path,
        "layout": scan_res["layout"],
        "target_locale": loc,
        "files_exported": len(exported_files),
        "keys_exported": len(all_texts),
        "tm_reusable": scan_res["tm_reusable"],
        "grounding_items_matched": len(grounding_hits),
    }


def apply_ftb_translations(
    instance_dir: str,
    translated_dir: str,
    registry: VerifiedModRegistry,
    *,
    save_to_tm: bool = True,
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Validate and safely apply translated FTB Quests JSONs to either v21+ `lang/<locale>/` or legacy inline SNBT."""
    loc = normalize_locale(target_locale)
    scan_res = scan_ftb_quests(instance_dir, registry, target_locale=loc)
    layout = scan_res["layout"]
    quests_dir = scan_res["quests_dir"]
    if layout == "none":
        raise ValueError(f"未找到 FTB Quests 目录: {instance_dir}")

    # Load user/AI translated files + TM hits
    tr_by_file: dict[str, dict[str, str]] = {rel: dict(kv) for rel, kv in scan_res["tm_hits_by_file"].items()}
    if translated_dir and os.path.isdir(translated_dir):
        for fn in sorted(os.listdir(translated_dir)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(translated_dir, fn), encoding="utf-8-sig") as f:
                obj = json.load(f)
            if isinstance(obj, dict) and "file" in obj and isinstance(obj.get("entries"), dict):
                tr_by_file.setdefault(obj["file"].replace("\\", "/"), {}).update(obj["entries"])

    tw_conv = registry.get_tw_converter() if loc == "zh_tw" else None
    tm = FtbTranslationMemory(registry.registry_dir, target_locale=loc, tw_converter=tw_conv)
    patched_files = 0
    applied_entries = 0
    rejected_entries: list[dict[str, Any]] = []
    syntax_errors: list[dict[str, Any]] = []

    if layout == "lang_v21":
        en_root = os.path.join(quests_dir, "lang", "en_us")
        zh_root = os.path.join(quests_dir, "lang", loc)
        for rel, tr_map in sorted(tr_by_file.items()):
            en_fp = os.path.join(en_root, rel.replace("/", os.sep))
            if not os.path.isfile(en_fp):
                continue
            zh_fp = os.path.join(zh_root, rel.replace("/", os.sep))
            with open(en_fp, encoding="utf-8", errors="replace") as f_en:
                en_map = parse_ftb_lang_snbt(f_en.read())
            if os.path.isfile(zh_fp):
                with open(zh_fp, encoding="utf-8", errors="replace") as f_zh:
                    zh_map = parse_ftb_lang_snbt(f_zh.read())
            else:
                zh_map = {}

            changed = False
            for k, en_v in en_map.items():
                if isinstance(en_v, list):
                    existing = list(zh_map.get(k)) if isinstance(zh_map.get(k), list) else list(en_v)
                    while len(existing) < len(en_v):
                        existing.append(en_v[len(existing)])
                    for idx, src_line in enumerate(en_v):
                        fk = f"{k}[{idx}]"
                        cand = tr_map.get(fk)
                        if not cand:
                            continue
                        errs = validate_ftb_translation(src_line, cand, target_locale=loc)
                        if errs:
                            rejected_entries.append({"file": rel, "key": fk, "errors": errs})
                            continue
                        existing[idx] = cand
                        changed = True
                        applied_entries += 1
                        if save_to_tm:
                            tm.add(src_line, cand, source=os.path.basename(instance_dir))
                    if changed:
                        zh_map[k] = existing
                elif isinstance(en_v, str):
                    cand = tr_map.get(k)
                    if not cand:
                        continue
                    errs = validate_ftb_translation(en_v, cand, target_locale=loc)
                    if errs:
                        rejected_entries.append({"file": rel, "key": k, "errors": errs})
                        continue
                    zh_map[k] = cand
                    changed = True
                    applied_entries += 1
                    if save_to_tm:
                        tm.add(en_v, cand, source=os.path.basename(instance_dir))

            if changed:
                out_text = serialize_ftb_lang_snbt(zh_map)
                syn = validate_snbt_syntax(out_text)
                if syn:
                    syntax_errors.append({"file": rel, "errors": syn})
                    continue
                if os.path.isfile(zh_fp):
                    backup_file_if_needed(instance_dir, zh_fp)
                os.makedirs(os.path.dirname(zh_fp), exist_ok=True)
                with open(zh_fp, "w", encoding="utf-8") as f:
                    f.write(out_text)
                patched_files += 1
    else:
        # inline_legacy
        for rel, tr_map in sorted(tr_by_file.items()):
            fp = os.path.join(quests_dir, rel.replace("/", os.sep))
            if not os.path.isfile(fp):
                continue
            orig_backup = backup_file_if_needed(instance_dir, fp)
            with open(orig_backup, encoding="utf-8", errors="replace") as f_bk:
                src_text = f_bk.read()
            spans = extract_snbt_spans(src_text, rel)
            valid_map: dict[str, str] = {}
            for sp in spans:
                cand = tr_map.get(sp.span_id)
                if not cand:
                    continue
                errs = validate_ftb_translation(sp.raw_value, cand, target_locale=loc)
                if errs:
                    rejected_entries.append({"file": rel, "key": sp.span_id, "errors": errs})
                    continue
                valid_map[sp.span_id] = cand
                if save_to_tm:
                    tm.add(sp.raw_value, cand, source=os.path.basename(instance_dir))
            if not valid_map:
                continue
            patched = apply_snbt_translations(src_text, spans, valid_map)
            syn = validate_snbt_syntax(patched)
            if syn:
                syntax_errors.append({"file": rel, "errors": syn})
                continue
            with open(fp, "w", encoding="utf-8") as f:
                f.write(patched)
            patched_files += 1
            applied_entries += len(valid_map)

    if save_to_tm and applied_entries > 0:
        tm.save()
    rollback = write_rollback_script(instance_dir) if patched_files > 0 else ""

    return {
        "layout": layout,
        "target_locale": loc,
        "patched_files": patched_files,
        "applied_entries": applied_entries,
        "rejected_count": len(rejected_entries),
        "rejected_samples": rejected_entries[:15],
        "syntax_errors": syntax_errors,
        "tm_total_entries": len(tm.entries),
        "rollback_script": rollback,
    }
