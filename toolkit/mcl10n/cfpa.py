"""CFPA (Minecraft-Mod-Language-Package) community localization loader and downloader."""

from __future__ import annotations

import json
import os
import urllib.request
import zipfile
from typing import Any

from .scanner import safe_load_json_bytes
from .validator import validate_translation_pair

CFPA_BASE_URL = "https://github.com/CFPAOrg/Minecraft-Mod-Language-Package/releases/download/autobuild"

# Ordered fallback chains per MC minor version
VERSION_PACK_CHAINS: dict[str, list[str]] = {
    "1.20": [
        "Minecraft-Mod-Language-Modpack-1-20.zip",
        "Minecraft-Mod-Language-Modpack-1-20-Fabric.zip",
        "Minecraft-Mod-Language-Modpack-1-21.zip",
        "Minecraft-Mod-Language-Modpack-1-19.zip",
    ],
    "1.21": [
        "Minecraft-Mod-Language-Modpack-1-21.zip",
        "Minecraft-Mod-Language-Modpack-1-21-Fabric.zip",
        "Minecraft-Mod-Language-Modpack-1-20.zip",
    ],
    "1.19": [
        "Minecraft-Mod-Language-Modpack-1-19.zip",
        "Minecraft-Mod-Language-Modpack-1-20.zip",
        "Minecraft-Mod-Language-Modpack-1-18.zip",
    ],
    "1.18": [
        "Minecraft-Mod-Language-Modpack-1-18.zip",
        "Minecraft-Mod-Language-Modpack-1-18-Fabric.zip",
        "Minecraft-Mod-Language-Modpack-1-19.zip",
    ],
    "1.16": [
        "Minecraft-Mod-Language-Modpack-1-16.zip",
        "Minecraft-Mod-Language-Modpack-1-16-Fabric.zip",
    ],
}


def pick_pack_chain(mc_version: str) -> list[str]:
    parts = mc_version.strip().split(".")
    minor = ".".join(parts[:2]) if len(parts) >= 2 else "1.20"
    return VERSION_PACK_CHAINS.get(minor, VERSION_PACK_CHAINS["1.20"])


def ensure_cfpa_packs(cache_dir: str, mc_version: str = "1.20.1", *, download_missing: bool = True) -> list[str]:
    """Ensure CFPA zip packs exist in cache_dir and return local file paths in priority order."""
    os.makedirs(cache_dir, exist_ok=True)
    chain = pick_pack_chain(mc_version)
    paths: list[str] = []
    for fname in chain:
        local = os.path.join(cache_dir, fname)
        if not os.path.isfile(local) and download_missing:
            url = f"{CFPA_BASE_URL}/{fname}"
            req = urllib.request.Request(url, headers={"User-Agent": "mc-modpack-l10n-toolkit/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=60) as resp, open(local, "wb") as out:
                    out.write(resp.read())
            except Exception:
                continue
        if os.path.isfile(local):
            paths.append(local)
    return paths


def load_cfpa_corpus(pack_paths: list[str]) -> tuple[dict[str, dict[str, str]], dict[str, bytes], set[str]]:
    """Load CFPA zh_cn lang dicts and raw zh_cn asset files (e.g. Patchouli books).

    Returns:
      - lang_by_ns: namespace -> {key: zh_cn}
      - asset_bytes: normalized relative path inside zip -> raw bytes (for non-lang zh_cn files like patchouli)
      - lower_asset_paths: set of lowercased paths present in CFPA packs
    """
    lang_by_ns: dict[str, dict[str, str]] = {}
    asset_bytes: dict[str, bytes] = {}
    lower_paths: set[str] = set()

    for p in pack_paths:
        if not os.path.isfile(p):
            continue
        try:
            with zipfile.ZipFile(p, "r") as z:
                for n in z.namelist():
                    nl = n.lower()
                    if not nl.startswith("assets/") or nl.endswith("/"):
                        continue
                    lower_paths.add(nl)
                    parts = n.split("/")
                    if nl.endswith("/lang/zh_cn.json") and len(parts) == 4:
                        ns = parts[1]
                        data = safe_load_json_bytes(z.read(n))
                        if isinstance(data, dict):
                            dst = lang_by_ns.setdefault(ns, {})
                            for k, v in data.items():
                                if k not in dst and isinstance(v, str) and v.strip():
                                    dst[k] = v
                    elif "/zh_cn/" in nl or "zh_cn" in parts[-1].lower():
                        if n not in asset_bytes:
                            asset_bytes[n] = z.read(n)
        except Exception:
            continue

    return lang_by_ns, asset_bytes, lower_paths


def match_cfpa_for_namespace(
    ns: str,
    en_dict: dict[str, str],
    builtin_zh: dict[str, str],
    cfpa_zh: dict[str, str],
) -> tuple[dict[str, str], dict[str, str], list[dict[str, Any]]]:
    """Match missing keys against CFPA with strict placeholder validation.

    Returns: (accepted_cfpa_dict, still_missing_en_dict, rejected_records)
    """
    accepted: dict[str, str] = {}
    still_missing: dict[str, str] = {}
    rejected: list[dict[str, Any]] = []

    for k, src in en_dict.items():
        if not isinstance(src, str) or not src.strip():
            continue
        if k in builtin_zh:
            continue
        cand = cfpa_zh.get(k)
        if isinstance(cand, str) and cand.strip():
            issues = validate_translation_pair(k, src, cand)
            errs = [i for i in issues if i["severity"] == "error"]
            if not errs:
                accepted[k] = cand
                continue
            rejected.append({"namespace": ns, "key": k, "src": src, "cfpa": cand, "errors": errs})
        still_missing[k] = src

    return accepted, still_missing, rejected
