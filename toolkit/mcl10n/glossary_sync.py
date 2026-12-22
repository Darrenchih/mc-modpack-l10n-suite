"""Remote / Team Glossary Synchronization Engine (glossaries/custom/*.json).

Allows teams and players to subscribe to a remote GitHub Raw JSON glossary (or local shared file),
verify its structure & SHA-256 fingerprint, detect real changes, and safely install it into
`library/glossaries/custom/` without ever overwriting core D&D 5E / Minecraft base glossaries.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request
from datetime import datetime
from typing import Any

from .registry import VerifiedModRegistry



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

def _fetch_bytes(source: str, timeout: int = 25) -> bytes:
    s = source.strip()
    if s.lower().startswith(("http://", "https://")):
        _guard_public_url(s)
        req = urllib.request.Request(s, headers={"User-Agent": "mc-modpack-l10n-toolkit/4.1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError("远程内容超过 10MB 上限")
            return data
    if s.lower().startswith("file:///"):
        s = s[8:]
    with open(s, "rb") as f:
        return f.read()


def _safe_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip()).strip("_.")
    return slug[:64] or "synced_glossary"


def sync_remote_glossary(
    registry: VerifiedModRegistry,
    source_url_or_path: str,
    *,
    alias: str = "",
) -> dict[str, Any]:
    """Fetch, validate, and install/update a remote JSON glossary into `glossaries/custom/`."""
    raw = _fetch_bytes(source_url_or_path)
    sha = hashlib.sha256(raw).hexdigest()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("术语表根对象必须是 JSON Object")

    # Accept standard glossary schema (`terms` list or `entries` dict or flat `{en: zh_cn}` map)
    terms: list[dict[str, Any]] = []
    disambig: list[dict[str, Any]] = []
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}

    if isinstance(data.get("terms"), list):
        terms = [t for t in data["terms"] if isinstance(t, dict) and t.get("en") and (t.get("zh_cn") or t.get("zh"))]
        disambig = [r for r in data.get("disambiguation_rules", []) if isinstance(r, dict) and r.get("en")]
    elif isinstance(data.get("entries"), dict):
        for k, v in data["entries"].items():
            if isinstance(v, dict) and v.get("zh_cn"):
                en_name = str(v.get("en") or k.split("||")[0])
                terms.append({"en": en_name, "zh_cn": str(v["zh_cn"]), "category": str(v.get("category", "custom")), "note": str(v.get("note", ""))})
            elif isinstance(v, str) and v.strip():
                terms.append({"en": str(k), "zh_cn": v.strip(), "category": "custom", "note": ""})
    else:
        # Flat {en: zh_cn} dict
        for k, v in data.items():
            if k in ("meta", "disambiguation_rules"):
                continue
            if isinstance(v, str) and v.strip():
                terms.append({"en": str(k), "zh_cn": v.strip(), "category": "custom", "note": ""})

    if not terms and not disambig:
        raise ValueError("远端术语表中未解析到任何有效术语条目")

    norm_terms = []
    for item in terms:
        norm_terms.append({
            "en": str(item["en"]).strip(),
            "zh_cn": str(item.get("zh_cn") or item.get("zh") or "").strip(),
            "category": str(item.get("category") or "custom").strip(),
            "note": str(item.get("note") or "").strip(),
        })

    base_name = alias.strip() or str(meta.get("name") or os.path.basename(source_url_or_path.split("?")[0])).replace(".json", "")
    slug = _safe_slug(base_name)
    custom_dir = os.path.join(registry.glossaries_dir, "custom")
    os.makedirs(custom_dir, exist_ok=True)
    out_path = os.path.join(custom_dir, f"{slug}.json")

    prev_feeds = registry.index.setdefault("glossary_feeds", {})
    unchanged = bool(prev_feeds.get(slug, {}).get("sha256") == sha and os.path.isfile(out_path))

    normalized_doc = {
        "meta": {
            "name": meta.get("name") or base_name,
            "source": source_url_or_path,
            "synced_at": datetime.now().isoformat(timespec="seconds"),
            "sha256": sha,
        },
        "disambiguation_rules": disambig,
        "terms": norm_terms,
    }
    if not unchanged:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(normalized_doc, f, ensure_ascii=False, indent=2)

    prev_feeds[slug] = {
        "name": normalized_doc["meta"]["name"],
        "source": source_url_or_path,
        "sha256": sha,
        "terms_count": len(norm_terms),
        "rules_count": len(disambig),
        "synced_at": normalized_doc["meta"]["synced_at"],
    }
    registry.save_index()

    return {
        "slug": slug,
        "path": out_path,
        "unchanged": unchanged,
        "sha256": sha,
        "terms_count": len(norm_terms),
        "rules_count": len(disambig),
    }
