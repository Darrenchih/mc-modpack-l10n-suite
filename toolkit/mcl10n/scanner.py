"""Comprehensive scanner for Minecraft modpack localization assets.

Covers:
  - Standard mod `.jar` files (`assets/<ns>/lang/*.json|*.lang`, Patchouli, GuideME/AE2/Lavender books)
  - Nested Jar-in-Jar libraries (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`, bounded recursion)
  - External auto-loaded resource/datapack folders (`resourcepacks/`, `config/paxi/`, `config/openloader/`, `global_packs/`)
  - Datapack-side Patchouli books & raw-string Advancements / Heracles Quests (`data/<ns>/...`)
  - FTB Quests (`.snbt`), RealmRPG quests, and FancyMenu customizations
"""

from __future__ import annotations

import io
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

MAX_NESTED_JAR_DEPTH = 2
MAX_NESTED_JAR_BYTES = 64 * 1024 * 1024  # 64 MB safety guard for in-memory Jar-in-Jar reads
_EN_TEXT_RE = re.compile(r"[A-Za-z]{2,}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def safe_load_json_bytes(raw: bytes) -> Any:
    """Decode UTF-8 (with optional BOM) JSON bytes, tolerating trailing commas if simple."""
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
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


def _extract_raw_component_text(node: Any) -> str | None:
    """Return literal English text from a MC text component if NOT already using a `translate` key."""
    if isinstance(node, str):
        s = node.strip()
        return s if (_EN_TEXT_RE.search(s) and not _CJK_RE.search(s)) else None
    if isinstance(node, dict):
        if "translate" in node:
            return None
        txt = node.get("text")
        if isinstance(txt, str):
            s = txt.strip()
            if _EN_TEXT_RE.search(s) and not _CJK_RE.search(s):
                return s
    return None


@dataclass
class ModpackScanResult:
    instance_dir: str
    mc_version: str = ""
    mod_loader: str = ""
    modpack_name: str = ""
    modpack_version: str = ""
    jar_count: int = 0
    nested_jar_count: int = 0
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
    # patchouli_books missing zh_cn: list of {jar, namespace, en_path, zh_path, zh_tw_path, has_builtin_zh, has_builtin_zh_tw}
    patchouli_books: list[dict[str, Any]] = field(default_factory=list)
    # other en_us book/guide files in mods (GuideME / AE2 / Lavender / custom): list of dicts
    other_books: list[dict[str, Any]] = field(default_factory=list)
    # Hardcoded English strings found inside datapack advancements / Heracles quests (not using translate keys)
    datapack_hardcoded: list[dict[str, Any]] = field(default_factory=list)
    # FTB Quests snbt files
    ftbquests_files: list[str] = field(default_factory=list)
    # RealmRPG quest JSON files
    realmrpg_files: list[str] = field(default_factory=list)
    # FancyMenu customization files
    fancymenu_files: list[str] = field(default_factory=list)


def _record_datapack_json(
    raw: bytes,
    source: str,
    ns: str,
    rel_path: str,
    res: ModpackScanResult,
) -> None:
    """Detect raw hardcoded English strings in datapack Advancements and Heracles Quests."""
    nl = rel_path.lower()
    is_adv = ("/advancements/" in nl or "/advancement/" in nl) and nl.endswith(".json")
    is_heracles = "/heracles/quests/" in nl and nl.endswith(".json")
    if not (is_adv or is_heracles):
        return
    data = safe_load_json_bytes(raw)
    if not isinstance(data, dict):
        return

    found: dict[str, str] = {}
    if is_adv:
        disp = data.get("display")
        if isinstance(disp, dict):
            for field_name in ("title", "description"):
                txt = _extract_raw_component_text(disp.get(field_name))
                if txt:
                    found[field_name] = txt
    elif is_heracles:
        disp = data.get("display")
        if isinstance(disp, dict):
            for field_name in ("title", "subtitle"):
                txt = _extract_raw_component_text(disp.get(field_name))
                if txt:
                    found[field_name] = txt
            desc = disp.get("description")
            if isinstance(desc, list):
                lines = [s.strip() for s in desc if isinstance(s, str) and _EN_TEXT_RE.search(s) and not _CJK_RE.search(s)]
                if lines:
                    found["description"] = "\n".join(lines[:6])

    if found:
        res.datapack_hardcoded.append({
            "kind": "heracles_quest" if is_heracles else "advancement",
            "source": source,
            "namespace": ns,
            "path": rel_path,
            "strings": found,
        })


def _scan_jar_zipfile(
    z: zipfile.ZipFile,
    jar_label: str,
    res: ModpackScanResult,
    *,
    depth: int = 0,
) -> None:
    """Scan a mod `.jar` archive (and recursively scan embedded Jar-in-Jar archives up to MAX_NESTED_JAR_DEPTH)."""
    infos = z.infolist()
    names = [info.filename for info in infos]
    lower_set = {n.lower() for n in names}

    for info in infos:
        n = info.filename
        if info.is_dir():
            continue
        nl = n.lower()

        # 1. Recursive Jar-in-Jar (Forge/NeoForge META-INF/jarjar/*.jar, Fabric META-INF/jars/*.jar)
        if (
            depth < MAX_NESTED_JAR_DEPTH
            and nl.endswith(".jar")
            and (nl.startswith("meta-inf/jarjar/") or nl.startswith("meta-inf/jars/"))
            and 0 < info.file_size <= MAX_NESTED_JAR_BYTES
        ):
            try:
                nested_bytes = z.read(info)
                with zipfile.ZipFile(io.BytesIO(nested_bytes), "r") as nz:
                    res.nested_jar_count += 1
                    _scan_jar_zipfile(nz, f"{jar_label}::{os.path.basename(n)}", res, depth=depth + 1)
            except Exception:
                pass
            continue

        parts = n.split("/")
        if len(parts) < 3:
            continue
        root_dir = parts[0].lower()
        ns = parts[1]

        # 2. Datapack-side Patchouli books & hardcoded Advancements / Heracles quests
        if root_dir == "data":
            if "patchouli_books/" in nl and "/en_us/" in nl and nl.endswith(".json"):
                zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
                zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
                res.patchouli_books.append({
                    "jar": jar_label,
                    "namespace": ns,
                    "en_path": n,
                    "zh_path": zh_path,
                    "zh_tw_path": zh_tw_path,
                    "has_builtin_zh": zh_path.lower() in lower_set,
                    "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                    "side": "data",
                })
            elif ("/advancements/" in nl or "/advancement/" in nl or "/heracles/quests/" in nl) and nl.endswith(".json"):
                if info.file_size <= 256 * 1024:
                    try:
                        _record_datapack_json(z.read(info), jar_label, ns, n, res)
                    except Exception:
                        pass
            continue

        if root_dir != "assets":
            continue

        # 3. Standard lang files (modern .json and legacy .lang)
        if nl.endswith(("/lang/en_us.json", "/lang/en_us.lang")) and len(parts) == 4:
            data = safe_load_json_bytes(z.read(info)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(info))
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.mod_en.setdefault(ns, {}).update(clean)
                    res.ns_jars.setdefault(ns, [])
                    if jar_label not in res.ns_jars[ns]:
                        res.ns_jars[ns].append(jar_label)
        elif nl.endswith(("/lang/zh_cn.json", "/lang/zh_cn.lang")) and len(parts) == 4:
            data = safe_load_json_bytes(z.read(info)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(info))
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.mod_zh.setdefault(ns, {}).update(clean)
        elif nl.endswith(("/lang/zh_tw.json", "/lang/zh_tw.lang")) and len(parts) == 4:
            data = safe_load_json_bytes(z.read(info)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(info))
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    res.mod_zh_tw.setdefault(ns, {}).update(clean)
        # 4. Asset-side Patchouli books
        elif "patchouli_books/" in nl and "/en_us/" in nl and nl.endswith(".json"):
            zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
            zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
            res.patchouli_books.append({
                "jar": jar_label,
                "namespace": ns,
                "en_path": n,
                "zh_path": zh_path,
                "zh_tw_path": zh_tw_path,
                "has_builtin_zh": zh_path.lower() in lower_set,
                "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                "side": "assets",
            })
        # 5. GuideME / AE2 Markdown / Lavender guidebooks (even without explicit `en_us` in path)
        elif (
            any(tok in nl for tok in ("/ae2guide/", "/guideme/", "/lavender/"))
            and nl.endswith((".md", ".json"))
            and not any(loc in nl for loc in ("/_zh_cn/", "/zh_cn/", "/_zh_tw/", "/zh_tw/", "/_ja_jp/", "/_ko_kr/", "/_ru_ru/"))
        ):
            if "/en_us/" in nl:
                zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
                zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
            else:
                # GuideME / AE2 convention: assets/<ns>/ae2guide/_zh_cn/...
                zh_path = re.sub(r"(/(?:ae2guide|guideme|lavender)/)", r"\1_zh_cn/", n, count=1, flags=re.IGNORECASE)
                zh_tw_path = re.sub(r"(/(?:ae2guide|guideme|lavender)/)", r"\1_zh_tw/", n, count=1, flags=re.IGNORECASE)
            res.other_books.append({
                "jar": jar_label,
                "namespace": ns,
                "en_path": n,
                "zh_path": zh_path,
                "zh_tw_path": zh_tw_path,
                "has_builtin_zh": zh_path.lower() in lower_set,
                "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
            })
        # 6. Other en_us guides/books
        elif (
            "/lang/" not in nl
            and "patchouli_books/" not in nl
            and "en_us" in nl
            and nl.endswith((".json", ".txt", ".md"))
        ):
            zh_path = re.sub(r"en_us", "zh_cn", n, flags=re.IGNORECASE)
            zh_tw_path = re.sub(r"en_us", "zh_tw", n, flags=re.IGNORECASE)
            res.other_books.append({
                "jar": jar_label,
                "namespace": ns,
                "en_path": n,
                "zh_path": zh_path,
                "zh_tw_path": zh_tw_path,
                "has_builtin_zh": zh_path.lower() in lower_set,
                "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
            })


def _scan_external_pack_roots(instance_dir: str, res: ModpackScanResult) -> None:
    """Scan Paxi, OpenLoader, Global Packs, and loose datapacks folders commonly missed by standard scanners."""
    extra_rp_dirs = (
        os.path.join(instance_dir, "config", "paxi", "resourcepacks"),
        os.path.join(instance_dir, "config", "openloader", "resources"),
        os.path.join(instance_dir, "global_packs", "required_resources"),
        os.path.join(instance_dir, "global_packs", "optional_resources"),
    )
    for rp_root in extra_rp_dirs:
        if not os.path.isdir(rp_root):
            continue
        rel_tag = os.path.relpath(rp_root, instance_dir).replace("\\", "/")
        for item in sorted(os.listdir(rp_root)):
            low_item = item.lower()
            if low_item.startswith(("otherworld-dnd-zh", "zh_cn_", "zh_tw_", "minecraft-mod-language")) or "-verified-zh_" in low_item:
                continue
            fp = os.path.join(rp_root, item)
            label = f"{rel_tag}/{item}"
            if low_item.endswith(".zip") and os.path.isfile(fp):
                _scan_rp_zip(fp, label, res)
            elif os.path.isdir(fp):
                _scan_rp_dir(fp, label, res)

    extra_dp_dirs = (
        os.path.join(instance_dir, "config", "paxi", "datapacks"),
        os.path.join(instance_dir, "config", "openloader", "data"),
        os.path.join(instance_dir, "global_packs", "required_data"),
        os.path.join(instance_dir, "datapacks"),
    )
    for dp_root in extra_dp_dirs:
        if not os.path.isdir(dp_root):
            continue
        rel_tag = os.path.relpath(dp_root, instance_dir).replace("\\", "/")
        for item in sorted(os.listdir(dp_root)):
            fp = os.path.join(dp_root, item)
            label = f"{rel_tag}/{item}"
            if item.lower().endswith(".zip") and os.path.isfile(fp):
                _scan_datapack_zip(fp, label, res)
            elif os.path.isdir(fp):
                _scan_datapack_dir(fp, label, res)


def _scan_datapack_zip(zip_path: str, source_label: str, res: ModpackScanResult) -> None:
    try:
        with zipfile.ZipFile(zip_path, "r") as z:
            lower_set = {n.lower() for n in z.namelist()}
            for info in z.infolist():
                if info.is_dir():
                    continue
                n = info.filename
                nl = n.lower()
                parts = n.split("/")
                if len(parts) < 3 or parts[0].lower() != "data":
                    continue
                ns = parts[1]
                if "patchouli_books/" in nl and "/en_us/" in nl and nl.endswith(".json"):
                    zh_path = re.sub(r"/en_us/", "/zh_cn/", n, flags=re.IGNORECASE)
                    zh_tw_path = re.sub(r"/en_us/", "/zh_tw/", n, flags=re.IGNORECASE)
                    res.patchouli_books.append({
                        "jar": source_label,
                        "namespace": ns,
                        "en_path": n,
                        "zh_path": zh_path,
                        "zh_tw_path": zh_tw_path,
                        "has_builtin_zh": zh_path.lower() in lower_set,
                        "has_builtin_zh_tw": zh_tw_path.lower() in lower_set,
                        "side": "data",
                    })
                elif ("/advancements/" in nl or "/advancement/" in nl or "/heracles/quests/" in nl) and nl.endswith(".json"):
                    if info.file_size <= 256 * 1024:
                        _record_datapack_json(z.read(info), source_label, ns, n, res)
    except Exception:
        pass


def _scan_datapack_dir(dir_path: str, source_label: str, res: ModpackScanResult) -> None:
    data_dir = os.path.join(dir_path, "data")
    if not os.path.isdir(data_dir):
        return
    for root, _, files in os.walk(data_dir):
        for fn in sorted(files):
            if not fn.lower().endswith(".json"):
                continue
            fp = os.path.join(root, fn)
            rel = os.path.relpath(fp, dir_path).replace("\\", "/")
            parts = rel.split("/")
            if len(parts) < 3:
                continue
            ns = parts[1]
            nl = rel.lower()
            if "patchouli_books/" in nl and "/en_us/" in nl:
                zh_rel = re.sub(r"/en_us/", "/zh_cn/", rel, flags=re.IGNORECASE)
                tw_rel = re.sub(r"/en_us/", "/zh_tw/", rel, flags=re.IGNORECASE)
                res.patchouli_books.append({
                    "jar": source_label,
                    "namespace": ns,
                    "en_path": rel,
                    "zh_path": zh_rel,
                    "zh_tw_path": tw_rel,
                    "has_builtin_zh": os.path.isfile(os.path.join(dir_path, zh_rel)),
                    "has_builtin_zh_tw": os.path.isfile(os.path.join(dir_path, tw_rel)),
                    "side": "data",
                })
            elif "/advancements/" in nl or "/advancement/" in nl or "/heracles/quests/" in nl:
                try:
                    if os.path.getsize(fp) <= 256 * 1024:
                        with open(fp, "rb") as f:
                            _record_datapack_json(f.read(), source_label, ns, rel, res)
                except Exception:
                    pass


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

    # 2. Scan mods/*.jar (including nested Jar-in-Jar, datapack books & hardcoded advancements)
    mods_dir = os.path.join(instance_dir, "mods")
    if os.path.isdir(mods_dir):
        jars = sorted(f for f in os.listdir(mods_dir) if f.lower().endswith(".jar"))
        res.jar_count = len(jars)
        for jar_name in jars:
            jar_path = os.path.join(mods_dir, jar_name)
            try:
                with zipfile.ZipFile(jar_path, "r") as z:
                    _scan_jar_zipfile(z, jar_name, res, depth=0)
            except Exception:
                continue

    # 3. Scan enabled resourcepacks + Paxi / OpenLoader / Global Packs / Datapacks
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
        _scan_external_pack_roots(instance_dir, res)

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
      - or an uploaded modpack zip extracted to an isolated folder (including Paxi/OpenLoader/Datapacks).
    Never reads or modifies anything outside `folder_dir`.
    """
    folder_abs = os.path.abspath(folder_dir)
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
                _scan_jar_zipfile(z, jar_name, res, depth=0)
        except Exception:
            continue

    # Also pick up Paxi / OpenLoader / Global Packs / Datapacks if present inside uploaded/selected folder
    _scan_external_pack_roots(folder_abs, res)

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
                    if nl.endswith(("/lang/en_us.json", "/lang/en_us.lang")):
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.rp_en.setdefault(ns, {}).update(clean)
                                res.rp_sources.setdefault(ns, [])
                                if pack_name not in res.rp_sources[ns]:
                                    res.rp_sources[ns].append(pack_name)
                    elif nl.endswith(("/lang/zh_cn.json", "/lang/zh_cn.lang")):
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
                        if isinstance(data, dict):
                            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                            if clean:
                                res.rp_zh.setdefault(ns, {}).update(clean)
                    elif nl.endswith(("/lang/zh_tw.json", "/lang/zh_tw.lang")):
                        data = safe_load_json_bytes(z.read(n)) if nl.endswith(".json") else safe_load_lang_bytes(z.read(n))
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
        for fname, loader, target_map, record_src in (
            ("en_us.json", safe_load_json_bytes, res.rp_en, True),
            ("en_us.lang", safe_load_lang_bytes, res.rp_en, True),
            ("zh_cn.json", safe_load_json_bytes, res.rp_zh, False),
            ("zh_cn.lang", safe_load_lang_bytes, res.rp_zh, False),
            ("zh_tw.json", safe_load_json_bytes, res.rp_zh_tw, False),
            ("zh_tw.lang", safe_load_lang_bytes, res.rp_zh_tw, False),
        ):
            fp = os.path.join(lang_dir, fname)
            if not os.path.isfile(fp):
                continue
            with open(fp, "rb") as f:
                data = loader(f.read())
            if isinstance(data, dict):
                clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
                if clean:
                    target_map.setdefault(ns, {}).update(clean)
                    if record_src:
                        res.rp_sources.setdefault(ns, [])
                        if pack_name not in res.rp_sources[ns]:
                            res.rp_sources[ns].append(pack_name)


def build_summary_dict(
    scan: ModpackScanResult,
    cfpa_zh: dict[str, dict[str, str]] | None = None,
    glossary_terms: int = 0,
) -> dict[str, Any]:
    """Produce a JSON-serializable summary of missing translation keys per namespace."""
    cfpa_zh = cfpa_zh or {}
    all_ns = sorted(set(scan.mod_en.keys()) | set(scan.rp_en.keys()))

    rows: list[dict[str, Any]] = []
    total_en = 0
    total_mod_zh = 0
    total_cfpa_hit = 0
    total_still_missing = 0

    for ns in all_ns:
        en_map = dict(scan.mod_en.get(ns, {}))
        en_map.update(scan.rp_en.get(ns, {}))
        zh_builtin = dict(scan.mod_zh.get(ns, {}))
        zh_builtin.update(scan.rp_zh.get(ns, {}))
        zh_cfpa = cfpa_zh.get(ns, {})

        en_cnt = len(en_map)
        builtin_hit = sum(1 for k in en_map if k in zh_builtin)
        cfpa_only_hit = sum(1 for k in en_map if k not in zh_builtin and k in zh_cfpa)
        missing_cnt = en_cnt - builtin_hit - cfpa_only_hit

        total_en += en_cnt
        total_mod_zh += builtin_hit
        total_cfpa_hit += cfpa_only_hit
        total_still_missing += missing_cnt

        rows.append({
            "namespace": ns,
            "jars": scan.ns_jars.get(ns, []),
            "rp_sources": scan.rp_sources.get(ns, []),
            "total_en": en_cnt,
            "builtin_zh": builtin_hit,
            "cfpa_zh": cfpa_only_hit,
            "missing": missing_cnt,
            "coverage_pct": round(((builtin_hit + cfpa_only_hit) / en_cnt * 100.0), 1) if en_cnt else 100.0,
        })

    rows.sort(key=lambda r: (-r["missing"], -r["total_en"], r["namespace"]))
    patchouli_missing = [b for b in scan.patchouli_books if not b["has_builtin_zh"]]
    other_books_missing = [b for b in scan.other_books if not b["has_builtin_zh"]]

    return {
        "instance_dir": scan.instance_dir,
        "modpack_name": scan.modpack_name,
        "modpack_version": scan.modpack_version,
        "mc_version": scan.mc_version,
        "mod_loader": scan.mod_loader,
        "jar_count": scan.jar_count,
        "nested_jar_count": scan.nested_jar_count,
        "namespaces_count": len(all_ns),
        "total_en_keys": total_en,
        "total_builtin_zh": total_mod_zh,
        "total_cfpa_zh": total_cfpa_hit,
        "total_still_missing": total_still_missing,
        "overall_coverage_pct": round(((total_mod_zh + total_cfpa_hit) / total_en * 100.0), 1) if total_en else 100.0,
        "patchouli_books_total": len(scan.patchouli_books),
        "patchouli_books_missing_zh": len(patchouli_missing),
        "other_books_total": len(scan.other_books),
        "other_books_missing_zh": len(other_books_missing),
        "datapack_hardcoded_count": len(scan.datapack_hardcoded),
        "ftbquests_files_count": len(scan.ftbquests_files),
        "realmrpg_files_count": len(scan.realmrpg_files),
        "fancymenu_files_count": len(scan.fancymenu_files),
        "glossary_terms": glossary_terms,
        "namespaces": rows,
        "patchouli_missing": patchouli_missing[:200],
        "other_books_missing": other_books_missing[:100],
        "datapack_hardcoded": scan.datapack_hardcoded[:100],
    }
