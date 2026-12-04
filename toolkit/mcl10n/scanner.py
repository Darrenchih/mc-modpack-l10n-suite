"""Comprehensive scanner for Minecraft modpack localization assets."""

from __future__ import annotations

import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any


def safe_load_json_bytes(raw: bytes) -> Any:
    """Decode UTF-8 (with optional BOM) JSON bytes, tolerating trailing commas if simple."""
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Remove single-line // comments and trailing commas as a fallback for loose mod JSON
        cleaned = re.sub(r"//[^\n]*", "", text)
        cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
        try:
            return json.loads(cleaned)
        except Exception:
            return None


def safe_load_lang_bytes(raw: bytes) -> dict[str, str]:
    """Parse legacy MC 1.7–1.12.2 `.lang` (`key=value`) files into a clean dict."""
    out: dict[str, str] = {}
    for line in raw.decode("utf-8-sig", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            out[k] = v
    return out


@dataclass
class ModpackScanResult:
    instance_dir: str
    mc_version: str = ""
    mod_loader: str = ""
    modpack_name: str = ""
    modpack_version: str = ""
    jar_count: int = 0
    # namespace -> {key: en_us_str}
    mod_en: dict[str, dict[str, str]] = field(default_factory=dict)
    # namespace -> {key: zh_cn_str} (from mod jars)
    mod_zh: dict[str, dict[str, str]] = field(default_factory=dict)
    # namespace -> {key: zh_tw_str} (from mod jars, scanned independently from zh_cn!)
    mod_zh_tw: dict[str, dict[str, str]] = field(default_factory=dict)
    # namespace -> list of jar filenames
    ns_jars: dict[str, list[str]] = field(default_factory=dict)
    # enabled/local resourcepack overrides: namespace -> {key: en_us_str}
    rp_en: dict[str, dict[str, str]] = field(default_factory=dict)
    rp_zh: dict[str, dict[str, str]] = field(default_factory=dict)
    rp_zh_tw: dict[str, dict[str, str]] = field(default_factory=dict)
    rp_sources: dict[str, list[str]] = field(default_factory=dict)
    # patchouli_books missing zh_cn: list of {jar, en_path, zh_path}
    patchouli_books: list[dict[str, Any]] = field(default_factory=list)
    # other en_us book/guide files in mods: list of {jar, en_path, zh_path, has_zh}
    other_books: list[dict[str, Any]] = field(default_factory=list)
    # FTB Quests snbt files
    ftbquests_files: list[str] = field(default_factory=list)
    # RealmRPG quest JSON files
    realmrpg_files: list[str] = field(default_factory=list)
    # FancyMenu customization files
    fancymenu_files: list[str] = field(default_factory=list)


def scan_instance(instance_dir: str, *, include_rp_overrides: bool = True) -> ModpackScanResult:
    """Scan an entire Minecraft instance directory for all translatable content."""
    res = ModpackScanResult(instance_dir=os.path.abspath(instance_dir))

    # 1. Manifest metadata (CurseForge)
    manifest_path = os.path.join(instance_dir, "manifest.json")
    if os.path.isfile(manifest_path):
        with open(manifest_path, "rb") as f:
            mf = safe_load_json_bytes(f.read())
        if isinstance(mf, dict):
            res.modpack_name = str(mf.get("name", ""))
            res.modpack_version = str(mf.get("version", ""))
            mc = mf.get("minecraft", {})
            if isinstance(mc, dict):
                res.mc_version = str(mc.get("version", ""))
                loaders = mc.get("modLoaders", [])
                if loaders and isinstance(loaders[0], dict):
                    res.mod_loader = str(loaders[0].get("id", ""))

    # 2. Scan mods/*.jar
    mods_dir = os.path.join(instance_dir, "mods")
    if os.path.isdir(mods_dir):
        jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith(".jar"))
        res.jar_count = len(jars)
        for jar_name in jars:
            jar_path = os.path.join(mods_dir, jar_name)
            try:
                with zipfile.ZipFile(jar_path, "r") as z:
                    names = z.namelist()
                    lower_set = {n.lower() for n in names}
                    for n in names:
                        nl = n.lower()
                        if not nl.startswith("assets/"):
                            continue
                        parts = n.split("/")
                        if len(parts) < 3:
                            continue
                        ns = parts[1]

                        if nl.endswith(("/lang/en_us.json", "/lang/en_us.lang")) and len(parts) == 4:
                            data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                            if isinstance(data, dict):
                                clean = {
                                    str(k): v
                                    for k, v in data.items()
                                    if isinstance(v, str) and v.strip()
                                }
                                if clean:
                                    res.mod_en.setdefault(ns, {}).update(clean)
                                    res.ns_jars.setdefault(ns, [])
                                    if jar_name not in res.ns_jars[ns]:
                                        res.ns_jars[ns].append(jar_name)
                        elif nl.endswith(("/lang/zh_cn.json", "/lang/zh_cn.lang")) and len(parts) == 4:
                            data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                            if isinstance(data, dict):
                                clean = {
                                    str(k): v
                                    for k, v in data.items()
                                    if isinstance(v, str) and v.strip()
                                }
                                if clean:
                                    res.mod_zh.setdefault(ns, {}).update(clean)
                        elif nl.endswith(("/lang/zh_tw.json", "/lang/zh_tw.lang")) and len(parts) == 4:
                            data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                            if isinstance(data, dict):
                                clean = {
                                    str(k): v
                                    for k, v in data.items()
                                    if isinstance(v, str) and v.strip()
                                }
                                if clean:
                                    res.mod_zh_tw.setdefault(ns, {}).update(clean)
                        elif "patchouli_books/" in nl and "/en_us/" in nl and nl.endswith(".json"):
                            zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
                            zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
                            res.patchouli_books.append({
                                "jar": jar_name,
                                "namespace": ns,
                                "en_path": n,
                                "zh_path": zh_path,
                                "zh_tw_path": zh_tw_path,
                                "has_builtin_zh": zh_path.lower() in lower_set,
                                "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                            })
                        elif (
                            "/lang/" not in nl
                            and "patchouli_books/" not in nl
                            and "en_us" in nl
                            and nl.endswith((".json", ".txt", ".md"))
                        ):
                            zh_path = re.sub(r"en_us", "zh_cn", n, flags=re.IGNORECASE)
                            zh_tw_path = re.sub(r"en_us", "zh_tw", n, flags=re.IGNORECASE)
                            res.other_books.append({
                                "jar": jar_name,
                                "namespace": ns,
                                "en_path": n,
                                "zh_path": zh_path,
                                "zh_tw_path": zh_tw_path,
                                "has_builtin_zh": zh_path.lower() in lower_set,
                                "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                            })
            except Exception:
                continue

    # 3. Scan enabled resourcepacks for en_us.json overrides (excluding our own output packs)
    if include_rp_overrides:
        rp_dir = os.path.join(instance_dir, "resourcepacks")
        enabled_rps = _read_enabled_resourcepacks(instance_dir)
        if os.path.isdir(rp_dir):
            for item in sorted(os.listdir(rp_dir)):
                low_item = item.lower()
                if low_item.startswith(("otherworld-dnd-zh", "zh_cn_", "zh_tw_", "minecraft-mod-language")) or "-verified-zh_" in low_item:
                    continue
                if enabled_rps and f"file/{item}" not in enabled_rps:
                    continue
                fp = os.path.join(rp_dir, item)
                if item.lower().endswith(".zip") and os.path.isfile(fp):
                    _scan_rp_zip(fp, item, res)
                elif os.path.isdir(fp):
                    _scan_rp_dir(fp, item, res)

    # 4. FTB Quests
    ftb_dir = os.path.join(instance_dir, "config", "ftbquests", "quests")
    if os.path.isdir(ftb_dir):
        for root, _, files in os.walk(ftb_dir):
            for f in sorted(files):
                if f.lower().endswith(".snbt"):
                    res.ftbquests_files.append(os.path.join(root, f))

    # 5. RealmRPG quests
    rr_dir = os.path.join(instance_dir, "config", "realmrpg", "quests")
    if os.path.isdir(rr_dir):
        for f in sorted(os.listdir(rr_dir)):
            if f.lower().endswith(".json"):
                res.realmrpg_files.append(os.path.join(rr_dir, f))

    # 6. FancyMenu customization
    fm_dir = os.path.join(instance_dir, "config", "fancymenu", "customization")
    if os.path.isdir(fm_dir):
        for f in sorted(os.listdir(fm_dir)):
            if f.lower().endswith(".txt"):
                res.fancymenu_files.append(os.path.join(fm_dir, f))

    return res


def scan_target_folder(folder_dir: str, *, recursive: bool = True) -> ModpackScanResult:
    """Strictly scan ONLY the files inside a user-selected target folder.

    Works seamlessly whether the user picks:
      - a standalone folder of `.jar` mod files (e.g. `mods/` or `D:/MySelectedMods/`),
      - a full Minecraft instance directory (detects `mods/` inside),
      - or a loose folder containing `.json` lang files / `.snbt` quest files.
    Never reads or modifies anything outside `folder_dir`.
    """
    folder_abs = os.path.abspath(folder_dir)
    # If the user selected a full MC instance root, delegate to scan_instance
    if os.path.isdir(os.path.join(folder_abs, "mods")) and (
        os.path.isfile(os.path.join(folder_abs, "options.txt"))
        or os.path.isfile(os.path.join(folder_abs, "manifest.json"))
    ):
        return scan_instance(folder_abs, include_rp_overrides=True)

    res = ModpackScanResult(
        instance_dir=folder_abs,
        modpack_name=os.path.basename(folder_abs) or "SelectedFolder",
    )

    jar_paths: list[str] = []
    if recursive:
        for root, _, files in os.walk(folder_abs):
            for f in sorted(files):
                fl = f.lower()
                fp = os.path.join(root, f)
                if fl.endswith(".jar"):
                    jar_paths.append(fp)
                elif fl.endswith(".snbt"):
                    res.ftbquests_files.append(fp)
    else:
        for f in sorted(os.listdir(folder_abs)):
            fp = os.path.join(folder_abs, f)
            if not os.path.isfile(fp):
                continue
            fl = f.lower()
            if fl.endswith(".jar"):
                jar_paths.append(fp)
            elif fl.endswith(".snbt"):
                res.ftbquests_files.append(fp)

    res.jar_count = len(jar_paths)
    for jar_path in jar_paths:
        jar_name = os.path.basename(jar_path)
        try:
            with zipfile.ZipFile(jar_path, "r") as z:
                names = z.namelist()
                lower_set = {n.lower() for n in names}
                for n in names:
                    nl = n.lower()
                    if not nl.startswith("assets/"):
                        continue
                    parts = n.split("/")
                    if len(parts) < 3:
                        continue
                    ns = parts[1]
                    if nl.endswith(("/lang/en_us.json", "/lang/en_us.lang")) and len(parts) == 4:
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.mod_en.setdefault(ns, {}).update(clean)
                                res.ns_jars.setdefault(ns, [])
                                if jar_name not in res.ns_jars[ns]:
                                    res.ns_jars[ns].append(jar_name)
                    elif nl.endswith(("/lang/zh_cn.json", "/lang/zh_cn.lang")) and len(parts) == 4:
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.mod_zh.setdefault(ns, {}).update(clean)
                    elif nl.endswith(("/lang/zh_tw.json", "/lang/zh_tw.lang")) and len(parts) == 4:
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.mod_zh_tw.setdefault(ns, {}).update(clean)
                    elif "patchouli_books/" in nl and "/en_us/" in nl and nl.endswith(".json"):
                        zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
                        zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
                        res.patchouli_books.append({
                            "jar": jar_name,
                            "namespace": ns,
                            "en_path": n,
                            "zh_path": zh_path,
                            "zh_tw_path": zh_tw_path,
                            "has_builtin_zh": zh_path.lower() in lower_set,
                            "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                        })
                    elif (
                        "/lang/" not in nl
                        and "patchouli_books/" not in nl
                        and "en_us" in nl
                        and nl.endswith((".json", ".txt", ".md"))
                    ):
                        zh_path = re.sub(r"en_us", "zh_cn", n, flags=re.IGNORECASE)
                        zh_tw_path = re.sub(r"en_us", "zh_tw", n, flags=re.IGNORECASE)
                        res.other_books.append({
                            "jar": jar_name,
                            "namespace": ns,
                            "en_path": n,
                            "zh_path": zh_path,
                            "zh_tw_path": zh_tw_path,
                            "has_builtin_zh": zh_path.lower() in lower_set,
                            "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                        })
        except Exception:
            continue

    return res


def _read_enabled_resourcepacks(instance_dir: str) -> set[str]:
    opt = os.path.join(instance_dir, "options.txt")
    if not os.path.isfile(opt):
        return set()
    try:
        with open(opt, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("resourcePacks:"):
                    raw = line.split(":", 1)[1].strip()
                    arr = json.loads(raw)
                    if isinstance(arr, list):
                        return set(str(x) for x in arr)
    except Exception:
        pass
    return set()


def _scan_rp_zip(zip_path: str, pack_name: str, res: ModpackScanResult) -> None:
    try:
        with zipfile.ZipFile(zip_path, "r") as z:
            for n in z.namelist():
                nl = n.lower()
                parts = n.split("/")
                if nl.startswith("assets/") and len(parts) == 4:
                    ns = parts[1]
                    if nl.endswith("/lang/en_us.json"):
                        data = safe_load_json_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.rp_en.setdefault(ns, {}).update(clean)
                                res.rp_sources.setdefault(ns, [])
                                if pack_name not in res.rp_sources[ns]:
                                    res.rp_sources[ns].append(pack_name)
                    elif nl.endswith("/lang/zh_cn.json"):
                        data = safe_load_json_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.rp_zh.setdefault(ns, {}).update(clean)
                    elif nl.endswith("/lang/zh_tw.json"):
                        data = safe_load_json_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.rp_zh_tw.setdefault(ns, {}).update(clean)
    except Exception:
        pass


def _scan_rp_dir(dir_path: str, pack_name: str, res: ModpackScanResult) -> None:
    assets_dir = os.path.join(dir_path, "assets")
    if not os.path.isdir(assets_dir):
        return
    for ns in os.listdir(assets_dir):
        lang_dir = os.path.join(assets_dir, ns, "lang")
        if not os.path.isdir(lang_dir):
            continue
        en_f = os.path.join(lang_dir, "en_us.json")
        if os.path.isfile(en_f):
            with open(en_f, "rb") as f:
                data = safe_load_json_bytes(f.read())
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.rp_en.setdefault(ns, {}).update(clean)
                    res.rp_sources.setdefault(ns, [])
                    if pack_name not in res.rp_sources[ns]:
                        res.rp_sources[ns].append(pack_name)
        zh_f = os.path.join(lang_dir, "zh_cn.json")
        if os.path.isfile(zh_f):
            with open(zh_f, "rb") as f:
                data = safe_load_json_bytes(f.read())
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.rp_zh.setdefault(ns, {}).update(clean)
        tw_f = os.path.join(lang_dir, "zh_tw.json")
        if os.path.isfile(tw_f):
            with open(tw_f, "rb") as f:
                data = safe_load_json_bytes(f.read())
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.rp_zh_tw.setdefault(ns, {}).update(clean)


def build_summary_dict(
    scan: ModpackScanResult,
    cfpa_zh: dict[str, dict[str, str]] | None = None,
    cfpa_files: set[str] | None = None,
) -> dict[str, Any]:
    """Generate a JSON-serializable coverage report from a scan result."""
    cfpa_zh = cfpa_zh or {}
    cfpa_files = cfpa_files or set()

    total_en = 0
    builtin_zh = 0
    cfpa_covered = 0
    missing_total = 0
    ns_rows = []

    for ns in sorted(scan.mod_en.keys()):
        ed = scan.mod_en[ns]
        jz = scan.mod_zh.get(ns, {})
        cz = cfpa_zh.get(ns, {})
        b_cnt = 0
        c_cnt = 0
        m_cnt = 0
        for k in ed:
            total_en += 1
            if k in jz:
                b_cnt += 1
                builtin_zh += 1
            elif k in cz:
                c_cnt += 1
                cfpa_covered += 1
            else:
                m_cnt += 1
                missing_total += 1
        ns_rows.append({
            "namespace": ns,
            "jars": scan.ns_jars.get(ns, []),
            "en_keys": len(ed),
            "builtin_zh": b_cnt,
            "cfpa_zh": c_cnt,
            "missing": m_cnt,
        })

    rp_missing_total = 0
    rp_summary = {}
    for ns, ed in scan.rp_en.items():
        # Only count RP keys that belong to namespaces present in this pack (or minecraft/apotheosis/ftbquests)
        if ns not in scan.mod_en and ns not in ("minecraft", "ftbquests", "apotheosis"):
            continue
        jz = scan.mod_zh.get(ns, {})
        rz = scan.rp_zh.get(ns, {})
        cz = cfpa_zh.get(ns, {})
        m = [k for k in ed if k not in rz and k not in jz and k not in cz]
        if m:
            rp_missing_total += len(m)
            rp_summary[ns] = {"missing": len(m), "total": len(ed), "sources": scan.rp_sources.get(ns, [])}

    patchouli_missing = [
        b for b in scan.patchouli_books
        if not b["has_builtin_zh"] and b["zh_path"].lower() not in cfpa_files
    ]
    other_books_missing = [
        b for b in scan.other_books
        if not b["has_builtin_zh"] and b["zh_path"].lower() not in cfpa_files
    ]

    return {
        "instance_dir": scan.instance_dir,
        "modpack_name": scan.modpack_name,
        "modpack_version": scan.modpack_version,
        "mc_version": scan.mc_version,
        "mod_loader": scan.mod_loader,
        "jar_count": scan.jar_count,
        "namespaces_total": len(scan.mod_en),
        "mod_keys": {
            "total_en": total_en,
            "builtin_zh": builtin_zh,
            "cfpa_zh": cfpa_covered,
            "still_missing": missing_total,
            "pre_translation_coverage_pct": round(((builtin_zh + cfpa_covered) / total_en * 100.0) if total_en else 100.0, 2),
        },
        "rp_override_missing_keys": rp_missing_total,
        "rp_override_details": rp_summary,
        "patchouli_total": len(scan.patchouli_books),
        "patchouli_missing_zh": len(patchouli_missing),
        "other_books_total": len(scan.other_books),
        "other_books_missing_zh": len(other_books_missing),
        "ftbquests_files_count": len(scan.ftbquests_files),
        "realmrpg_files_count": len(scan.realmrpg_files),
        "fancymenu_files_count": len(scan.fancymenu_files),
        "namespaces": sorted(ns_rows, key=lambda x: (-x["missing"], x["namespace"])),
    }
