"""Full-scope localization audit across the entire translation library, modpack, quests, scripts, and server assets."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from .ftbquests import scan_ftb_quests
from .qa_linter import CONTROL_CHAR_RE, DANGLING_SECTION_RE, run_modpack_qa_lint
from .registry import VerifiedModRegistry, normalize_locale, resolve_default_library_dir
from .scanner import scan_target_folder
from .scripts_ext import scan_modpack_extras
from .validator import DOTTED_KEY_RE, extract_patchouli_tags

_PATCHOULI_UNCLOSED_SKIP = re.compile(r"\$\(\)")


def _check_json_file_bytes(fp: str) -> tuple[bool, bool, Any, str]:
    """Return (json_ok, has_bom, parsed_obj, err_msg)."""
    try:
        with open(fp, "rb") as f:
            raw = f.read()
    except OSError as e:
        return False, False, None, str(e)
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig" if has_bom else "utf-8")
    except UnicodeDecodeError as e:
        return False, has_bom, None, f"Invalid UTF-8: {e}"
    try:
        return True, has_bom, json.loads(text), ""
    except json.JSONDecodeError as e:
        return False, has_bom, None, f"Invalid JSON: {e}"


def audit_library_full(library_dir: str | None = None, *, max_samples: int = 50) -> dict[str, Any]:
    """Audit EVERY single translation file, Patchouli book, glossary, and manifest entry inside `library/`."""
    lib = resolve_default_library_dir(library_dir)

    json_errors: list[dict[str, str]] = []
    bom_files: list[str] = []
    missing_manifest_refs: list[str] = []
    dangling_section_hits: list[dict[str, str]] = []
    control_char_hits: list[dict[str, str]] = []
    key_leak_hits: list[dict[str, str]] = []
    unclosed_patchouli_hits: list[dict[str, str]] = []

    tier_stats: dict[str, dict[str, int]] = {}
    total_lang_files = 0
    total_lang_keys = 0
    total_book_files = 0
    total_glossary_files = 0

    # 1. Verify library.manifest.json integrity
    manifest_fp = os.path.join(lib, "library.manifest.json")
    manifest_ok = False
    if os.path.isfile(manifest_fp):
        ok, has_bom, mf_obj, err = _check_json_file_bytes(manifest_fp)
        manifest_ok = ok and isinstance(mf_obj, dict)
        if not ok:
            json_errors.append({"file": "library.manifest.json", "error": err})
        if has_bom:
            bom_files.append("library.manifest.json")
        if isinstance(mf_obj, dict):
            for tier_name, tier_val in (mf_obj.get("tiers") or {}).items():
                if not isinstance(tier_val, dict):
                    continue
                for ns, meta in (tier_val.get("namespaces") or {}).items():
                    rel_f = meta.get("file") if isinstance(meta, dict) else None
                    if rel_f:
                        full_f = os.path.join(lib, rel_f.replace("/", os.sep))
                        if not os.path.isfile(full_f):
                            missing_manifest_refs.append(f"{tier_name}:{ns} -> {rel_f}")

    # 2. Audit every pack tier JSON file under library/packs/
    packs_root = os.path.join(lib, "packs")
    if os.path.isdir(packs_root):
        for tier_name in sorted(os.listdir(packs_root)):
            tdir = os.path.join(packs_root, tier_name)
            if not os.path.isdir(tdir):
                continue
            t_files = 0
            t_keys = 0
            t_issues = 0
            for root, _, files in os.walk(tdir):
                for fn in sorted(files):
                    if not fn.lower().endswith(".json"):
                        continue
                    fp = os.path.join(root, fn)
                    rel = os.path.relpath(fp, lib).replace("\\", "/")
                    t_files += 1
                    total_lang_files += 1
                    ok, has_bom, obj, err = _check_json_file_bytes(fp)
                    if has_bom:
                        bom_files.append(rel)
                    if not ok or not isinstance(obj, dict):
                        t_issues += 1
                        json_errors.append({"file": rel, "error": err or "Root JSON is not an object"})
                        continue
                    for k, v in obj.items():
                        if not isinstance(v, str):
                            continue
                        t_keys += 1
                        total_lang_keys += 1
                        if DANGLING_SECTION_RE.search(v) and not (str(k).endswith(".paragraph") and v.strip() == "§"):
                            t_issues += 1
                            if len(dangling_section_hits) < max_samples:
                                dangling_section_hits.append({"file": rel, "key": str(k), "value": v[:80]})
                        if CONTROL_CHAR_RE.search(v):
                            t_issues += 1
                            if len(control_char_hits) < max_samples:
                                control_char_hits.append({"file": rel, "key": str(k), "value": repr(v[:60])})
                        if DOTTED_KEY_RE.match(str(k)) and v.strip() == str(k):
                            t_issues += 1
                            if len(key_leak_hits) < max_samples:
                                key_leak_hits.append({"file": rel, "key": str(k)})
                        if "$(" in v and v.count("$(") != len(extract_patchouli_tags(v)):
                            t_issues += 1
                            if len(unclosed_patchouli_hits) < max_samples:
                                unclosed_patchouli_hits.append({"file": rel, "key": str(k), "value": v[:80]})
            tier_stats[tier_name] = {"files": t_files, "keys": t_keys, "issues": t_issues}

    # 3. Audit every book JSON under library/books/
    books_root = os.path.join(lib, "books")
    if os.path.isdir(books_root):
        for root, _, files in os.walk(books_root):
            for fn in sorted(files):
                if not fn.lower().endswith(".json"):
                    continue
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, lib).replace("\\", "/")
                total_book_files += 1
                ok, has_bom, obj, err = _check_json_file_bytes(fp)
                if has_bom:
                    bom_files.append(rel)
                if not ok:
                    json_errors.append({"file": rel, "error": err})
                    continue

                def _walk_book_strings(node: Any, path_tag: str = "") -> None:
                    if isinstance(node, str):
                        if "$(" in node and node.count("$(") != len(extract_patchouli_tags(node)):
                            if len(unclosed_patchouli_hits) < max_samples:
                                unclosed_patchouli_hits.append({"file": rel, "key": path_tag, "value": node[:80]})
                        if CONTROL_CHAR_RE.search(node):
                            if len(control_char_hits) < max_samples:
                                control_char_hits.append({"file": rel, "key": path_tag, "value": repr(node[:60])})
                    elif isinstance(node, dict):
                        for bk, bv in node.items():
                            _walk_book_strings(bv, f"{path_tag}.{bk}" if path_tag else str(bk))
                    elif isinstance(node, list):
                        for bi, bv in enumerate(node):
                            _walk_book_strings(bv, f"{path_tag}[{bi}]")

                _walk_book_strings(obj)

    # 4. Audit glossaries under library/glossaries/
    gloss_root = os.path.join(lib, "glossaries")
    if os.path.isdir(gloss_root):
        for root, _, files in os.walk(gloss_root):
            for fn in sorted(files):
                if not fn.lower().endswith(".json"):
                    continue
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, lib).replace("\\", "/")
                total_glossary_files += 1
                ok, has_bom, _, err = _check_json_file_bytes(fp)
                if has_bom:
                    bom_files.append(rel)
                if not ok:
                    json_errors.append({"file": rel, "error": err})

    hard_errors = len(json_errors) + len(missing_manifest_refs)
    return {
        "library_dir": lib,
        "manifest_ok": manifest_ok,
        "hard_error_count": hard_errors,
        "total_lang_files": total_lang_files,
        "total_lang_keys": total_lang_keys,
        "total_book_files": total_book_files,
        "total_glossary_files": total_glossary_files,
        "tier_stats": tier_stats,
        "json_errors": json_errors[:max_samples],
        "bom_files_count": len(bom_files),
        "bom_files_sample": bom_files[:max_samples],
        "missing_manifest_refs_count": len(missing_manifest_refs),
        "missing_manifest_refs_sample": missing_manifest_refs[:max_samples],
        "dangling_section_count": len(dangling_section_hits),
        "dangling_section_sample": dangling_section_hits[:max_samples],
        "control_char_count": len(control_char_hits),
        "control_char_sample": control_char_hits[:max_samples],
        "key_leak_count": len(key_leak_hits),
        "key_leak_sample": key_leak_hits[:max_samples],
        "unclosed_patchouli_count": len(unclosed_patchouli_hits),
        "unclosed_patchouli_sample": unclosed_patchouli_hits[:max_samples],
    }


def audit_modpack_full(
    instance_dir: str,
    *,
    library_dir: str | None = None,
    mode: str = "all_verified",
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Full end-to-end audit of a modpack instance: mods (incl. Jar-in-Jar), Paxi/OpenLoader, Datapacks, FTB Quests, KubeJS/PonderJS, FancyMenu, QA lint, and server-sync checklist."""
    loc = normalize_locale(target_locale)
    reg = VerifiedModRegistry(library_dir) if library_dir else VerifiedModRegistry()
    scan = scan_target_folder(instance_dir, recursive=True)
    match = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=True)
    qa = run_modpack_qa_lint(scan, reg, mode=mode, target_locale=loc)
    ftb = scan_ftb_quests(instance_dir, reg, target_locale=loc)
    extras = scan_modpack_extras(instance_dir, target_locale=loc)

    server_sync_required: list[str] = []
    if ftb.get("entries_total", 0) > 0:
        server_sync_required.append("config/ftbquests/quests（联机服必须同步到服务端，否则进服会退回英文）")
    if extras.get("kubejs_scripts", {}).get("translatable_strings", 0) > 0:
        server_sync_required.append("kubejs/server_scripts & client_scripts（脚本硬编码文本需双端同步）")
    if scan.datapack_hardcoded:
        server_sync_required.append("datapacks / config/paxi/datapacks（数据包进度与 Heracles 任务归服务端加载）")

    return {
        "instance_dir": os.path.abspath(instance_dir),
        "target_locale": loc,
        "mods": {
            "jar_count": scan.jar_count,
            "nested_jar_count": scan.nested_jar_count,
            "supported_mods_count": match["supported_mods_count"],
            "already_localized_mods_count": match["already_localized_mods_count"],
            "unsupported_mods_count": match["unsupported_mods_count"],
            "total_applied_keys": match["total_applied_keys"],
            "total_applied_books": match["total_applied_books"],
            "rp_sources_count": sum(len(v) for v in scan.rp_sources.values()),
            "other_books_count": len(scan.other_books),
            "datapack_hardcoded_count": len(scan.datapack_hardcoded),
        },
        "qa_lint": {
            "health_score": qa["health_score"],
            "checked_keys": qa["checked_keys"],
            "overflow_count": qa["overflow_count"],
            "format_count": qa["format_count"],
            "conflict_count": qa["conflict_count"],
        },
        "ftb_quests": {
            "layout": ftb.get("layout", "none"),
            "entries_total": ftb.get("entries_total", 0),
            "already_zh": ftb.get("already_zh", 0),
            "tm_reusable": ftb.get("tm_reusable", 0),
            "missing_entries": ftb.get("missing_entries", 0),
        },
        "extras": {
            "kubejs_lang_missing": extras["kubejs_lang"]["missing_keys"],
            "kubejs_scripts_strings": extras["kubejs_scripts"]["translatable_strings"],
            "fancymenu_missing": extras["fancymenu"]["missing_entries"],
            "patchouli_missing": extras["patchouli"]["missing_pages"],
        },
        "server_sync_required": server_sync_required,
    }
