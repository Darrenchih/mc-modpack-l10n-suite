"""Bulk Localization Pipelines (Batch 7+):
  - `zh_cn` bulk gap-fill -> isolated `packs/tier2_bulk_zh_cn/` (cross-ns alias + verified en_us TM + DynamicTemplateMatcher)
  - `zh_tw` 6-stage en_us-anchored Taiwan terminology localization -> isolated `packs/tier2_bulk_zh_tw/`
    (NEVER mixes into `tier1_curated` / `tier1_curated_zh_tw`; full QA gate + Mainland-term leak guard + provenance).
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from .qa_linter import CONTROL_CHAR_RE, DANGLING_SECTION_RE
from .registry import VerifiedModRegistry, has_traditional_chinese
from .template_matcher import DynamicTemplateMatcher
from .validator import DOTTED_KEY_RE, extract_patchouli_tags, validate_translation_pair
from .zh_tw import TaiwanTraditionalConverter, has_simplified_chinese


_LITERAL_UNICODE_ESC_RE = re.compile(r"\\u[0-9a-fA-F]{4}")


def _passes_strict_hygiene(key: str, text: str) -> bool:
    """Reject upstream malformed control chars, dangling § codes, key leaks, literal \\uXXXX, or unclosed Patchouli macros."""
    if CONTROL_CHAR_RE.search(text):
        return False
    if _LITERAL_UNICODE_ESC_RE.search(text):
        return False
    if DANGLING_SECTION_RE.search(text) and not (
        (str(key).endswith(".paragraph") and text.strip() == "§") or "§ 格式" in text
    ):
        return False
    if DOTTED_KEY_RE.match(str(key)) and text.strip() == str(key):
        return False
    if "$(" in text and text.count("$(") != len(extract_patchouli_tags(text)):
        return False
    return True

# Mainland-only Minecraft / IT terms that MUST NOT leak into Taiwan zh_tw bulk output
MAINLAND_MC_LEAK_RE = re.compile(
    r"(?:下界合金|潜影盒|潜影贝|生物群系|末影人|末影龙|末影珍珠|末影箱|监守者|盔甲架|刷怪笼|工作台|附魔台|酿造台|"
    r"制图台|锻造台|客户端|服务端|配置文件|数据包|模组|整合包|帧率|显存|内存|多线程|文件夹|"
    r"下界|末地|潛影盒|潛影貝|生物群系|末影人|末影龍|監守者|盔甲架|刷怪籠|工作台|附魔台|釀造台|客戶端|服務端|配置文件|數據包|模組包檔案)"
)

RESTRICTED_LICENSE_MARKERS = (
    "all-rights-reserved",
    "dsmsl",
    "nc-nd",
    "proprietary",
    "custom-license",
)


def classify_redistributable(upstream_license: str) -> tuple[bool, str]:
    """Return (redistributable, policy_tag) for provenance metadata."""
    low = (upstream_license or "unknown").lower()
    if any(m in low for m in RESTRICTED_LICENSE_MARKERS):
        return False, "LOCAL_INDEX_ONLY_RESTRICTED_UPSTREAM"
    if "cc-by-nc-sa" in low or "cfpa" in low:
        return True, "NON_COMMERCIAL_SHAREALIKE_ONLY"
    if low in ("unknown", "curseforge_local", "curseforge_resolved"):
        return False, "LOCAL_INDEX_ONLY_UNVERIFIED_LICENSE"
    return True, "OPEN_SOURCE_CLEAN_ROOM"


_PROPER_NOUN_KEY_PREFIXES = ("jukebox_song.", "item.minecraft.music_disc", "music_disc", "painting.")
_SHORT_SINGLE_WORD_RE = re.compile(r"^[A-Za-z0-9_\-']+$")


def _key_domain(key: str) -> str:
    kl = (key or "").lower()
    if kl.startswith(("block.", "item.", "tile.", "fluid.", "fluid_type.", "entity.")):
        return "entity_item_block"
    if kl.startswith(("gui.", "screen.", "config.", "text.autoconfig.", "option.", "options.", "key.", "command", "commands.")):
        return "ui_config"
    if kl.startswith(("enchantment.", "effect.", "skill.", "ability.", "spell.")):
        return "skill_magic"
    if kl.startswith(("biome.", "structure.", "dimension.", "species.")):
        return "world"
    if kl.startswith(("tag.", "itemgroup.", "creativetab.")):
        return "tag_group"
    return "other"


def _is_untranslated_passthrough(key: str, en_val: str, zh_val: str) -> bool:
    """Detect upstream zh_cn entries that accidentally left English text untranslated."""
    if key.lower().startswith(_PROPER_NOUN_KEY_PREFIXES):
        return False
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", zh_val))
    if not has_cjk:
        words_zh = re.findall(r"[A-Za-z]{2,}", zh_val)
        if len(words_zh) >= 2 or (zh_val.strip() == en_val.strip() and len(en_val.strip()) > 22):
            return True
    if zh_val.strip() != en_val.strip():
        return False
    words = re.findall(r"[A-Za-z]{2,}", en_val)
    return len(words) >= 3 or len(en_val.strip()) > 22


def build_verified_en_cn_tm(
    reg: VerifiedModRegistry,
    *,
    extra_en_cn_pairs: list[tuple[str, str]] | None = None,
    extra_en_cn_keyed: list[tuple[str, str, str]] | None = None,
) -> tuple[dict[str, str], dict[tuple[str, str], str], dict[str, str], DynamicTemplateMatcher]:
    """Build verified exact en_us->zh_cn consensus TM (global + domain-scoped), global key->zh_cn index, and DynamicTemplateMatcher."""
    en_votes: dict[str, Counter[str]] = defaultdict(Counter)
    domain_en_votes: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    key_votes: dict[str, Counter[str]] = defaultdict(Counter)

    # 1. Seed from built-in glossaries (assign domain to prevent D&D spells leaking into UI/block keys!)
    gloss = reg.load_glossaries()
    for term in gloss.terms:
        en_s = str(term.get("en", "") or "").strip()
        zh_s = str(term.get("zh", "") or term.get("zh_cn", "") or "").strip()
        cat = str(term.get("category", "") or "").lower()
        if not en_s or not zh_s or has_traditional_chinese(zh_s):
            continue
        if any(c in cat for c in ("spell", "magic", "class", "dnd", "feat", "condition")):
            domain_en_votes[("skill_magic", en_s)][zh_s] += 10
        else:
            en_votes[en_s][zh_s] += 10
            domain_en_votes[("entity_item_block", en_s)][zh_s] += 10
            domain_en_votes[("ui_config", en_s)][zh_s] += 10

    # 2. Seed from verified (key, en_us, zh_cn) or (en_us, zh_cn) pairs
    if extra_en_cn_keyed:
        for k_s, en_s, zh_s in extra_en_cn_keyed:
            en_s = en_s.strip()
            zh_s = zh_s.strip()
            if not en_s or not zh_s or len(en_s) > 160 or has_traditional_chinese(zh_s) or _is_untranslated_passthrough(k_s, en_s, zh_s):
                continue
            dom = _key_domain(k_s)
            domain_en_votes[(dom, en_s)][zh_s] += 3
            if not _SHORT_SINGLE_WORD_RE.match(en_s):
                en_votes[en_s][zh_s] += 2
    if extra_en_cn_pairs:
        for en_s, zh_s in extra_en_cn_pairs:
            en_s = en_s.strip()
            zh_s = zh_s.strip()
            if not en_s or not zh_s or len(en_s) > 160 or has_traditional_chinese(zh_s):
                continue
            if not _SHORT_SINGLE_WORD_RE.match(en_s):
                en_votes[en_s][zh_s] += 2

    # 3. Seed global exact-key index from tier1_curated + tier2_cfpa_verified
    for tier_dir, weight in ((reg.tier1_dir, 5), (reg.tier2_dir, 2)):
        if not os.path.isdir(tier_dir):
            continue
        for fn in os.listdir(tier_dir):
            if not fn.endswith(".json"):
                continue
            try:
                data = json.load(open(os.path.join(tier_dir, fn), encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            for k, v in data.items():
                if not isinstance(v, str) or not v.strip() or has_traditional_chinese(v):
                    continue
                if (
                    k.startswith(("tag.", "config.waila.", "config.jade.", "trinkets.", "curios.", "gui.", "key.categories.", "itemGroup."))
                    or k.count(".") >= 2
                ):
                    key_votes[k][v] += weight

    exact_en_tm = {en: cnt.most_common(1)[0][0] for en, cnt in en_votes.items()}
    domain_en_tm = {dk: cnt.most_common(1)[0][0] for dk, cnt in domain_en_votes.items()}
    exact_key_tm = {k: cnt.most_common(1)[0][0] for k, cnt in key_votes.items()}

    # 4. Build DynamicTemplateMatcher from verified pairs
    matcher = DynamicTemplateMatcher()
    for en_s, zh_s in exact_en_tm.items():
        if len(en_s) <= 120:
            matcher.add_verified_pair(en_s, zh_s)
    matcher.finalize()

    return exact_en_tm, domain_en_tm, exact_key_tm, matcher


def build_curated_en_tw_tm(
    reg: VerifiedModRegistry,
    *,
    extra_en_tw_pairs: list[tuple[str, str]] | None = None,
) -> dict[str, str]:
    """Build verified exact en_us->Taiwan zh_tw dictionary from tier1_curated_zh_tw & authentic Taiwan pairs."""
    votes: dict[str, Counter[str]] = defaultdict(Counter)
    if extra_en_tw_pairs:
        for en_s, tw_s in extra_en_tw_pairs:
            en_s = en_s.strip()
            tw_s = tw_s.strip()
            if (
                not en_s
                or not tw_s
                or len(en_s) > 160
                or has_simplified_chinese(tw_s)
                or MAINLAND_MC_LEAK_RE.search(tw_s)
            ):
                continue
            votes[en_s][tw_s] += 2
    return {en: cnt.most_common(1)[0][0] for en, cnt in votes.items()}


def run_zh_cn_bulk_fill(
    reg: VerifiedModRegistry,
    gaps_by_ns: dict[str, dict[str, Any]],
    *,
    exact_en_tm: dict[str, str],
    domain_en_tm: dict[tuple[str, str], str] | None = None,
    exact_key_tm: dict[str, str],
    matcher: DynamicTemplateMatcher,
    write_to_library: bool = True,
    clean_existing_bulk: bool = False,
) -> dict[str, Any]:
    """Bulk-fill missing zh_cn keys into isolated `packs/tier2_bulk_zh_cn/` without overwriting tier1/tier2."""
    t0 = time.perf_counter()
    os.makedirs(reg.tier2_bulk_cn_dir, exist_ok=True)
    domain_en_tm = domain_en_tm or {}
    tier_meta = reg.index.setdefault("tiers", {}).setdefault(
        "tier2_bulk_zh_cn",
        {"label": "批量填补简中扩展库 (Tier 2 Bulk zh_cn)", "path": "packs/tier2_bulk_zh_cn", "namespaces": {}},
    )["namespaces"]
    if clean_existing_bulk and write_to_library:
        tier_meta.clear()
        for fn in os.listdir(reg.tier2_bulk_cn_dir):
            if fn.endswith(".json"):
                os.remove(os.path.join(reg.tier2_bulk_cn_dir, fn))

    total_candidates = 0
    filled_total = 0
    qa_rejected = 0
    by_method: Counter[str] = Counter()
    ns_written = 0
    sample_pool: list[dict[str, str]] = []

    for ns, info in sorted(gaps_by_ns.items()):
        cn_missing: dict[str, str] = info.get("cn_missing") or {}
        if not cn_missing:
            continue
        # Never overwrite keys already present in user_custom / tier1_curated / tier2_cfpa_verified
        existing_higher: dict[str, str] = {}
        for d in (reg.tier2_dir, reg.tier1_dir, reg.user_dir):
            fp = os.path.join(d, f"{ns}.json")
            if os.path.isfile(fp):
                with open(fp, encoding="utf-8") as f:
                    existing_higher.update(json.load(f))
        existing_higher_ci: dict[str, str] = {ek.lower(): ev for ek, ev in existing_higher.items()}
        ns_dot = f"{ns.lower()}."
        ns_filled: dict[str, str] = {}
        ns_methods: Counter[str] = Counter()

        for k, en_val in cn_missing.items():
            if k in existing_higher:
                continue
            total_candidates += 1
            cand = None
            method = ""
            en_strip = en_val.strip()
            dom = _key_domain(k)
            is_single_word = bool(_SHORT_SINGLE_WORD_RE.match(en_strip))
            k_low = k.lower()
            k_strip_ns = k_low[len(ns_dot):] if k_low.startswith(ns_dot) else ""

            # Method 0: Same-namespace case-insensitive / stripped-ns-prefix exact key match in tier1/tier2
            if k_low in existing_higher_ci:
                cand = existing_higher_ci[k_low]
                method = "same_ns_ci_key"
            elif k_strip_ns and k_strip_ns in existing_higher_ci:
                cand = existing_higher_ci[k_strip_ns]
                method = "same_ns_prefix_key"
            # Method 1: Exact key match from tier1/tier2 (shared tags, waila, aliases)
            elif k in exact_key_tm:
                cand = exact_key_tm[k]
                method = "exact_key_tier12"
            # Method 2a: Domain-matched exact en_us consensus TM (safe even for 1-word keys!)
            elif (dom, en_strip) in domain_en_tm:
                cand = domain_en_tm[(dom, en_strip)]
                method = "domain_exact_en_tm"
            # Method 2b: Multi-word global exact en_us consensus TM (blocks ambiguous 1-word cross-domain collisions!)
            elif not is_single_word and en_strip in exact_en_tm:
                cand = exact_en_tm[en_strip]
                method = "exact_en_tm"
            # Method 3: DynamicTemplateMatcher
            else:
                dyn = matcher.match_dynamic(k, en_val)
                if dyn:
                    cand = dyn
                    method = "dynamic_template"

            if not cand or _is_untranslated_passthrough(k, en_val, cand):
                continue
            if has_traditional_chinese(cand) or not _passes_strict_hygiene(k, cand):
                qa_rejected += 1
                continue
            errs = [i for i in validate_translation_pair(k, en_val, cand) if i["severity"] == "error"]
            if errs:
                qa_rejected += 1
                continue

            ns_filled[k] = cand
            ns_methods[method] += 1
            by_method[method] += 1
            filled_total += 1
            sample_pool.append({"locale": "zh_cn", "namespace": ns, "key": k, "en_us": en_val, "output": cand, "method": method})

        if ns_filled and write_to_library:
            dst = os.path.join(reg.tier2_bulk_cn_dir, f"{ns}.json")
            existing_bulk: dict[str, str] = {}
            if os.path.isfile(dst) and not clean_existing_bulk:
                existing_bulk = json.load(open(dst, encoding="utf-8"))
            for k, v in ns_filled.items():
                existing_bulk[k] = v
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                json.dump(existing_bulk, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            lic = str(info.get("license", "unknown"))
            redist, policy = classify_redistributable(lic)
            tier_meta[ns] = {
                "keys": len(existing_bulk),
                "source": "Batch7_Bulk_zh_cn_TM_Fill_v2",
                "methods": dict(ns_methods),
                "upstream_license": lic,
                "redistributable": redist,
                "license_policy": policy,
                "status": "BULK_QA_PASS",
            }
            ns_written += 1

    if write_to_library:
        reg.save_index()

    elapsed = max(0.001, time.perf_counter() - t0)
    return {
        "elapsed_sec": round(elapsed, 3),
        "candidates_scanned": total_candidates,
        "filled_keys": filled_total,
        "remaining_unmatched": total_candidates - filled_total,
        "qa_rejected": qa_rejected,
        "namespaces_written": ns_written,
        "by_method": dict(by_method),
        "throughput_keys_per_sec": round(filled_total / elapsed, 1),
        "throughput_keys_per_hour": int(filled_total / elapsed * 3600),
        "sample_pool": sample_pool,
    }


def run_zh_tw_bulk_pipeline(
    reg: VerifiedModRegistry,
    gaps_by_ns: dict[str, dict[str, Any]],
    *,
    curated_en_tw_tm: dict[str, str],
    builtin_cn_by_ns: dict[str, dict[str, str]] | None = None,
    write_to_library: bool = True,
    clean_existing_bulk: bool = False,
) -> dict[str, Any]:
    """6-stage en_us-anchored Taiwan terminology localization pipeline -> isolated `packs/tier2_bulk_zh_tw/`."""
    t0 = time.perf_counter()
    tw_conv: TaiwanTraditionalConverter = reg.get_tw_converter()
    os.makedirs(reg.tier2_bulk_tw_dir, exist_ok=True)
    tier_meta = reg.index.setdefault("tiers", {}).setdefault(
        "tier2_bulk_zh_tw",
        {"label": "批量术语在地化台灣正體库 (Tier 2 Bulk zh_tw)", "path": "packs/tier2_bulk_zh_tw", "namespaces": {}},
    )["namespaces"]
    if clean_existing_bulk and write_to_library:
        tier_meta.clear()
        for fn in os.listdir(reg.tier2_bulk_tw_dir):
            if fn.endswith(".json"):
                os.remove(os.path.join(reg.tier2_bulk_tw_dir, fn))

    builtin_cn_by_ns = builtin_cn_by_ns or {}
    total_missing = 0
    generated_total = 0
    no_cn_ref_skipped = 0
    untranslated_en_skipped = 0
    qa_rejected = 0
    mainland_leak_rejected = 0
    by_method: Counter[str] = Counter()
    ns_written = 0
    sample_pool: list[dict[str, str]] = []

    for ns, info in sorted(gaps_by_ns.items()):
        tw_missing: dict[str, str] = info.get("tw_missing") or {}
        if not tw_missing:
            continue

        # Never touch keys already in user_custom_zh_tw or tier1_curated_zh_tw!
        existing_curated_tw: dict[str, str] = {}
        for d in (reg.tier1_tw_dir, reg.user_tw_dir):
            fp = os.path.join(d, f"{ns}.json")
            if os.path.isfile(fp):
                with open(fp, encoding="utf-8") as f:
                    existing_curated_tw.update(json.load(f))

        # Load verified zh_cn reference pool (priority: user > tier1 > tier2_cfpa > tier2_bulk_zh_cn > mod builtin zh_cn)
        cn_ref_pool = dict(builtin_cn_by_ns.get(ns, {}))
        cn_ref_pool.update(reg.load_namespace_translations(ns, mode="all_verified", target_locale="zh_cn"))

        ns_out: dict[str, str] = {}
        ns_methods: Counter[str] = Counter()

        for k, en_val in tw_missing.items():
            if k in existing_curated_tw:
                continue
            total_missing += 1
            cand = None
            method = ""
            cn_ref = cn_ref_pool.get(k, "")
            en_strip = en_val.strip()
            is_single_word = bool(_SHORT_SINGLE_WORD_RE.match(en_strip))

            # Filter out upstream zh_cn entries that accidentally left English untranslated
            if cn_ref and _is_untranslated_passthrough(k, en_val, cn_ref):
                untranslated_en_skipped += 1
                cn_ref = ""

            # Route 1: Direct authentic Taiwan zh_tw exact-EN memory (multi-word OR no cn_ref available;
            # for 1-word strings with a known cn_ref, prefer en_us+cn_ref to prevent cross-domain collisions like Warped -> 空間扭曲!)
            if en_strip in curated_en_tw_tm and (not is_single_word or not cn_ref):
                cand = curated_en_tw_tm[en_strip]
                method = "exact_en_taiwan_tm"
            # Route 2: en_us-anchored + zh_cn reference -> 6-stage Taiwan MC terminology localization + OpenCC s2twp
            elif cn_ref:
                cand = tw_conv.convert_with_en(en_val, cn_ref)
                method = f"en_guided_tw_lexicon+{tw_conv.engine_name}"
            else:
                no_cn_ref_skipped += 1
                continue

            if not cand or not cand.strip() or _is_untranslated_passthrough(k, en_val, cand):
                qa_rejected += 1
                continue
            if has_simplified_chinese(cand) or not _passes_strict_hygiene(k, cand):
                qa_rejected += 1
                continue
            if MAINLAND_MC_LEAK_RE.search(cand):
                mainland_leak_rejected += 1
                continue
            errs = [i for i in validate_translation_pair(k, en_val, cand) if i["severity"] == "error"]
            if errs:
                qa_rejected += 1
                continue

            ns_out[k] = cand
            ns_methods[method] += 1
            by_method[method] += 1
            generated_total += 1
            sample_pool.append({
                "locale": "zh_tw",
                "namespace": ns,
                "key": k,
                "en_us": en_val,
                "zh_cn_ref": cn_ref,
                "output": cand,
                "method": method,
                "pack_count": info.get("pack_count", 0),
                "license": info.get("license", "unknown"),
            })

        if ns_out and write_to_library:
            dst = os.path.join(reg.tier2_bulk_tw_dir, f"{ns}.json")
            existing_bulk: dict[str, str] = {}
            if os.path.isfile(dst) and not clean_existing_bulk:
                existing_bulk = json.load(open(dst, encoding="utf-8"))
            for k, v in ns_out.items():
                existing_bulk[k] = v
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                json.dump(existing_bulk, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            lic = str(info.get("license", "unknown"))
            redist, policy = classify_redistributable(lic)
            tier_meta[ns] = {
                "keys": len(existing_bulk),
                "source": "Batch7_Bulk_zh_tw_Terminology_Pipeline_v2",
                "engine": tw_conv.engine_name,
                "methods": dict(ns_methods),
                "upstream_license": lic,
                "redistributable": redist,
                "license_policy": policy,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "status": "BULK_QA_PASS",
            }
            ns_written += 1

    if write_to_library:
        reg.save_index()

    elapsed = max(0.001, time.perf_counter() - t0)
    return {
        "elapsed_sec": round(elapsed, 3),
        "tw_engine": tw_conv.engine_name,
        "total_missing_scanned": total_missing,
        "generated_keys": generated_total,
        "no_cn_ref_skipped": no_cn_ref_skipped,
        "untranslated_en_skipped": untranslated_en_skipped,
        "qa_rejected": qa_rejected,
        "mainland_leak_rejected": mainland_leak_rejected,
        "namespaces_written": ns_written,
        "by_method": dict(by_method),
        "throughput_keys_per_sec": round(generated_total / elapsed, 1),
        "throughput_keys_per_hour": int(generated_total / elapsed * 3600),
        "sample_pool": sample_pool,
    }
