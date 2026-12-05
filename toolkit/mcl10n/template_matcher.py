"""Regex Dynamic-Variable Template Matcher & Safe Fuzzy TM Engine.

Handles dynamic mod strings whose numbers, percentages, tiers, or color-wrapped values vary
while sharing an identical verified sentence skeleton — e.g.:
  - Verified pair: "Deals 12 Fire Damage" => "造成 12 点火焰伤害"
  - New string:    "Deals 25 Fire Damage" => "造成 25 点火焰伤害" (100% deterministic slot transfer!)
  - Verified pair: "Produces 250 FE/t (+10%)" => "产生 250 FE/t（+10%）"
  - New string:    "Produces 1200 FE/t (+35%)" => "产生 1200 FE/t（+35%）"

Safety guarantees:
  - Only transfers a template when the English skeleton matches 100% verbatim AND every numeric/signed
    capture slot in the source appears unambiguously in the verified Chinese template.
  - Every transferred translation still passes `validate_translation_pair` & purity checks.
  - Also supports token-similarity fuzzy lookup (`suggest_fuzzy`) for CAT editor hints.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from .validator import validate_translation_pair

# Match signed integers, decimals, optional % suffix, e.g. +15%, -3.5, 1000, 0.25
NUM_SLOT_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?\d+(?:\.\d+)?%?)(?![A-Za-z0-9_])")
# Match Roman numerals (II..X) as standalone tokens in tier/enchant names
ROMAN_TIER_RE = re.compile(r"(?<![A-Za-z])(II|III|IV|V|VI|VII|VIII|IX|X)(?![A-Za-z])")
WORD_RE = re.compile(r"[a-z]{2,}")


def extract_skeleton(text: str) -> tuple[str, list[str]]:
    """Replace numeric/percentage tokens with positional slots `{#0}`, `{#1}` and return (skeleton, values)."""
    vals: list[str] = []

    def _sub(m: re.Match[str]) -> str:
        idx = len(vals)
        vals.append(m.group(1))
        return f"{{#{idx}}}"

    skel = NUM_SLOT_RE.sub(_sub, text)
    return skel, vals


def _build_zh_template(en_vals: list[str], zh_text: str) -> str | None:
    """Replace the exact same numeric values in zh_text with `{#0}`, `{#1}` if unambiguously matched."""
    if not en_vals:
        return None
    # Verify every value in en_vals appears with matching multiplicity in zh_text
    zh_vals = NUM_SLOT_RE.findall(zh_text)
    if Counter(en_vals) != Counter(zh_vals):
        return None

    # Map each occurrence cleanly in order (handling swapped order in Chinese syntax!)
    remaining = list(enumerate(en_vals))  # [(slot_idx, val_str), ...]

    def _sub_zh(m: re.Match[str]) -> str:
        tok = m.group(1)
        for pos, (slot_idx, v) in enumerate(remaining):
            if v == tok:
                remaining.pop(pos)
                return f"{{#{slot_idx}}}"
        return tok

    tmpl = NUM_SLOT_RE.sub(_sub_zh, zh_text)
    return tmpl if not remaining else None


class DynamicTemplateMatcher:
    """Compiles verified EN->ZH pairs into deterministic numeric-variable regex templates + fuzzy TM index."""

    def __init__(self) -> None:
        # en_skeleton -> Counter(zh_template)
        self._votes: dict[str, Counter[str]] = defaultdict(Counter)
        self.templates: dict[str, str] = {}
        # Fuzzy index: token -> list of (en_str, zh_str, token_set)
        self._fuzzy_entries: list[tuple[str, str, frozenset[str]]] = []
        self._token_index: dict[str, list[int]] = defaultdict(list)
        self._seen_fuzzy: set[str] = set()

    def add_verified_pair(self, en_text: str, zh_text: str) -> None:
        if not en_text or not zh_text or en_text.strip().lower() == zh_text.strip().lower():
            return
        skel, vals = extract_skeleton(en_text)
        if vals:
            zh_tmpl = _build_zh_template(vals, zh_text)
            if zh_tmpl is not None:
                self._votes[skel][zh_tmpl] += 1

        # Index concise phrases for fuzzy TM suggestions
        if 6 <= len(en_text) <= 120 and en_text not in self._seen_fuzzy:
            toks = frozenset(WORD_RE.findall(en_text.lower()))
            if len(toks) >= 2:
                idx = len(self._fuzzy_entries)
                self._fuzzy_entries.append((en_text, zh_text, toks))
                self._seen_fuzzy.add(en_text)
                for tok in toks:
                    if len(self._token_index[tok]) < 400:
                        self._token_index[tok].append(idx)

    def finalize(self) -> int:
        """Select unambiguous consensus templates (>=75% agreement)."""
        self.templates.clear()
        for skel, cnt in self._votes.items():
            top_tmpl, top_n = cnt.most_common(1)[0]
            if top_n / sum(cnt.values()) >= 0.75:
                self.templates[skel] = top_tmpl
        return len(self.templates)

    def match_dynamic(self, key: str, en_text: str) -> str | None:
        """Deterministically translate a dynamic variable string if its exact skeleton is verified."""
        skel, vals = extract_skeleton(en_text)
        if not vals:
            return None
        zh_tmpl = self.templates.get(skel)
        if not zh_tmpl:
            return None
        out = zh_tmpl
        for idx, v in enumerate(vals):
            out = out.replace(f"{{#{idx}}}", v)
        issues = validate_translation_pair(key, en_text, out)
        if any(i["severity"] == "error" for i in issues):
            return None
        return out

    def suggest_fuzzy(self, en_text: str, *, min_score: float = 0.65, top_k: int = 3) -> list[dict[str, Any]]:
        """Return high-similarity verified TM suggestions (for human/AI reference, never blind auto-apply)."""
        toks = frozenset(WORD_RE.findall(en_text.lower()))
        if len(toks) < 2:
            return []
        cand_ids: set[int] = set()
        for tok in toks:
            cand_ids.update(self._token_index.get(tok, ()))
        scored: list[tuple[float, str, str]] = []
        for idx in cand_ids:
            e, z, tset = self._fuzzy_entries[idx]
            inter = len(toks & tset)
            if inter == 0:
                continue
            jacc = inter / len(toks | tset)
            if jacc >= min_score:
                scored.append((jacc, e, z))
        scored.sort(key=lambda x: (-x[0], len(x[1])))
        return [{"score": round(sc, 3), "en": e, "zh_cn": z} for sc, e, z in scored[:top_k]]

    @classmethod
    def from_pairs(cls, pairs: list[tuple[str, str]]) -> "DynamicTemplateMatcher":
        m = cls()
        for en_s, zh_s in pairs:
            m.add_verified_pair(en_s, zh_s)
        m.finalize()
        return m
