"""Packager: builds Minecraft Resource Pack zip and safely applies config/quest patches with backup."""

from __future__ import annotations

import json
import os
import shutil
import zipfile
from datetime import datetime
from typing import Any


# Minecraft pack_format mapping by minor version (1.7–1.21+)
PACK_FORMAT_MAP = {
    "1.7": 1,
    "1.10": 2,
    "1.12": 3,
    "1.16": 6,
    "1.18": 8,
    "1.19": 12,
    "1.20": 15,  # 1.20 / 1.20.1
    "1.21": 34,
}


def _is_legacy_lang_version(mc_version: str) -> bool:
    v = (mc_version or "").strip()
    return v.startswith(("1.7", "1.8", "1.9", "1.10", "1.11", "1.12"))


def get_pack_format(mc_version: str) -> int:
    parts = mc_version.strip().split(".")
    minor = ".".join(parts[:2]) if len(parts) >= 2 else "1.20"
    return PACK_FORMAT_MAP.get(minor, 15)


def build_resource_pack(
    output_zip_path: str,
    *,
    lang_files: dict[str, dict[str, str]],
    extra_assets: dict[str, bytes] | None = None,
    mc_version: str = "1.20.1",
    description: str = "Otherworld [Dungeons & Dragons] 官方术语简体中文全量汉化包",
    target_locale: str = "zh_cn",
) -> dict[str, Any]:
    """Package all lang/{target_locale}.json namespaces and extra assets (Patchouli/books) into a standard MC Resource Pack."""
    loc = "zh_tw" if (target_locale or "zh_cn").strip().lower().replace("-", "_") in ("zh_tw", "tw", "zh_hant", "hant") else "zh_cn"
    os.makedirs(os.path.dirname(os.path.abspath(output_zip_path)), exist_ok=True)
    extra_assets = extra_assets or {}

    pack_meta = {
        "pack": {
            "pack_format": get_pack_format(mc_version),
            "description": description,
        }
    }

    written_namespaces = 0
    written_keys = 0
    written_extra = 0

    with zipfile.ZipFile(output_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("pack.mcmeta", json.dumps(pack_meta, ensure_ascii=False, indent=2))

        is_legacy = _is_legacy_lang_version(mc_version)
        for ns in sorted(lang_files.keys()):
            d = lang_files[ns]
            if not d:
                continue
            if is_legacy:
                lang_lines = "\n".join(f"{k}={v.replace(chr(10), ' ')}" for k, v in sorted(d.items())) + "\n"
                z.writestr(f"assets/{ns}/lang/{loc}.lang", lang_lines.encode("utf-8"))
                # MC 1.10.2 uses mixed case zh_CN.lang / zh_TW.lang
                if mc_version.strip().startswith(("1.7", "1.8", "1.9", "1.10")):
                    mixed = "zh_TW" if loc == "zh_tw" else "zh_CN"
                    z.writestr(f"assets/{ns}/lang/{mixed}.lang", lang_lines.encode("utf-8"))
            else:
                payload = json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True)
                z.writestr(f"assets/{ns}/lang/{loc}.json", payload.encode("utf-8"))
            written_namespaces += 1
            written_keys += len(d)

        for rel_path in sorted(extra_assets.keys()):
            norm = rel_path.replace("\\", "/").lstrip("/")
            z.writestr(norm, extra_assets[rel_path])
            written_extra += 1

    return {
        "output_zip": os.path.abspath(output_zip_path),
        "target_locale": loc,
        "size_bytes": os.path.getsize(output_zip_path),
        "namespaces": written_namespaces,
        "lang_keys": written_keys,
        "extra_assets": written_extra,
    }


def backup_file_if_needed(instance_dir: str, target_path: str, backup_root_name: str = "backup_before_zh_cn") -> str:
    """Create a one-time clean backup of an original instance file before modifying it."""
    rel = os.path.relpath(target_path, instance_dir)
    backup_path = os.path.join(instance_dir, backup_root_name, rel)
    if not os.path.exists(backup_path) and os.path.isfile(target_path):
        os.makedirs(os.path.dirname(backup_path), exist_ok=True)
        shutil.copy2(target_path, backup_path)
    return backup_path


def write_rollback_script(instance_dir: str, backup_root_name: str = "backup_before_zh_cn") -> str:
    """Generate a PowerShell rollback script inside the backup folder to restore original files safely."""
    backup_dir = os.path.join(instance_dir, backup_root_name)
    os.makedirs(backup_dir, exist_ok=True)
    script_path = os.path.join(backup_dir, "RESTORE_ORIGINAL.ps1")
    script = f"""# 一键还原脚本：将汉化修改过的 config / options.txt 还原为备份原件
$ErrorActionPreference = 'Stop'
$BackupRoot = $PSScriptRoot
$InstanceRoot = Split-Path -Parent $BackupRoot
Get-ChildItem -LiteralPath $BackupRoot -Recurse -File | Where-Object {{ $_.Name -ne 'RESTORE_ORIGINAL.ps1' }} | ForEach-Object {{
    $rel = $_.FullName.Substring($BackupRoot.Length + 1)
    $dst = Join-Path $InstanceRoot $rel
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath $_.FullName -Destination $dst -Force
    Write-Host "Restored: $rel"
}}
Write-Host "已全部还原完成！如需彻底移除汉化资源包，可从 resourcepacks 目录删除对应 zip。"
"""
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script)
    return script_path


def install_resource_pack_and_enable(
    instance_dir: str,
    pack_zip_path: str,
    *,
    set_language_zh_cn: bool = True,
    target_locale: str = "zh_cn",
    backup_root_name: str = "backup_before_zh_cn",
) -> dict[str, Any]:
    """Copy the resource pack into instance/resourcepacks and enable it at highest priority in options.txt."""
    loc = "zh_tw" if (target_locale or "zh_cn").strip().lower().replace("-", "_") in ("zh_tw", "tw", "zh_hant", "hant") else "zh_cn"
    rp_dir = os.path.join(instance_dir, "resourcepacks")
    os.makedirs(rp_dir, exist_ok=True)
    pack_filename = os.path.basename(pack_zip_path)
    dst_zip = os.path.join(rp_dir, pack_filename)
    if os.path.realpath(pack_zip_path) != os.path.realpath(dst_zip):
        shutil.copy2(pack_zip_path, dst_zip)

    options_path = os.path.join(instance_dir, "options.txt")
    options_updated = False
    entry_token = f"file/{pack_filename}"
    if os.path.isfile(options_path):
        backup_file_if_needed(instance_dir, options_path, backup_root_name)
        with open(options_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        new_lines: list[str] = []
        found_lang = False
        found_rp = False

        for line in lines:
            if set_language_zh_cn and line.startswith("lang:"):
                new_lines.append(f"lang:{loc}\n")
                found_lang = True
            elif line.startswith("resourcePacks:"):
                raw = line.split(":", 1)[1].strip()
                try:
                    arr = json.loads(raw)
                    if not isinstance(arr, list):
                        arr = []
                except Exception:
                    arr = []
                # Put our pack at the very end = highest priority in Minecraft!
                arr = [x for x in arr if x != entry_token]
                arr.append(entry_token)
                new_lines.append("resourcePacks:" + json.dumps(arr, ensure_ascii=False, separators=(",", ":")) + "\n")
                found_rp = True
            else:
                new_lines.append(line)

        if set_language_zh_cn and not found_lang:
            new_lines.append(f"lang:{loc}\n")
        if not found_rp:
            new_lines.append(f'resourcePacks:["vanilla","{entry_token}"]\n')

        with open(options_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        options_updated = True
    else:
        # Freshly downloaded modpack not yet launched: create minimal options.txt so first launch is already Chinese!
        init_lines = [
            "resourcePacks:" + json.dumps(["vanilla", entry_token], ensure_ascii=False, separators=(",", ":")) + "\n",
        ]
        if set_language_zh_cn:
            init_lines.append(f"lang:{loc}\n")
        with open(options_path, "w", encoding="utf-8") as f:
            f.writelines(init_lines)
        options_updated = True

    rollback = write_rollback_script(instance_dir, backup_root_name)
    return {
        "installed_zip": dst_zip,
        "options_updated": options_updated,
        "language_set": loc if set_language_zh_cn else "unchanged",
        "rollback_script": rollback,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
