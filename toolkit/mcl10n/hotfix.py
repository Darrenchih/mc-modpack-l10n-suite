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
import urllib.request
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


# --- Cloud Hotfix Subscription Feed (hotfix_feed.json) ---

def build_hotfix_feed(
    patches_dir: str,
    *,
    base_url: str = "",
    out_feed_path: str | None = None,
    channel_name: str = "MCL10N Community Hotfix Feed",
) -> dict[str, Any]:
    """Generate a lightweight `hotfix_feed.json` index from a directory of `.mcl10n-patch.zip` files."""
    if not os.path.isdir(patches_dir):
        raise FileNotFoundError(f"补丁目录不存在: {patches_dir}")

    entries: list[dict[str, Any]] = []
    base = base_url.rstrip("/")
    for fn in sorted(os.listdir(patches_dir)):
        if not fn.lower().endswith(".zip"):
            continue
        fp = os.path.join(patches_dir, fn)
        try:
            insp = inspect_hotfix_patch(fp)
            if not insp["valid_integrity"]:
                continue
        except Exception:
            continue
        with open(fp, "rb") as f:
            zip_sha = _sha256_bytes(f.read())
        mf = insp["manifest"]
        patch_id = fn[:-4].replace(".mcl10n-patch", "")
        entries.append({
            "id": patch_id,
            "filename": fn,
            "patch_name": mf.get("patch_name", patch_id),
            "author": mf.get("author", ""),
            "description": mf.get("description", ""),
            "created_at": mf.get("created_at", ""),
            "size_bytes": os.path.getsize(fp),
            "zip_sha256": zip_sha,
            "stats": mf.get("stats", {}),
            "download_url": f"{base}/{fn}" if base else os.path.abspath(fp),
        })

    feed = {
        "schema_version": "1.0.0",
        "channel_name": channel_name,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "patches": entries,
    }
    if out_feed_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_feed_path)), exist_ok=True)
        with open(out_feed_path, "w", encoding="utf-8") as f:
            json.dump(feed, f, ensure_ascii=False, indent=2)
    return feed



def _guard_public_url(url: str) -> None:
    """SSRF guard (issue #9): refuse URLs resolving to private/loopback/link-local IPs."""
    import ipaddress, socket
    from urllib.parse import urlparse
    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as e:
        raise ValueError(f"无法解析主机: {host}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"拒绝访问内网/保留地址: {host}")

def _read_url_or_file(source: str, timeout: int = 25) -> bytes:
    src = source.strip()
    if src.lower().startswith(("http://", "https://")):
        _guard_public_url(src)
        req = urllib.request.Request(src, headers={"User-Agent": "mc-modpack-l10n-toolkit/4.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError("远程内容超过 10MB 上限")
            return data
    if src.lower().startswith("file:///"):
        src = src[8:]
    with open(src, "rb") as f:
        return f.read()


def check_hotfix_feed(feed_source: str, registry: VerifiedModRegistry) -> dict[str, Any]:
    """Fetch a remote or local `hotfix_feed.json` and diff against installed patches in library.manifest.json."""
    raw = _read_url_or_file(feed_source)
    feed = json.loads(raw.decode("utf-8-sig"))
    installed = registry.index.get("installed_patches", {})
    patches_out: list[dict[str, Any]] = []
    updates_available = 0

    for item in feed.get("patches", []):
        pid = str(item.get("id", ""))
        sha = str(item.get("zip_sha256", ""))
        inst_rec = installed.get(pid, {})
        is_up_to_date = bool(inst_rec and inst_rec.get("zip_sha256") == sha)
        if not is_up_to_date:
            updates_available += 1
        patches_out.append({
            **item,
            "installed": bool(inst_rec),
            "up_to_date": is_up_to_date,
        })

    return {
        "channel_name": feed.get("channel_name", ""),
        "updated_at": feed.get("updated_at", ""),
        "feed_source": feed_source,
        "total_patches": len(patches_out),
        "updates_available": updates_available,
        "patches": patches_out,
    }


def install_hotfix_from_feed(
    registry: VerifiedModRegistry,
    feed_entry: dict[str, Any],
    cache_dir: str,
) -> dict[str, Any]:
    """Download a patch zip from a feed entry, verify outer + inner SHA-256, import, and record version."""
    dl_url = str(feed_entry.get("download_url", "")).strip()
    expected_sha = str(feed_entry.get("zip_sha256", "")).strip().lower()
    if not dl_url:
        raise ValueError("订阅源条目缺少 download_url")

    raw = _read_url_or_file(dl_url, timeout=45)
    actual_sha = _sha256_bytes(raw).lower()
    if expected_sha and actual_sha != expected_sha:
        raise ValueError(f"云端热修补丁外层 SHA-256 校验失败: expected={expected_sha[:12]} actual={actual_sha[:12]}")

    os.makedirs(cache_dir, exist_ok=True)
    fn = os.path.basename(str(feed_entry.get("filename") or "hotfix.mcl10n-patch.zip"))
    local_zip = os.path.join(cache_dir, fn)
    with open(local_zip, "wb") as f:
        f.write(raw)

    imp = import_hotfix_patch(registry, local_zip, overwrite_existing=True)
    pid = str(feed_entry.get("id") or fn[:-4])
    registry.index.setdefault("installed_patches", {})[pid] = {
        "patch_name": imp["patch_name"],
        "zip_sha256": actual_sha,
        "installed_at": datetime.now().isoformat(timespec="seconds"),
    }
    registry.save_index()
    return {**imp, "patch_id": pid, "zip_sha256": actual_sha, "cached_zip": local_zip}
