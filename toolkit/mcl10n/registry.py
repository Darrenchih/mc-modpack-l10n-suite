"""Decoupled Verified Localization Library (mc-l10n-library) loader, validator, and AI task exporter."""

from __future__ import annotations

import json
import os
import re
import sys
import zipfile
from datetime import datetime
from typing import Any

from .cfpa import ensure_cfpa_packs, load_cfpa_corpus
from .glossary import Glossary
from .scanner import ModpackScanResult
from .template_matcher import DynamicTemplateMatcher
from .validator import validate_translation_pair
from .zh_tw import TaiwanTraditionalConverter, has_simplified_chinese


def normalize_locale(target_locale: str | None) -> str:
    loc = (target_locale or "zh_cn").strip().lower().replace("-", "_")
    return "zh_tw" if loc in ("zh_tw", "tw", "zh_hant", "hant") else "zh_cn"


if getattr(sys, "frozen", False):
    TOOLKIT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    TOOLKIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(TOOLKIT_ROOT, "toolkit.config.json")

_CANDIDATE_TRAD = (
    "體風龍劍術師靈國與無為這來時會說經過從開關點發動對將當讓給應機實變戰學裝護階級擊傷藥覺"
    "任務書頁圖鑑強雙邊裡門問間聞聽視試詞語話請謝買賣財寶幣銀鐵銅鋼礦塊樹葉實種農魚鳥獸蟲"
    "閃電鳴凍燒熾雲歲紀曆畫詩樂聲響動靜遠長寬輕壞惡醜錯勝負贏輸敵師姊後於廣廠廳戲擁擊攝擴"
    "據損換揀擇擔擬攏攔攜攤斷晝條東極構標檢權歡歸殘殺氣決沒滿漢滅熱燈營爭爾猶獨獻現環產監"
    "盡盤盧眾睜確離積稱穩窮競筆節範籌簡簽糧紅約純納紛紙細終組結絕絡統絲經綜綠維綱網羅罰罷"
    "義習翻聯職肅脅脈腦腳臉脫騰興舉舊萬蓋藍藏號虧處虛衛補製複襲見觀覽覺親計訂訊記設許訴診"
    "詢該詳誤諸諾讀變讚貝貞負貢貧貨貫責貴費賀資賦質賬賭賴賺賽贊贈趕趙越趨跡躍車軌軍軒軟較"
    "載輔輛輝輩輪轉轄辦辭迎返進違連遞適遭遮遷選遺避還邁郵鄉鄰鄭鄧醒釋針釘釣鈴銘銜銷鋒鋤錫"
    "錄錦鍵鍋鍛鎮鏡鐘鑄閉閑悶閘鬧閱閣閥隊際陸陳險隨隱隸隻雜雞難霧靜頂項順須預領頭頻顆題額"
    "顏願類顧顯飛飢飯飲飼飽飾餅養餐餘馬馴駁駐駕駛駱駭驗騎騙騷驅驕驚髮鬆鬥鬱魯鮮鯉鯨鴉鴨鴻"
    "鴿鵝鷹鹽麥麵黨齊齒龜萊聖鍛鑄陣營環節儲樣頻裝備靈魂術師劍龍體"
)


def _is_gb2312(ch: str) -> bool:
    try:
        ch.encode("gb2312")
        return True
    except UnicodeEncodeError:
        return False


STRICT_TRAD_CHARS = {c for c in _CANDIDATE_TRAD if not _is_gb2312(c)}


def has_traditional_chinese(text: str) -> bool:
    return any(c in STRICT_TRAD_CHARS for c in text)


def resolve_default_library_dir(explicit: str | None = None) -> str:
    """Resolve the active external translation library path (decoupled from toolkit code)."""
    if explicit and explicit.strip():
        return os.path.abspath(explicit.strip())
    env_p = (os.environ.get("LIBRARY_DIR", "") or os.environ.get("MCL10N_LIBRARY_DIR", "")).strip()
    if env_p:
        return os.path.abspath(env_p if os.path.isabs(env_p) else os.path.join(TOOLKIT_ROOT, env_p))
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            raw = str(cfg.get("library_path", "")).strip()
            if raw:
                return os.path.abspath(raw if os.path.isabs(raw) else os.path.join(TOOLKIT_ROOT, raw))
        except Exception:
            pass
    for cand in (
        os.path.join(TOOLKIT_ROOT, "library"),
        os.path.abspath(os.path.join(TOOLKIT_ROOT, "..", "library")),
        os.path.abspath(os.path.join(TOOLKIT_ROOT, "..", "mc-l10n-library")),
    ):
        if os.path.isdir(cand):
            return cand
    return os.path.join(TOOLKIT_ROOT, "registry")


def save_toolkit_library_path(new_library_dir: str) -> str:
    """Persist the user's selected external library path in toolkit.config.json."""
    abs_p = os.path.abspath(new_library_dir)
    cfg = {}
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
    cfg["library_path"] = abs_p
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return abs_p


class VerifiedModRegistry:
    """External, decoupled Localization Library manager (supports v3.0 standalone library & legacy v2 layout).

    Priority order (highest to lowest):
      1. `user_custom`        (packs/user_custom/       — user & user's own AI additions)
      2. `tier1_curated`      (packs/tier1_curated/     — curated & verified mods)
      3. `tier2_cfpa_verified`(packs/tier2_cfpa_verified/ — community verified CFPA mods)
    """

    def __init__(self, library_dir: str | None = None):
        self.registry_dir = resolve_default_library_dir(library_dir)
        # Support both decoupled v3.0 (`library.manifest.json` + `packs/`) and legacy v2 (`registry_index.json`)
        self.is_v3_layout = (
            os.path.isfile(os.path.join(self.registry_dir, "library.manifest.json"))
            or os.path.isdir(os.path.join(self.registry_dir, "packs"))
            or not os.path.isfile(os.path.join(self.registry_dir, "registry_index.json"))
        )
        if self.is_v3_layout:
            self.index_path = os.path.join(self.registry_dir, "library.manifest.json")
            self.user_dir = os.path.join(self.registry_dir, "packs", "user_custom")
            self.user_tw_dir = os.path.join(self.registry_dir, "packs", "user_custom_zh_tw")
            self.tier1_dir = os.path.join(self.registry_dir, "packs", "tier1_curated")
            self.tier1_tw_dir = os.path.join(self.registry_dir, "packs", "tier1_curated_zh_tw")
            self.tier2_dir = os.path.join(self.registry_dir, "packs", "tier2_cfpa_verified")
            self.tier2_bulk_cn_dir = os.path.join(self.registry_dir, "packs", "tier2_bulk_zh_cn")
            self.tier2_bulk_tw_dir = os.path.join(self.registry_dir, "packs", "tier2_bulk_zh_tw")
            self.books_dir = os.path.join(self.registry_dir, "books")
            self.glossaries_dir = os.path.join(self.registry_dir, "glossaries")
        else:
            self.index_path = os.path.join(self.registry_dir, "registry_index.json")
            self.user_dir = os.path.join(self.registry_dir, "user_custom")
            self.user_tw_dir = os.path.join(self.registry_dir, "user_custom_zh_tw")
            self.tier1_dir = os.path.join(self.registry_dir, "tier1_curated")
            self.tier1_tw_dir = os.path.join(self.registry_dir, "tier1_curated_zh_tw")
            self.tier2_dir = os.path.join(self.registry_dir, "tier2_cfpa_verified")
            self.tier2_bulk_cn_dir = os.path.join(self.registry_dir, "tier2_bulk_zh_cn")
            self.tier2_bulk_tw_dir = os.path.join(self.registry_dir, "tier2_bulk_zh_tw")
            self.books_dir = os.path.join(self.registry_dir, "verified_books")
            self.glossaries_dir = os.path.join(TOOLKIT_ROOT, "glossaries")

        self._tw_converter: TaiwanTraditionalConverter | None = None
        self.index: dict[str, Any] = self._load_index()

    def get_tw_converter(self) -> TaiwanTraditionalConverter:
        if self._tw_converter is None:
            candidates = [
                os.path.join(self.glossaries_dir, "zh_tw_taiwan_mc_overrides.json"),
                os.path.join(TOOLKIT_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json"),
            ]
            override_fp = next((p for p in candidates if os.path.isfile(p)), None)
            self._tw_converter = TaiwanTraditionalConverter(override_fp)
        return self._tw_converter

    def _load_index(self) -> dict[str, Any]:
        if os.path.isfile(self.index_path):
            try:
                with open(self.index_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data.setdefault("tiers", {}).setdefault(
                    "user_custom", {"label": "用户自定义 / 个人 AI 扩展库", "path": "packs/user_custom", "namespaces": {}}
                )
                data["tiers"].setdefault(
                    "user_custom_zh_tw", {"label": "用户自定义 / 个人 AI 繁中扩展库 (台灣正體最高优先级)", "path": "packs/user_custom_zh_tw", "namespaces": {}}
                )
                data["tiers"].setdefault(
                    "tier1_curated_zh_tw", {"label": "精校已验证台灣正體模组库 (Tier 1 zh_tw)", "path": "packs/tier1_curated_zh_tw", "namespaces": {}}
                )
                data["tiers"].setdefault(
                    "tier2_bulk_zh_cn", {"label": "批量填补简中扩展库 (Tier 2 Bulk zh_cn)", "path": "packs/tier2_bulk_zh_cn", "namespaces": {}}
                )
                data["tiers"].setdefault(
                    "tier2_bulk_zh_tw", {"label": "批量术语在地化台灣正體库 (Tier 2 Bulk zh_tw)", "path": "packs/tier2_bulk_zh_tw", "namespaces": {}}
                )
                return data
            except Exception:
                pass
        return {
            "schema_version": "3.4.0",
            "library_name": os.path.basename(self.registry_dir) or "mc-l10n-library",
            "updated_at": "",
            "priority_order": ["user_custom_zh_tw", "user_custom", "tier1_curated_zh_tw", "tier1_curated", "tier2_cfpa_verified"],
            "tiers": {
                "user_custom": {"label": "用户自定义 / 个人 AI 扩展库 (最高优先级)", "path": "packs/user_custom", "namespaces": {}},
                "user_custom_zh_tw": {"label": "用户自定义 / 个人 AI 繁中扩展库 (台灣正體最高优先级)", "path": "packs/user_custom_zh_tw", "namespaces": {}},
                "tier1_curated": {"label": "精校已验证模组库 (Tier 1)", "path": "packs/tier1_curated", "namespaces": {}},
                "tier1_curated_zh_tw": {"label": "精校已验证台灣正體模组库 (Tier 1 zh_tw)", "path": "packs/tier1_curated_zh_tw", "namespaces": {}},
                "tier2_cfpa_verified": {"label": "CFPA 社区已验证扩展库 (Tier 2)", "path": "packs/tier2_cfpa_verified", "namespaces": {}},
                "tier2_bulk_zh_cn": {"label": "批量填补简中扩展库 (Tier 2 Bulk zh_cn)", "path": "packs/tier2_bulk_zh_cn", "namespaces": {}},
                "tier2_bulk_zh_tw": {"label": "批量术语在地化台灣正體库 (Tier 2 Bulk zh_tw)", "path": "packs/tier2_bulk_zh_tw", "namespaces": {}},
            },
            "books_count": 0,
        }

    def save_index(self) -> None:
        os.makedirs(self.registry_dir, exist_ok=True)
        self.index["schema_version"] = "3.0.0"
        self.index["updated_at"] = datetime.now().isoformat(timespec="seconds")
        with open(self.index_path, "w", encoding="utf-8") as f:
            json.dump(self.index, f, ensure_ascii=False, indent=2)

    def load_glossaries(self) -> Glossary:
        """Load all built-in + user custom glossaries from the mounted library."""
        paths: list[str] = []
        if os.path.isdir(self.glossaries_dir):
            for fname in sorted(os.listdir(self.glossaries_dir)):
                if fname.endswith(".json") and fname != "zh_tw_taiwan_mc_overrides.json":
                    paths.append(os.path.join(self.glossaries_dir, fname))
            custom_g = os.path.join(self.glossaries_dir, "custom")
            if os.path.isdir(custom_g):
                for fname in sorted(os.listdir(custom_g)):
                    if fname.endswith(".json"):
                        paths.append(os.path.join(custom_g, fname))
        return Glossary.from_files(paths)

    def get_allowed_namespaces(self, mode: str = "tier1_only", *, target_locale: str = "zh_cn") -> set[str]:
        """Return allowlisted namespaces for mode:
          - 'user_only':    ONLY packs/user_custom (+ packs/user_custom_zh_tw for zh_tw)
          - 'tier1_only':   user_custom + tier1_curated (default strict allowlist)
          - 'all_verified': user_custom + tier1_curated + tier2_cfpa_verified
        """
        loc = normalize_locale(target_locale)
        tiers = self.index.get("tiers", {})
        u_set = set(tiers.get("user_custom", {}).get("namespaces", {}).keys())
        if loc == "zh_tw":
            u_set |= set(tiers.get("user_custom_zh_tw", {}).get("namespaces", {}).keys())
        if mode == "user_only":
            return u_set
        t1 = set(tiers.get("tier1_curated", {}).get("namespaces", {}).keys())
        if loc == "zh_tw":
            t1 |= set(tiers.get("tier1_curated_zh_tw", {}).get("namespaces", {}).keys())
        if mode == "tier1_only":
            return u_set | t1
        t2 = set(tiers.get("tier2_cfpa_verified", {}).get("namespaces", {}).keys())
        t2 |= set(tiers.get("tier2_bulk_zh_cn", {}).get("namespaces", {}).keys())
        if loc == "zh_tw":
            t2 |= set(tiers.get("tier2_bulk_zh_tw", {}).get("namespaces", {}).keys())
        return u_set | t1 | t2

    def load_namespace_translations(
        self,
        ns: str,
        mode: str = "tier1_only",
        *,
        target_locale: str = "zh_cn",
    ) -> dict[str, str]:
        """Load verified translations obeying priority:
          - zh_cn: user_custom > tier1_curated > tier2_cfpa_verified
          - zh_tw: user_custom_zh_tw > TaiwanTraditional(user_custom > tier1_curated > tier2_cfpa_verified)
        """
        loc = normalize_locale(target_locale)
        merged: dict[str, str] = {}
        if mode == "all_verified":
            p2b = os.path.join(self.tier2_bulk_cn_dir, f"{ns}.json")
            if os.path.isfile(p2b):
                with open(p2b, "r", encoding="utf-8") as f:
                    merged.update(json.load(f))
            p2 = os.path.join(self.tier2_dir, f"{ns}.json")
            if os.path.isfile(p2):
                with open(p2, "r", encoding="utf-8") as f:
                    merged.update(json.load(f))
        if mode in ("tier1_only", "all_verified"):
            p1 = os.path.join(self.tier1_dir, f"{ns}.json")
            if os.path.isfile(p1):
                with open(p1, "r", encoding="utf-8") as f:
                    merged.update(json.load(f))
        pu = os.path.join(self.user_dir, f"{ns}.json")
        if os.path.isfile(pu):
            with open(pu, "r", encoding="utf-8") as f:
                merged.update(json.load(f))

        if loc == "zh_tw":
            tw_conv = self.get_tw_converter()
            merged = tw_conv.convert_dict(merged)
            if mode == "all_verified":
                p2tw = os.path.join(self.tier2_bulk_tw_dir, f"{ns}.json")
                if os.path.isfile(p2tw):
                    with open(p2tw, "r", encoding="utf-8") as f:
                        merged.update(json.load(f))
            if mode in ("tier1_only", "all_verified"):
                p1tw = os.path.join(self.tier1_tw_dir, f"{ns}.json")
                if os.path.isfile(p1tw):
                    with open(p1tw, "r", encoding="utf-8") as f:
                        merged.update(json.load(f))
            ptw = os.path.join(self.user_tw_dir, f"{ns}.json")
            if os.path.isfile(ptw):
                with open(ptw, "r", encoding="utf-8") as f:
                    merged.update(json.load(f))
        return merged

    def refresh_user_custom(self) -> dict[str, Any]:
        """Scan & validate all JSON files placed in `packs/user_custom/` (zh_cn) and `packs/user_custom_zh_tw/` (zh_tw)."""
        os.makedirs(self.user_dir, exist_ok=True)
        os.makedirs(self.user_tw_dir, exist_ok=True)
        u_meta: dict[str, Any] = {}
        accepted = 0
        rejected: list[dict[str, Any]] = []
        total_keys = 0

        for fn in sorted(os.listdir(self.user_dir)):
            if not fn.endswith(".json"):
                continue
            ns = fn[:-5]
            fp = os.path.join(self.user_dir, fn)
            try:
                with open(fp, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    rejected.append({"file": fn, "error": "Root must be a JSON object"})
                    continue
                trad_keys = [k for k, v in data.items() if isinstance(v, str) and has_traditional_chinese(v)]
                valid_cnt = sum(1 for v in data.values() if isinstance(v, str) and v.strip())
                if valid_cnt == 0:
                    rejected.append({"file": fn, "error": "No non-empty string entries"})
                    continue
                if trad_keys:
                    rejected.append({"file": fn, "error": f"Contains Traditional Chinese in {len(trad_keys)} keys, e.g. {trad_keys[:5]}"})
                    continue
                u_meta[ns] = {
                    "keys": valid_cnt,
                    "source": "User_AI_Custom",
                    "status": "VERIFIED_PASS",
                }
                accepted += 1
                total_keys += valid_cnt
            except Exception as e:
                rejected.append({"file": fn, "error": str(e)})

        tw_meta: dict[str, Any] = {}
        accepted_tw = 0
        total_tw_keys = 0
        rejected_tw: list[dict[str, Any]] = []
        for fn in sorted(os.listdir(self.user_tw_dir)):
            if not fn.endswith(".json"):
                continue
            ns = fn[:-5]
            fp = os.path.join(self.user_tw_dir, fn)
            try:
                with open(fp, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    rejected_tw.append({"file": fn, "error": "Root must be a JSON object"})
                    continue
                simp_keys = [k for k, v in data.items() if isinstance(v, str) and has_simplified_chinese(v)]
                valid_cnt = sum(1 for v in data.values() if isinstance(v, str) and v.strip())
                if valid_cnt == 0:
                    rejected_tw.append({"file": fn, "error": "No non-empty string entries"})
                    continue
                if simp_keys:
                    rejected_tw.append({"file": fn, "error": f"Contains Simplified Chinese in {len(simp_keys)} keys, e.g. {simp_keys[:5]}"})
                    continue
                tw_meta[ns] = {
                    "keys": valid_cnt,
                    "source": "User_AI_Custom_ZH_TW",
                    "status": "VERIFIED_PASS",
                }
                accepted_tw += 1
                total_tw_keys += valid_cnt
            except Exception as e:
                rejected_tw.append({"file": fn, "error": str(e)})

        self.index.setdefault("tiers", {}).setdefault(
            "user_custom", {"label": "用户自定义 / 个人 AI 扩展库 (最高优先级)", "path": "packs/user_custom", "namespaces": {}}
        )["namespaces"] = u_meta
        self.index["tiers"].setdefault(
            "user_custom_zh_tw", {"label": "用户自定义 / 个人 AI 繁中扩展库 (台灣正體最高优先级)", "path": "packs/user_custom_zh_tw", "namespaces": {}}
        )["namespaces"] = tw_meta
        self.save_index()
        return {
            "accepted_namespaces": accepted,
            "total_keys": total_keys,
            "rejected": rejected,
            "accepted_tw_namespaces": accepted_tw,
            "total_tw_keys": total_tw_keys,
            "rejected_tw": rejected_tw,
        }

    def ingest_curated_dir(
        self,
        translated_dir: str,
        *,
        target_tier: str = "tier1_curated",
        source_pack: str = "Curated",
        mc_version: str = "1.20.1/1.21.1",
        license_note: str = "MIT / Curated Original",
        preserve_existing: bool = False,
        extra_books_zip: str | None = None,
    ) -> dict[str, Any]:
        """Import curated per-namespace JSON files into tier1_curated, tier1_curated_zh_tw, user_custom, or user_custom_zh_tw."""
        tier_dirs = {
            "user_custom": self.user_dir,
            "user_custom_zh_tw": self.user_tw_dir,
            "tier1_curated": self.tier1_dir,
            "tier1_curated_zh_tw": self.tier1_tw_dir,
            "tier2_bulk_zh_cn": self.tier2_bulk_cn_dir,
            "tier2_bulk_zh_tw": self.tier2_bulk_tw_dir,
        }
        dst_dir = tier_dirs.get(target_tier, self.tier1_dir)
        os.makedirs(dst_dir, exist_ok=True)
        tier_meta = self.index.setdefault("tiers", {}).setdefault(
            target_tier, {"label": target_tier, "path": f"packs/{target_tier}", "namespaces": {}}
        )["namespaces"]

        added_ns = 0
        total_keys = 0
        for fn in sorted(os.listdir(translated_dir)):
            if not fn.endswith(".json"):
                continue
            ns = fn[:-5]
            with open(os.path.join(translated_dir, fn), "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not data:
                continue
            clean = {k: v for k, v in data.items() if isinstance(v, str) and v.strip()}
            if not clean:
                continue
            dst = os.path.join(dst_dir, f"{ns}.json")
            existing: dict[str, str] = {}
            if os.path.isfile(dst):
                with open(dst, "r", encoding="utf-8") as ef:
                    existing = json.load(ef)
            if preserve_existing:
                for k, v in clean.items():
                    if k not in existing:
                        existing[k] = v
            else:
                existing.update(clean)
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                json.dump(existing, f, ensure_ascii=False, indent=2, sort_keys=True)
                f.write("\n")
            tier_meta[ns] = {
                "keys": len(existing),
                "mc_version": mc_version,
                "source": source_pack,
                "license": license_note,
                "status": "VERIFIED_PASS",
            }
            added_ns += 1
            total_keys += len(existing)

        books_saved = 0
        if extra_books_zip and os.path.isfile(extra_books_zip):
            os.makedirs(self.books_dir, exist_ok=True)
            with zipfile.ZipFile(extra_books_zip, "r") as z:
                for n in z.namelist():
                    if n.startswith("assets/") and not n.endswith("/") and "/lang/" not in n:
                        out_p = os.path.join(self.books_dir, n.replace("/", os.sep))
                        os.makedirs(os.path.dirname(out_p), exist_ok=True)
                        with open(out_p, "wb") as bf:
                            bf.write(z.read(n))
                        books_saved += 1
            total_books = sum(len(fs) for _, _, fs in os.walk(self.books_dir)) if os.path.isdir(self.books_dir) else 0
            self.index["books_count"] = total_books

        self.save_index()
        return {"tier": target_tier, "namespaces_ingested": added_ns, "total_keys": total_keys, "books_saved": books_saved}

    def upgrade_from_cfpa(
        self,
        cache_dir: str,
        *,
        mc_versions: list[str] | None = None,
        download_missing: bool = False,
    ) -> dict[str, Any]:
        """Expand Tier 2 verified library using CFPA community human-translated packs (pure Simplified Chinese)."""
        os.makedirs(self.tier2_dir, exist_ok=True)
        mc_versions = mc_versions or ["1.20.1", "1.21.1", "1.19.2"]
        pack_paths: list[str] = []
        seen_paths: set[str] = set()
        for ver in mc_versions:
            for p in ensure_cfpa_packs(cache_dir, ver, download_missing=download_missing):
                if p not in seen_paths:
                    seen_paths.add(p)
                    pack_paths.append(p)

        cfpa_lang, cfpa_assets, _ = load_cfpa_corpus(pack_paths)
        t2_meta = self.index.setdefault("tiers", {}).setdefault(
            "tier2_cfpa_verified", {"label": "CFPA 社区已验证扩展库 (Tier 2)", "path": "packs/tier2_cfpa_verified", "namespaces": {}}
        )["namespaces"]

        accepted_ns = 0
        accepted_keys = 0
        skipped_trad_keys = 0

        for ns in sorted(cfpa_lang.keys()):
            raw_dict = cfpa_lang[ns]
            clean: dict[str, str] = {}
            for k, v in raw_dict.items():
                if not isinstance(v, str) or not v.strip():
                    continue
                if has_traditional_chinese(v):
                    skipped_trad_keys += 1
                    continue
                clean[k] = v
            if not clean:
                continue
            dst = os.path.join(self.tier2_dir, f"{ns}.json")
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(clean, f, ensure_ascii=False, indent=2, sort_keys=True)
            t2_meta[ns] = {
                "keys": len(clean),
                "source": "CFPA_Community_Verified",
                "status": "VERIFIED_PASS",
            }
            accepted_ns += 1
            accepted_keys += len(clean)

        books_added = 0
        os.makedirs(self.books_dir, exist_ok=True)
        for rel_p, raw in cfpa_assets.items():
            if not rel_p.startswith("assets/"):
                continue
            out_p = os.path.join(self.books_dir, rel_p.replace("/", os.sep))
            if not os.path.exists(out_p):
                os.makedirs(os.path.dirname(out_p), exist_ok=True)
                with open(out_p, "wb") as bf:
                    bf.write(raw)
                books_added += 1

        total_books = sum(len(fs) for _, _, fs in os.walk(self.books_dir)) if os.path.isdir(self.books_dir) else 0
        self.index["books_count"] = total_books
        self.save_index()
        return {
            "tier": "tier2_cfpa_verified",
            "packs_loaded": [os.path.basename(p) for p in pack_paths],
            "namespaces_verified": accepted_ns,
            "keys_verified": accepted_keys,
            "skipped_traditional_keys": skipped_trad_keys,
            "books_added": books_added,
            "total_verified_books": total_books,
        }

    def export_ai_task_bundle(
        self,
        scan: ModpackScanResult,
        out_dir: str,
        *,
        mode: str = "all_verified",
        target_locale: str = "zh_cn",
    ) -> dict[str, Any]:
        """Export an AI-ready task bundle for any user's own AI to translate unsupported/missing mods cleanly."""
        loc = normalize_locale(target_locale)
        os.makedirs(out_dir, exist_ok=True)
        pending_dir = os.path.join(out_dir, "pending_en")
        os.makedirs(pending_dir, exist_ok=True)

        allowed = self.get_allowed_namespaces(mode=mode, target_locale=loc)
        all_missing_texts: list[str] = []
        exported_mods: list[dict[str, Any]] = []
        total_keys = 0

        for ns in sorted(scan.mod_en.keys()):
            en = dict(scan.mod_en[ns])
            if ns in scan.rp_en:
                en.update(scan.rp_en[ns])
            if loc == "zh_tw":
                builtin_target = dict(scan.mod_zh_tw.get(ns, {}))
                if ns in scan.rp_zh_tw:
                    builtin_target.update(scan.rp_zh_tw[ns])
                # In zh_tw mode (except user_only), keys that already exist in mod's built-in zh_cn
                # are automatically adapted via TaiwanTraditionalConverter; only truly missing keys need AI!
                builtin_cn = dict(scan.mod_zh.get(ns, {}))
                if ns in scan.rp_zh:
                    builtin_cn.update(scan.rp_zh[ns])
                covered_by_cn = set(builtin_cn.keys()) if mode != "user_only" else set()
            else:
                builtin_target = dict(scan.mod_zh.get(ns, {}))
                if ns in scan.rp_zh:
                    builtin_target.update(scan.rp_zh[ns])
                covered_by_cn = set()

            lib_tr = self.load_namespace_translations(ns, mode=mode, target_locale=loc) if ns in allowed else {}
            missing = {
                k: v for k, v in en.items()
                if k not in builtin_target and k not in lib_tr and k not in covered_by_cn
            }
            if not missing:
                continue
            with open(os.path.join(pending_dir, f"{ns}.json"), "w", encoding="utf-8") as f:
                json.dump(missing, f, ensure_ascii=False, indent=2, sort_keys=True)
            exported_mods.append({"namespace": ns, "missing_keys": len(missing), "jars": scan.ns_jars.get(ns, [])})
            all_missing_texts.extend(missing.values())
            total_keys += len(missing)

        glossary = self.load_glossaries()
        glossary_block = glossary.format_prompt_block(all_missing_texts, max_terms=180)
        if loc == "zh_tw":
            target_custom_dir = self.user_tw_dir
            tw_conv = self.get_tw_converter()
            if glossary_block:
                glossary_block = tw_conv.convert(glossary_block)
            prompt_md = f"""# 給你的 AI 的標準模組繁體中文（台灣正體 zh_tw）漢化任務包

本任務包由 `mc-modpack-l10n-toolkit v3.4` 自動提取，已嚴格剔除「模組已內建完整繁中 (zh_tw.json)」「獨立翻譯庫已收錄」以及「可從內建簡中自動精準轉譯為台灣正體」的詞條。

## 任務範圍
- 目標語言：**繁體中文（台灣正體 `zh_tw`）**
- 待翻譯模組數：**{len(exported_mods)}** 個（位於本目錄 `pending_en/<namespace>.json`）
- 待翻譯詞條總數：**{total_keys}** 條
- 譯文寫入目標目錄（獨立翻譯庫繁中最高優先級擴充目錄）：
  `{target_custom_dir}`
- 輸出檔案命名：保持原檔名 `<namespace>.json`（UTF-8 純繁體中文平鋪 JSON `{{key: value}}`）

## 嚴格翻譯規範（台灣正體 Minecraft 官方標準）
1. **純台灣正體繁體中文**：嚴禁殘留簡體字或陸版用語。請使用台灣 Minecraft 官方慣用詞：
   - Netherite = `獄髓`、Nether = `地獄`、The End = `終界`、Ender Dragon = `終界龍`、Enderman = `終界使者`
   - Shulker Box = `界伏盒`、Biome = `生態域`、Illager = `窳民`、Piglin = `豬布林`、Warden = `伏守者`
   - Cobblestone = `鵝卵石`、Gravel = `礫石`、Crafting Table = `工作檯`、Config = `設定`、Server = `伺服器`
2. **100% 保留佔位符與格式碼**：所有 `%s`、`%d`、`%.1f`、`%1$s`、`%%`、`{{...}}`、`§x`、`&x`、`\\n` 必須完整保留數量與類型。
3. **不漏鍵、不改鍵名**：`pending_en/<namespace>.json` 裡的每個 key 必須原樣保留。
4. **完成後啟用**：把生成的 `<namespace>.json` 放入 `{target_custom_dir}` 後，在翻譯工具點擊「校驗並重新整理翻譯庫」或執行 `python -m mcl10n refresh-library` 即可立即生效。

## 自動匹配到的領域術語與分流規則（已轉台灣正體參考）
{glossary_block or "（本次待譯模組未觸發特殊多義詞規則，請遵循標準 Minecraft 台灣正體 zh_tw 慣用語。）"}

## 待譯模組清單
""" + "\n".join(f"- `{m['namespace']}.json`（{m['missing_keys']} 條）" for m in exported_mods)
        else:
            target_custom_dir = self.user_dir
            prompt_md = f"""# 给你的 AI 的标准模组汉化任务包

本任务包由 `mc-modpack-l10n-toolkit v3.4` 自动提取，已剔除所有「模组已自带完整简中」及「独立翻译库已收录」的词条。

## 任务范围
- 目标语言：**简体中文 (`zh_cn`)**
- 待翻译模组数：**{len(exported_mods)}** 个（位于本目录 `pending_en/<namespace>.json`）
- 待翻译词条总数：**{total_keys}** 条
- 译文写入目标目录（独立翻译库的最高优先级扩展目录）：
  `{target_custom_dir}`
- 输出文件命名：保持原文件名 `<namespace>.json`（UTF-8 纯简体中文平铺 JSON `{{key: value}}`）

## 严格翻译规范
1. **纯简体中文**：严禁出现繁体字，严禁生硬机翻腔。
2. **100% 保留占位符与格式码**：所有 `%s`、`%d`、`%.1f`、`%1$s`、`%%`、`{{...}}`、`§x`、`&x`、`\\n` 必须完整保留数量和类型。
3. **不漏键、不改键名**：`pending_en/<namespace>.json` 里的每个 key 必须原样保留。
4. **完成后激活**：把生成的 `<namespace>.json` 放入 `{target_custom_dir}` 后，在翻译工具点击「校验并刷新翻译库」或运行 `python -m mcl10n refresh-library` 即可立即生效。

## 自动匹配到的领域术语与分流规则
{glossary_block or "（本次待译模组未触发特殊多义词规则，请遵循标准 Minecraft 简体中文习惯。）"}

## 待译模组清单
""" + "\n".join(f"- `{m['namespace']}.json`（{m['missing_keys']} 条）" for m in exported_mods)

        prompt_path = os.path.join(out_dir, "PROMPT_FOR_YOUR_AI.md")
        with open(prompt_path, "w", encoding="utf-8") as f:
            f.write(prompt_md)

        return {
            "out_dir": os.path.abspath(out_dir),
            "prompt_file": prompt_path,
            "target_locale": loc,
            "mods_exported": len(exported_mods),
            "total_missing_keys": total_keys,
            "target_user_custom_dir": target_custom_dir,
        }

    def match_instance_strict(
        self,
        scan: ModpackScanResult,
        *,
        mode: str = "tier1_only",
        override_builtin: bool = False,
        target_locale: str = "zh_cn",
        enable_template_match: bool = False,
    ) -> dict[str, Any]:
        """Strictly apply ONLY verified allowlisted translations to mods/keys that lack the target locale.

        In `zh_tw` mode:
          - Evaluates each mod against its OWN `lang/zh_tw.json` (NOT `zh_cn.json`!).
          - A mod with 100% built-in `zh_cn.json` but 0% `zh_tw.json` IS correctly detected as needing `zh_tw`!
          - Priority for missing `zh_tw` keys:
              1. `packs/user_custom_zh_tw/<ns>.json` (manual/AI Taiwan Traditional overrides)
              2. Library (`user_custom > tier1 > tier2`) adapted with official Taiwan MC glossary + OpenCC `s2twp`
              3. Mod's own built-in `zh_cn.json` adapted via TaiwanTraditionalConverter (except in `user_only` mode)
        """
        loc = normalize_locale(target_locale)
        tw_conv = self.get_tw_converter() if loc == "zh_tw" else None
        allowed = self.get_allowed_namespaces(mode=mode, target_locale=loc)
        matched_lang: dict[str, dict[str, str]] = {}
        matched_books: dict[str, bytes] = {}
        supported_rows: list[dict[str, Any]] = []
        already_localized_rows: list[dict[str, Any]] = []
        unsupported_rows: list[dict[str, Any]] = []

        tiers = self.index.get("tiers", {})
        utw_set = set(tiers.get("user_custom_zh_tw", {}).get("namespaces", {}).keys())
        u_set = set(tiers.get("user_custom", {}).get("namespaces", {}).keys())
        t1tw_set = set(tiers.get("tier1_curated_zh_tw", {}).get("namespaces", {}).keys())
        t1_set = set(tiers.get("tier1_curated", {}).get("namespaces", {}).keys())

        # Optional: compile dynamic numeric-variable regex templates from verified pairs in this scan
        tmpl_matcher: DynamicTemplateMatcher | None = None
        template_matched_keys = 0
        if enable_template_match:
            tmpl_matcher = DynamicTemplateMatcher()
            for ns_t, en_t in scan.mod_en.items():
                zh_t = dict(scan.mod_zh.get(ns_t, {}))
                if ns_t in allowed:
                    zh_t.update(self.load_namespace_translations(ns_t, mode=mode, target_locale="zh_cn"))
                for kt, ev in en_t.items():
                    zv = zh_t.get(kt)
                    if zv:
                        tmpl_matcher.add_verified_pair(ev, zv)
            tmpl_matcher.finalize()

        for ns in sorted(scan.mod_en.keys()):
            en = dict(scan.mod_en[ns])
            if ns in scan.rp_en:
                en.update(scan.rp_en[ns])

            builtin_cn = dict(scan.mod_zh.get(ns, {}))
            if ns in scan.rp_zh:
                builtin_cn.update(scan.rp_zh[ns])

            if loc == "zh_tw":
                builtin_target = dict(scan.mod_zh_tw.get(ns, {}))
                if ns in scan.rp_zh_tw:
                    builtin_target.update(scan.rp_zh_tw[ns])
            else:
                builtin_target = builtin_cn

            missing_in_mod = {k: v for k, v in en.items() if k not in builtin_target}

            if not override_builtin and len(missing_in_mod) == 0 and len(en) > 0:
                already_localized_rows.append({
                    "namespace": ns,
                    "jars": scan.ns_jars.get(ns, []),
                    "total_en": len(en),
                    "builtin_zh": len(builtin_target),
                })
                continue

            can_adapt_builtin_cn = (loc == "zh_tw" and mode != "user_only" and bool(builtin_cn))
            if ns in allowed or can_adapt_builtin_cn:
                reg_dict = self.load_namespace_translations(ns, mode=mode, target_locale=loc) if ns in allowed else {}
                applied: dict[str, str] = {}
                target_items = en.items() if override_builtin else missing_in_mod.items()
                adapted_from_builtin_cn = 0
                for k, src in target_items:
                    cand = reg_dict.get(k)
                    if not cand and can_adapt_builtin_cn and tw_conv is not None and k in builtin_cn:
                        cand = tw_conv.convert_with_en(src, builtin_cn[k], key=k)
                        adapted_from_builtin_cn += 1
                    if not cand and tmpl_matcher is not None:
                        dyn_cn = tmpl_matcher.match_dynamic(k, src)
                        if dyn_cn:
                            cand = tw_conv.convert_with_en(src, dyn_cn, key=k) if (loc == "zh_tw" and tw_conv is not None) else dyn_cn
                            template_matched_keys += 1
                    if not cand:
                        continue
                    issues = validate_translation_pair(k, src, cand)
                    if not any(i["severity"] == "error" for i in issues):
                        applied[k] = cand
                if applied:
                    matched_lang[ns] = applied
                covered_after = len(set(builtin_target.keys()) | set(applied.keys()))
                if loc == "zh_tw" and ns in utw_set:
                    tier_label = "用户/AI自定义繁中"
                elif ns in u_set:
                    tier_label = "用户/AI自定义" if loc == "zh_cn" else "用户/AI自定义→台湾正体"
                elif loc == "zh_tw" and ns in t1tw_set:
                    tier_label = "Tier 1 精校繁中"
                elif ns in t1_set:
                    tier_label = "Tier 1 精校" if loc == "zh_cn" else "Tier 1 精校→台湾正体"
                elif ns in allowed:
                    tier_label = "Tier 2 社区已验证" if loc == "zh_cn" else "Tier 2 社区→台湾正体"
                else:
                    tier_label = "自带简中→台湾正体补全"
                supported_rows.append({
                    "namespace": ns,
                    "tier": tier_label,
                    "jars": scan.ns_jars.get(ns, []),
                    "total_en": len(en),
                    "builtin_zh": len(builtin_target),
                    "builtin_cn": len(builtin_cn),
                    "missing_before": len(missing_in_mod),
                    "registry_applied": len(applied),
                    "adapted_from_builtin_cn": adapted_from_builtin_cn,
                    "covered_after": min(covered_after, len(en)),
                })
            else:
                unsupported_rows.append({
                    "namespace": ns,
                    "jars": scan.ns_jars.get(ns, []),
                    "total_en": len(en),
                    "builtin_zh": len(builtin_target),
                    "missing": len(missing_in_mod),
                })

        already_localized_nss = {r["namespace"] for r in already_localized_rows}
        target_book_nss = (set(scan.mod_en.keys()) & allowed) - (set() if override_builtin else already_localized_nss)
        if loc == "zh_tw":
            builtin_book_target_paths = {
                b.get("zh_tw_path", "").lower()
                for b in (scan.patchouli_books + scan.other_books)
                if b.get("has_builtin_zh_tw")
            }
        else:
            builtin_book_target_paths = {
                b.get("zh_path", "").lower()
                for b in (scan.patchouli_books + scan.other_books)
                if b.get("has_builtin_zh")
            }

        if os.path.isdir(self.books_dir):
            for r, _, fs in os.walk(self.books_dir):
                for f in fs:
                    fp = os.path.join(r, f)
                    rel = os.path.relpath(fp, self.books_dir).replace("\\", "/")
                    parts = rel.split("/")
                    if len(parts) >= 3 and parts[0] == "assets" and parts[1] in target_book_nss:
                        out_rel = re.sub(r"zh_cn", "zh_tw", rel, flags=re.IGNORECASE) if loc == "zh_tw" else rel
                        if not override_builtin and out_rel.lower() in builtin_book_target_paths:
                            continue
                        with open(fp, "rb") as bf:
                            raw = bf.read()
                        if loc == "zh_tw" and tw_conv is not None:
                            if out_rel.lower().endswith(".json"):
                                raw = tw_conv.convert_json_bytes(raw)
                            elif out_rel.lower().endswith((".txt", ".md", ".json5", ".lang")):
                                raw = tw_conv.convert(raw.decode("utf-8-sig", errors="replace")).encode("utf-8")
                        matched_books[out_rel] = raw

        return {
            "mode": mode,
            "target_locale": loc,
            "tw_engine": tw_conv.engine_name if tw_conv else "",
            "library_dir": self.registry_dir,
            "override_builtin": override_builtin,
            "registry_stats": self.summary(),
            "supported_mods_count": len(supported_rows),
            "already_localized_mods_count": len(already_localized_rows),
            "unsupported_mods_count": len(unsupported_rows),
            "total_applied_keys": sum(len(v) for v in matched_lang.values()),
            "template_matched_keys": template_matched_keys,
            "total_applied_books": len(matched_books),
            "supported_rows": supported_rows,
            "already_localized_rows": already_localized_rows,
            "unsupported_rows": sorted(unsupported_rows, key=lambda x: (-x["missing"], x["namespace"])),
            "matched_lang": matched_lang,
            "matched_books": matched_books,
        }

    def summary(self) -> dict[str, Any]:
        tiers = self.index.get("tiers", {})
        u = tiers.get("user_custom", {}).get("namespaces", {})
        utw = tiers.get("user_custom_zh_tw", {}).get("namespaces", {})
        t1 = tiers.get("tier1_curated", {}).get("namespaces", {})
        t1tw = tiers.get("tier1_curated_zh_tw", {}).get("namespaces", {})
        t2 = tiers.get("tier2_cfpa_verified", {}).get("namespaces", {})
        t2b_cn = tiers.get("tier2_bulk_zh_cn", {}).get("namespaces", {})
        t2b_tw = tiers.get("tier2_bulk_zh_tw", {}).get("namespaces", {})
        union = set(u.keys()) | set(utw.keys()) | set(t1.keys()) | set(t1tw.keys()) | set(t2.keys()) | set(t2b_cn.keys()) | set(t2b_tw.keys())
        return {
            "version": self.index.get("schema_version", "3.4.0"),
            "library_dir": self.registry_dir,
            "updated_at": self.index.get("updated_at", ""),
            "user_custom_namespaces": len(u),
            "user_custom_keys": sum(int(v.get("keys", 0)) for v in u.values()),
            "user_custom_tw_namespaces": len(utw),
            "user_custom_tw_keys": sum(int(v.get("keys", 0)) for v in utw.values()),
            "tier1_namespaces": len(t1),
            "tier1_keys": sum(int(v.get("keys", 0)) for v in t1.values()),
            "tier1_tw_namespaces": len(t1tw),
            "tier1_tw_keys": sum(int(v.get("keys", 0)) for v in t1tw.values()),
            "tier2_namespaces": len(t2),
            "tier2_keys": sum(int(v.get("keys", 0)) for v in t2.values()),
            "tier2_bulk_cn_namespaces": len(t2b_cn),
            "tier2_bulk_cn_keys": sum(int(v.get("keys", 0)) for v in t2b_cn.values()),
            "tier2_bulk_tw_namespaces": len(t2b_tw),
            "tier2_bulk_tw_keys": sum(int(v.get("keys", 0)) for v in t2b_tw.values()),
            "total_unique_namespaces": len(union),
            "verified_books": self.index.get("books_count", 0),
        }

    # --- Visual Entry Editor API (v3.3.0 -> v3.4.0 bilingual zh_cn / zh_tw) ---

    def load_namespace_for_editor(
        self,
        ns: str,
        *,
        en_reference: dict[str, str] | None = None,
        query: str = "",
        only_custom: bool = False,
        offset: int = 0,
        limit: int = 120,
        target_locale: str = "zh_cn",
    ) -> dict[str, Any]:
        """Load a namespace's entries across all tiers for the visual editor (supports zh_cn & zh_tw)."""
        loc = normalize_locale(target_locale)
        tw_conv = self.get_tw_converter() if loc == "zh_tw" else None
        en_reference = en_reference or {}
        t2: dict[str, str] = {}
        t1: dict[str, str] = {}
        uc: dict[str, str] = {}
        utw: dict[str, str] = {}

        p2 = os.path.join(self.tier2_dir, f"{ns}.json")
        if os.path.isfile(p2):
            with open(p2, "r", encoding="utf-8") as f:
                t2 = json.load(f)
        p1 = os.path.join(self.tier1_dir, f"{ns}.json")
        if os.path.isfile(p1):
            with open(p1, "r", encoding="utf-8") as f:
                t1 = json.load(f)
        pu = os.path.join(self.user_dir, f"{ns}.json")
        if os.path.isfile(pu):
            with open(pu, "r", encoding="utf-8") as f:
                uc = json.load(f)
        if loc == "zh_tw":
            ptw = os.path.join(self.user_tw_dir, f"{ns}.json")
            if os.path.isfile(ptw):
                with open(ptw, "r", encoding="utf-8") as f:
                    utw = json.load(f)

        all_keys = sorted(set(en_reference.keys()) | set(t2.keys()) | set(t1.keys()) | set(uc.keys()) | set(utw.keys()))
        q = query.strip().lower()
        rows: list[dict[str, Any]] = []

        for k in all_keys:
            if loc == "zh_tw" and tw_conv is not None:
                raw_cn = uc.get(k, t1.get(k, t2.get(k, "")))
                base_tier = "user_custom" if k in uc else ("tier1_curated" if k in t1 else ("tier2_cfpa_verified" if k in t2 else ""))
                base_zh = tw_conv.convert(raw_cn) if raw_cn else ""
                user_zh = utw.get(k, "")
                has_custom = k in utw
                effective_zh = user_zh if has_custom else base_zh
                source_tier = "user_custom_zh_tw" if has_custom else (base_tier or "en_only")
            else:
                base_zh = t1.get(k, t2.get(k, ""))
                base_tier = "tier1_curated" if k in t1 else ("tier2_cfpa_verified" if k in t2 else "")
                user_zh = uc.get(k, "")
                has_custom = k in uc
                effective_zh = user_zh if has_custom else base_zh
                source_tier = "user_custom" if has_custom else (base_tier or "en_only")
            en_val = en_reference.get(k, "")

            if only_custom and not has_custom:
                continue
            if q:
                if q not in k.lower() and q not in en_val.lower() and q not in effective_zh.lower():
                    continue
            rows.append({
                "key": k,
                "en": en_val,
                "base_zh": base_zh,
                "user_zh": user_zh,
                "effective_zh": effective_zh,
                "source_tier": source_tier,
                "has_custom": has_custom,
            })

        total_filtered = len(rows)
        page = rows[offset : offset + limit]
        return {
            "namespace": ns,
            "target_locale": loc,
            "total_all_keys": len(all_keys),
            "custom_keys_count": len(utw) if loc == "zh_tw" else len(uc),
            "filtered_count": total_filtered,
            "offset": offset,
            "limit": limit,
            "rows": page,
        }

    def save_user_custom_edits(
        self,
        ns: str,
        *,
        updates: dict[str, str] | None = None,
        resets: list[str] | None = None,
        en_reference: dict[str, str] | None = None,
        target_locale: str = "zh_cn",
    ) -> dict[str, Any]:
        """Validate and save user edits strictly into `packs/user_custom/` (zh_cn) or `packs/user_custom_zh_tw/` (zh_tw)."""
        loc = normalize_locale(target_locale)
        updates = updates or {}
        resets = resets or []
        en_reference = en_reference or {}

        target_dir = self.user_tw_dir if loc == "zh_tw" else self.user_dir
        os.makedirs(target_dir, exist_ok=True)
        pu = os.path.join(target_dir, f"{ns}.json")
        uc: dict[str, str] = {}
        if os.path.isfile(pu):
            with open(pu, "r", encoding="utf-8") as f:
                uc = json.load(f)

        rejected: list[dict[str, str]] = []
        saved_count = 0
        reset_count = 0

        for k in resets:
            if k in uc:
                del uc[k]
                reset_count += 1

        for k, val in updates.items():
            if not isinstance(val, str) or not val.strip():
                rejected.append({"key": k, "error": "译文不能为空"})
                continue
            if loc == "zh_tw":
                if has_simplified_chinese(val):
                    rejected.append({"key": k, "error": "包含简体中文专属字符，请改为纯繁体中文（台湾正体）"})
                    continue
            else:
                if has_traditional_chinese(val):
                    rejected.append({"key": k, "error": "包含繁体中文字符，请改为简体中文"})
                    continue
            if k in en_reference:
                hard = [i for i in validate_translation_pair(k, en_reference[k], val) if i["severity"] == "error"]
                if hard:
                    rejected.append({"key": k, "error": f"{hard[0]['code']}: {hard[0]['detail']}"})
                    continue
            uc[k] = val
            saved_count += 1

        if uc:
            with open(pu, "w", encoding="utf-8") as f:
                json.dump(uc, f, ensure_ascii=False, indent=2, sort_keys=True)
        elif os.path.isfile(pu):
            os.remove(pu)

        self.refresh_user_custom()
        return {
            "namespace": ns,
            "target_locale": loc,
            "saved_count": saved_count,
            "reset_count": reset_count,
            "rejected": rejected,
            "custom_total": len(uc),
        }

    def batch_replace_namespace(
        self,
        ns: str,
        find_text: str,
        replace_text: str,
        *,
        preview_only: bool = True,
        en_reference: dict[str, str] | None = None,
        target_locale: str = "zh_cn",
    ) -> dict[str, Any]:
        """Batch find-and-replace across a namespace (for IP/anime term customization) with preview & validation."""
        loc = normalize_locale(target_locale)
        if not find_text:
            raise ValueError("查找文本不能为空")
        if loc == "zh_tw":
            if has_simplified_chinese(replace_text):
                raise ValueError("替换文本包含简体中文字符，请使用纯繁体中文（台湾正体）")
        else:
            if has_traditional_chinese(replace_text):
                raise ValueError("替换文本包含繁体中文字符，请使用简体中文")

        loaded = self.load_namespace_for_editor(ns, en_reference=en_reference, offset=0, limit=100000, target_locale=loc)
        matches: list[dict[str, str]] = []
        updates: dict[str, str] = {}

        for row in loaded["rows"]:
            cur = row["effective_zh"]
            if cur and find_text in cur:
                nxt = cur.replace(find_text, replace_text)
                if nxt != cur:
                    matches.append({"key": row["key"], "before": cur, "after": nxt})
                    updates[row["key"]] = nxt

        if preview_only or not updates:
            return {
                "namespace": ns,
                "target_locale": loc,
                "preview_only": True,
                "matched_count": len(matches),
                "samples": matches[:30],
            }

        res = self.save_user_custom_edits(ns, updates=updates, en_reference=en_reference, target_locale=loc)
        return {
            "namespace": ns,
            "target_locale": loc,
            "preview_only": False,
            "matched_count": len(matches),
            "saved_count": res["saved_count"],
            "rejected": res["rejected"],
            "samples": matches[:20],
        }
