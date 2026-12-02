"""Domain glossary loader, composite-key (en+category) disambiguation engine, and compliance auditor."""

from __future__ import annotations

import json
import os
import re
from typing import Any


class Glossary:
    """Multi-table official/curated terminology glossary supporting:
      - Composite keys (`en||category`) so polysemous words (e.g. Enchantment, armor, smelting, power)
        are never flattened or literally machine-translated.
      - Explicit `no_literal_mtl` context-disambiguation rules.
      - Explicit `forbidden` / `avoid` compliance auditing.
      - Explicit `pending_confirmation` tracking.
    """

    def __init__(self, data: dict[str, Any]):
        self.meta = data.get("meta", {})
        self.terms: list[dict[str, Any]] = list(data.get("terms", []))
        self.disambiguation_rules: list[dict[str, Any]] = list(data.get("disambiguation_rules", []))
        self._compiled: list[tuple[re.Pattern[str], dict[str, Any]]] = []
        self._by_en_lower: dict[str, list[dict[str, Any]]] = {}
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._compiled.clear()
        self._by_en_lower.clear()
        for entry in self.terms:
            en = str(entry.get("en", "")).strip()
            if not en:
                continue
            pat = re.compile(r"(?<![A-Za-z])" + re.escape(en) + r"(?![A-Za-z])", re.IGNORECASE)
            self._compiled.append((pat, entry))
            self._by_en_lower.setdefault(en.lower(), []).append(entry)

    @classmethod
    def from_file(cls, path: str) -> "Glossary":
        with open(path, "r", encoding="utf-8") as f:
            return cls(json.load(f))

    @classmethod
    def from_files(cls, paths: list[str]) -> "Glossary":
        """Load and merge multiple glossaries without losing polysemous `en||category` entries."""
        merged_terms: list[dict[str, Any]] = []
        merged_disambig: list[dict[str, Any]] = []
        seen_composite: set[str] = set()
        seen_disambig: set[str] = set()
        metas: list[dict[str, Any]] = []

        for p in paths:
            if not p or not os.path.isfile(p):
                continue
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            metas.append(data.get("meta", {}))
            for rule in data.get("disambiguation_rules", []):
                rk = str(rule.get("en", "")).lower()
                if rk and rk not in seen_disambig:
                    seen_disambig.add(rk)
                    merged_disambig.append(rule)
            for entry in data.get("terms", []):
                en = str(entry.get("en", "")).strip()
                cat = str(entry.get("category", "")).strip()
                ck = f"{en.lower()}||{cat.lower()}"
                if ck not in seen_composite:
                    seen_composite.add(ck)
                    merged_terms.append(entry)

        return cls({
            "meta": {"name": "Merged Glossaries", "sources": [m.get("name", "") for m in metas]},
            "disambiguation_rules": merged_disambig,
            "terms": merged_terms,
        })

    def lookup(self, en: str, category: str | None = None) -> list[dict[str, Any]]:
        """Look up by English word, optionally filtered by category (`en+category` composite key)."""
        hits = self._by_en_lower.get(en.strip().lower(), [])
        if category is None:
            return hits
        cat_l = category.strip().lower()
        return [h for h in hits if str(h.get("category", "")).strip().lower() == cat_l]

    def find_matching_terms(self, texts: list[str], max_terms: int = 160) -> list[dict[str, Any]]:
        """Find all glossary entries (preserving ALL polysemous categories!) appearing in texts."""
        blob = "\n".join(texts)
        matched: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for pat, entry in self._compiled:
            ck = f"{entry['en'].lower()}||{str(entry.get('category', '')).lower()}"
            if ck in seen_keys:
                continue
            if pat.search(blob):
                seen_keys.add(ck)
                matched.append(entry)
                if len(matched) >= max_terms:
                    break
        return matched

    def format_prompt_block(self, texts: list[str], max_terms: int = 160) -> str:
        """Render matched terms + polysemous context-disambiguation rules for translators."""
        matches = self.find_matching_terms(texts, max_terms=max_terms)
        lines: list[str] = []

        if self.disambiguation_rules:
            blob = "\n".join(texts).lower()
            hit_rules = []
            for r in self.disambiguation_rules:
                tokens = [t.strip() for t in re.split(r"[/,]", r["en"]) if t.strip()]
                if any(re.search(r"(?<![a-z])" + re.escape(t.lower()) + r"(?![a-z])", blob) for t in tokens):
                    hit_rules.append(r)
            if hit_rules:
                lines.append("【一词多义严格分流规则（禁止机翻直翻，必须按语境择译）】")
                for r in hit_rules:
                    lines.append(f"- {r['en']}：{r['context_mapping']}")
                lines.append("")

        if matches:
            lines.append("【必须严格遵守的官方/精校简体中文术语表（按 英文+类别 区分）】")
            for m in matches:
                zh = m["zh_cn"]
                cat = m.get("category", "")
                avoid = m.get("avoid", [])
                no_mtl = m.get("no_literal_mtl", False)
                status = m.get("status", "confirmed")
                tags = []
                if cat:
                    tags.append(f"类别:{cat}")
                if no_mtl:
                    tags.append("按语境分流/禁直翻")
                if avoid:
                    tags.append(f"禁止替用:{'/'.join(avoid)}")
                if status == "pending_confirmation":
                    tags.append("暂沿用原译/待确认")
                suffix = f"（{'；'.join(tags)}）" if tags else ""
                lines.append(f"- {m['en']} => {zh}{suffix}")

        return "\n".join(lines)

    def audit_translations(
        self,
        en_dict: dict[str, str],
        zh_dict: dict[str, str],
    ) -> list[dict[str, Any]]:
        """Audit translations for forbidden/non-standard variants while respecting polysemous terms."""
        findings: list[dict[str, Any]] = []
        for k, src in en_dict.items():
            dst = zh_dict.get(k)
            if not isinstance(dst, str) or not dst.strip():
                continue
            for pat, entry in self._compiled:
                avoids = entry.get("avoid", [])
                if not avoids:
                    continue
                if pat.search(src):
                    # If this English word has multiple valid meanings across categories, check if ANY valid meaning is present
                    valid_zh_list = [e["zh_cn"] for e in self._by_en_lower.get(entry["en"].lower(), [])]
                    if any(vzh in dst for vzh in valid_zh_list):
                        continue
                    for bad in avoids:
                        if bad in dst:
                            findings.append({
                                "key": k,
                                "term_en": entry["en"],
                                "category": entry.get("category", ""),
                                "expected": entry["zh_cn"],
                                "found_avoid": bad,
                                "src": src,
                                "dst": dst,
                            })
        return findings
