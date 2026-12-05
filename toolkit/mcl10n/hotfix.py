"""Community Hotfix Patch Bundle (.mcl10n-patch.zip) exporter, verifier, and safe importer.

Allows players and modpack maintainers to package their custom terminology fixes, anime/IP overrides,
or newly translated mods from `packs/user_custom/` and `packs/user_custom_zh_tw/` into a lightweight,
SHA-256 verified community patch zip that anyone else can import with one click without polluting
the underlying Tier 1 / Tier 2 base library.
"""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from datetime import datetime
from typing import Any

from .registry import VerifiedModRegistry, has_traditional_chinese
from .zh_tw import has_simplified_chinese


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_hotfix_patch(
    registry: VerifiedModRegistry,
    out_zip_path: str,
    *,
    patch_name: str = "Community Hotfix Patch",
    author: str = "",
    description: str = "",
    namespaces: list[str] | None = None,
    include_tier1_if_named: bool = False,
) -> dict[str, Any]:
    """Export custom zh_cn / zh_tw overrides into a checksummed `.mcl10n-patch.zip` bundle."""
    os.makedirs(os.path.dirname(os.path.abspath(out_zip_path)), exist_ok=True)
    ns_filter = {n.strip() for n in (namespaces or []) if n.strip()}

    files_to_pack: dict[str, bytes] = {}
    checksums: dict[str, str] = {}
    stats = {"zh_cn": {"namespaces": 0, "keys": 0}, "zh_tw": {"namespaces": 0, "keys": 0}}
    included_ns: dict[str, list[str]] = {"zh_cn": [], "zh_tw": []}

    def _collect(src_dir: str, loc: str) -> None:
        if not os.path.isdir(src_dir):
            return
        for fn in sorted(os.listdir(src_dir)):
            if not fn.endswith(".json"):
                continue
            ns = fn[:-5]
            if ns_filter and ns not in ns_filter:
                continue
            fp = os.path.join(src_dir, fn)
            try:
                with open(fp, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
            except Exception:
                continue
            if not isinstance(data, dict) or not data:
                continue
            clean = {str(k): v for k, v in data.items() if isinstance(v, str) and v.strip()}
            if not clean:
                continue
            rel = f"{loc}/{ns}.json"
            raw = json.dumps(clean, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
            files_to_pack[rel] = raw
            checksums[rel] = _sha256_bytes(raw)
            stats[loc]["namespaces"] += 1
            stats[loc]["keys"] += len(clean)
            included_ns[loc].append(ns)

    _collect(registry.user_dir, "zh_cn")
    _collect(registry.user_tw_dir, "zh_tw")

    # Optional: allow exporting explicitly named Tier 1 mods as a shareable patch
    if include_tier1_if_named and ns_filter:
        for ns in sorted(ns_filter):
            rel = f"zh_cn/{ns}.json"
            if rel in files_to_pack:
                continue
            p1 = os.path.join(registry.tier1_dir, f"{ns}.json")
            if os.path.isfile(p1):
                with open(p1, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data:
                    raw = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
                    files_to_pack[rel] = raw
                    checksums[rel] = _sha256_bytes(raw)
                    stats["zh_cn"]["namespaces"] += 1
                    stats["zh_cn"]["keys"] += len(data)
                    included_ns["zh_cn"].append(ns)

    if not files_to_pack:
        raise ValueError("当前 user_custom / user_custom_zh_tw 目录为空，没有可导出的自定义热修补丁词条")

    manifest = {
        "schema_version": "1.0.0",
        "format": "mcl10n-community-hotfix-patch",
        "patch_name": patch_name.strip() or "Community Hotfix Patch",
        "author": author.strip(),
        "description": description.strip(),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "stats": stats,
        "namespaces": included_ns,
        "sha256": checksums,
    }

    with zipfile.ZipFile(out_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("patch.manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
        for rel in sorted(files_to_pack.keys()):
            z.writestr(rel, files_to_pack[rel])

    return {
        "output_zip": os.path.abspath(out_zip_path),
        "size_bytes": os.path.getsize(out_zip_path),
        "manifest": manifest,
    }


def inspect_hotfix_patch(patch_zip_path: str) -> dict[str, Any]:
    """Inspect & verify SHA-256 integrity of a community hotfix patch zip before importing."""
    if not os.path.isfile(patch_zip_path):
        raise FileNotFoundError(f"补丁文件不存在: {patch_zip_path}")

    with zipfile.ZipFile(patch_zip_path, "r") as z:
        if "patch.manifest.json" not in z.namelist():
            raise ValueError("无效的社区热修补丁包：缺少 patch.manifest.json")
        manifest = json.loads(z.read("patch.manifest.json").decode("utf-8-sig"))
        expected_sha = manifest.get("sha256", {})
        bad_checksums: list[str] = []
        for rel, exp_hash in expected_sha.items():
            if rel not in z.namelist():
                bad_checksums.append(f"{rel} (missing)")
                continue
            actual = _sha256_bytes(z.read(rel))
            if actual != exp_hash:
                bad_checksums.append(f"{rel} (checksum mismatch)")
        return {
            "patch_zip": os.path.abspath(patch_zip_path),
            "valid_integrity": len(bad_checksums) == 0,
            "bad_checksums": bad_checksums,
            "manifest": manifest,
        }


def import_hotfix_patch(
    registry: VerifiedModRegistry,
    patch_zip_path: str,
    *,
    overwrite_existing: bool = True,
) -> dict[str, Any]:
    """Verify integrity & zh_cn/zh_tw purity, then safely merge a community hotfix patch into user_custom."""
    check = inspect_hotfix_patch(patch_zip_path)
    if not check["valid_integrity"]:
        raise ValueError(f"热修补丁 SHA-256 校验失败: {check['bad_checksums']}")

    os.makedirs(registry.user_dir, exist_ok=True)
    os.makedirs(registry.user_tw_dir, exist_ok=True)

    imported_cn_ns = 0
    imported_cn_keys = 0
    imported_tw_ns = 0
    imported_tw_keys = 0
    rejected: list[dict[str, str]] = []

    with zipfile.ZipFile(patch_zip_path, "r") as z:
        for name in sorted(z.namelist()):
            if not name.endswith(".json") or name == "patch.manifest.json":
                continue
            parts = name.split("/")
            if len(parts) != 2 or parts[0] not in ("zh_cn", "zh_tw"):
                continue
            loc, fn = parts[0], parts[1]
            ns = fn[:-5]
            try:
                incoming = json.loads(z.read(name).decode("utf-8-sig"))
            except Exception as e:
                rejected.append({"file": name, "error": str(e)})
                continue
            if not isinstance(incoming, dict):
                rejected.append({"file": name, "error": "JSON root must be an object"})
                continue

            clean: dict[str, str] = {}
            for k, v in incoming.items():
                if not isinstance(v, str) or not v.strip():
                    continue
                if loc == "zh_cn" and has_traditional_chinese(v):
                    rejected.append({"file": name, "key": str(k), "error": "zh_cn 补丁含繁体字符"})
                    continue
                if loc == "zh_tw" and has_simplified_chinese(v):
                    rejected.append({"file": name, "key": str(k), "error": "zh_tw 补丁含简体专属字符"})
                    continue
                clean[str(k)] = v

            if not clean:
                continue

            dst_dir = registry.user_tw_dir if loc == "zh_tw" else registry.user_dir
            dst_path = os.path.join(dst_dir, f"{ns}.json")
            existing: dict[str, str] = {}
            if os.path.isfile(dst_path):
                try:
                    with open(dst_path, "r", encoding="utf-8-sig") as f:
                        existing = json.load(f)
                except Exception:
                    existing = {}

            added_here = 0
            for k, v in clean.items():
                if overwrite_existing or k not in existing:
                    existing[k] = v
                    added_here += 1

            with open(dst_path, "w", encoding="utf-8") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2, sort_keys=True)

            if loc == "zh_tw":
                imported_tw_ns += 1
                imported_tw_keys += added_here
            else:
                imported_cn_ns += 1
                imported_cn_keys += added_here

    registry.refresh_user_custom()
    return {
        "patch_name": check["manifest"].get("patch_name", ""),
        "author": check["manifest"].get("author", ""),
        "imported_cn_namespaces": imported_cn_ns,
        "imported_cn_keys": imported_cn_keys,
        "imported_tw_namespaces": imported_tw_ns,
        "imported_tw_keys": imported_tw_keys,
        "rejected": rejected,
    }
