"""Discover and download top popular Minecraft mods from Modrinth API to audit & expand Verified Mod Registry."""

from __future__ import annotations

import concurrent.futures
import json
import os
import urllib.parse
import urllib.request
import zipfile
from typing import Any

from .registry import VerifiedModRegistry
from .scanner import safe_load_json_bytes

MODRINTH_API = "https://api.modrinth.com/v2"
USER_AGENT = "mc-modpack-l10n-toolkit/2.0 (verified-l10n-crawler)"


def _get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_top_mods(
    mc_version: str = "1.20.1",
    *,
    limit: int = 100,
    offset: int = 0,
    category: str | None = None,
) -> list[dict[str, Any]]:
    facets: list[list[str]] = [["project_type:mod"], [f"versions:{mc_version}"]]
    if category:
        facets.append([f"categories:{category}"])
    qs = urllib.parse.urlencode({
        "limit": min(limit, 100),
        "offset": offset,
        "index": "downloads",
        "facets": json.dumps(facets),
    })
    data = _get_json(f"{MODRINTH_API}/search?{qs}")
    return data.get("hits", [])


def fetch_latest_jar_for_project(
    project_id: str,
    slug: str,
    mc_version: str,
    cache_dir: str,
    *,
    max_size_mb: float = 20.0,
) -> dict[str, Any]:
    """Download the primary .jar for a Modrinth project on mc_version into cache_dir."""
    os.makedirs(cache_dir, exist_ok=True)
    try:
        qs = urllib.parse.urlencode({"game_versions": json.dumps([mc_version])})
        versions = _get_json(f"{MODRINTH_API}/project/{project_id}/version?{qs}", timeout=20)
        if not versions:
            return {"slug": slug, "ok": False, "reason": "no_version"}
        # Prefer Forge or NeoForge or Fabric primary jar
        chosen_file = None
        chosen_ver = None
        for v in versions:
            files = v.get("files", [])
            for f in files:
                if f.get("filename", "").lower().endswith(".jar"):
                    if f.get("size", 0) <= max_size_mb * 1024 * 1024:
                        chosen_file = f
                        chosen_ver = v
                        break
            if chosen_file:
                break
        if not chosen_file:
            return {"slug": slug, "ok": False, "reason": "no_suitable_jar"}

        fname = chosen_file["filename"]
        local_path = os.path.join(cache_dir, fname)
        if not os.path.isfile(local_path):
            req = urllib.request.Request(chosen_file["url"], headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=45) as resp, open(local_path, "wb") as out:
                out.write(resp.read())

        return {
            "slug": slug,
            "project_id": project_id,
            "ok": True,
            "jar_path": local_path,
            "filename": fname,
            "version": chosen_ver.get("version_number", ""),
            "loaders": chosen_ver.get("loaders", []),
        }
    except Exception as e:
        return {"slug": slug, "ok": False, "reason": str(e)}


def audit_popular_jars_against_registry(
    jar_records: list[dict[str, Any]],
    registry: VerifiedModRegistry,
) -> dict[str, Any]:
    """Extract authentic en_us.json from downloaded official jars and diff against builtin zh_cn + registry."""
    t1_set = registry.get_allowed_namespaces("tier1_only")
    all_reg_set = registry.get_allowed_namespaces("all_verified")

    missing_by_ns: dict[str, dict[str, str]] = {}
    ns_meta: dict[str, dict[str, Any]] = {}
    already_full_ns: list[str] = []
    no_lang_mods: int = 0

    for rec in jar_records:
        if not rec.get("ok"):
            continue
        jp = rec["jar_path"]
        try:
            with zipfile.ZipFile(jp, "r") as z:
                en_map: dict[str, dict[str, str]] = {}
                zh_map: dict[str, dict[str, str]] = {}
                for n in z.namelist():
                    nl = n.lower()
                    parts = n.split("/")
                    if nl.startswith("assets/") and len(parts) == 4:
                        ns = parts[1]
                        if nl.endswith("/lang/en_us.json"):
                            d = safe_load_json_bytes(z.read(n))
                            if isinstance(d, dict):
                                clean = {str(k): v for k, v in d.items() if isinstance(v, str) and v.strip()}
                                if clean:
                                    en_map.setdefault(ns, {}).update(clean)
                        elif nl.endswith("/lang/zh_cn.json"):
                            d = safe_load_json_bytes(z.read(n))
                            if isinstance(d, dict):
                                clean = {str(k): v for k, v in d.items() if isinstance(v, str) and v.strip()}
                                if clean:
                                    zh_map.setdefault(ns, {}).update(clean)

                if not en_map:
                    no_lang_mods += 1
                    continue

                for ns, ed in en_map.items():
                    if ns == "minecraft":
                        continue
                    bz = zh_map.get(ns, {})
                    rz = registry.load_namespace_translations(ns, mode="all_verified") if ns in all_reg_set else {}
                    miss = {k: v for k, v in ed.items() if k not in bz and k not in rz}
                    if miss:
                        missing_by_ns.setdefault(ns, {}).update(miss)
                        ns_meta[ns] = {
                            "slug": rec["slug"],
                            "filename": rec["filename"],
                            "total_en": len(ed),
                            "builtin_zh": len(bz),
                            "registry_zh": len(rz),
                            "missing": len(miss),
                            "in_tier1": ns in t1_set,
                            "in_tier2": ns in all_reg_set,
                        }
                    else:
                        if ns not in already_full_ns:
                            already_full_ns.append(ns)
        except Exception:
            continue

    return {
        "scanned_jars": sum(1 for r in jar_records if r.get("ok")),
        "no_lang_mods": no_lang_mods,
        "already_full_namespaces": len(already_full_ns),
        "namespaces_with_missing": len(missing_by_ns),
        "total_missing_keys": sum(len(v) for v in missing_by_ns.values()),
        "ns_meta": ns_meta,
        "missing_by_ns": missing_by_ns,
    }


def crawl_popular_mods(
    registry_dir: str,
    cache_dir: str,
    *,
    mc_version: str = "1.20.1",
    top_n: int = 120,
    max_workers: int = 10,
) -> dict[str, Any]:
    """End-to-end crawler: fetch top N popular mods from Modrinth, download jars, and return exact missing en_us keys."""
    hits: list[dict[str, Any]] = []
    for offset in range(0, top_n, 100):
        batch_lim = min(100, top_n - offset)
        hits.extend(search_top_mods(mc_version, limit=batch_lim, offset=offset))

    jar_cache = os.path.join(cache_dir, f"popular_{mc_version}")
    records: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [
            pool.submit(
                fetch_latest_jar_for_project,
                h["project_id"],
                h["slug"],
                mc_version,
                jar_cache,
            )
            for h in hits
        ]
        for fut in concurrent.futures.as_completed(futs):
            records.append(fut.result())

    reg = VerifiedModRegistry(registry_dir)
    audit = audit_popular_jars_against_registry(records, reg)
    audit["mc_version"] = mc_version
    audit["top_requested"] = len(hits)
    return audit
