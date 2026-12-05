"""Unit tests for mc-modpack-l10n-toolkit v3.0 (Decoupled External Library + AI Extension + Composite Glossary)."""

import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CANDIDATE_LIBS = [
    os.path.abspath(os.path.join(ROOT, "..", "library")),
    os.path.abspath(os.path.join(ROOT, "..", "mc-l10n-library")),
]
LIB_ROOT = next((p for p in _CANDIDATE_LIBS if os.path.isdir(p)), _CANDIDATE_LIBS[0])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from mcl10n.ftbquests import (
    FtbTranslationMemory,
    apply_ftb_translations,
    convert_ftb_cn_to_tw,
    export_ftb_ai_task_bundle,
    parse_ftb_lang_snbt,
    scan_ftb_quests,
    serialize_ftb_lang_snbt,
)
from mcl10n.cli import main as cli_main
from mcl10n.glossary import Glossary
from mcl10n.glossary_sync import sync_remote_glossary
from mcl10n.hotfix import (
    build_hotfix_feed,
    check_hotfix_feed,
    export_hotfix_patch,
    import_hotfix_patch,
    inspect_hotfix_patch,
    install_hotfix_from_feed,
)
from mcl10n.packager import build_resource_pack
from mcl10n.qa_linter import estimate_mc_pixel_width, run_modpack_qa_lint
from mcl10n.registry import VerifiedModRegistry, has_traditional_chinese
from mcl10n.scanner import ModpackScanResult, scan_target_folder
from mcl10n.scripts_ext import (
    apply_extras_translations,
    convert_kubejs_cn_to_tw,
    export_extras_ai_bundle,
    scan_modpack_extras,
)
from mcl10n.snbt import apply_snbt_translations, extract_snbt_spans, validate_snbt_syntax
from mcl10n.template_matcher import DynamicTemplateMatcher
from mcl10n.validator import validate_translation_pair
from mcl10n.zh_tw import TaiwanTraditionalConverter, has_simplified_chinese


class TestToolkitV3(unittest.TestCase):
    def test_placeholder_validation(self):
        ok = validate_translation_pair("k", "Deals %1$s damage to %2$s (50% speed)", "对 %2$s 造成 %1$s 点伤害（50% 速度）")
        self.assertEqual([i for i in ok if i["severity"] == "error"], [])

        bad = validate_translation_pair("k", "Deals %s damage", "造成伤害")
        self.assertTrue(any(i["code"] == "PLACEHOLDER_MISMATCH" for i in bad))

    def test_patchouli_validation(self):
        src = "Read $(l:basics/intro)the intro$() and craft $(item)Sword$()."
        dst_ok = "阅读$(l:basics/intro)入门章节$()并合成$(item)剑$()。"
        self.assertEqual([i for i in validate_translation_pair("p", src, dst_ok, is_patchouli=True) if i["severity"] == "error"], [])

        dst_bad = "阅读$(l:wrong/link)入门章节$()。"
        self.assertTrue(any(i["code"] == "PATCHOULI_LINK_MISMATCH" for i in validate_translation_pair("p", src, dst_bad, is_patchouli=True)))

    def test_composite_key_polysemous_glossary(self):
        """Merged D&D + MC glossaries must preserve BOTH categories for polysemous words like Enchantment & armor."""
        g = Glossary.from_files([
            os.path.join(LIB_ROOT, "glossaries", "dnd5e_zh_cn_official.json"),
            os.path.join(LIB_ROOT, "glossaries", "minecraft_common_terms_zh_cn.json"),
        ])
        ench_hits = g.lookup("Enchantment")
        zh_set = {e["zh_cn"] for e in ench_hits}
        self.assertIn("惑控学派", zh_set)
        self.assertIn("附魔", zh_set)

        armor_hits = g.lookup("armor")
        self.assertEqual({e["zh_cn"] for e in armor_hits}, {"盔甲", "护甲"})

        # Verify polished D&D fixes are present
        self.assertEqual(g.lookup("Stout Halfling")[0]["zh_cn"], "敦实半身人")
        self.assertEqual(g.lookup("Battle Smith")[0]["zh_cn"], "战地匠师")
        self.assertEqual(g.lookup("Rock Gnome")[0]["zh_cn"], "岩石侏儒")
        self.assertEqual(g.lookup("Alchemist")[0]["zh_cn"], "炼金师")

        block = g.format_prompt_block(["This enchantment increases armor durability while smelting ore."])
        self.assertIn("一词多义严格分流规则", block)
        self.assertIn("惑控学派", block)
        self.assertIn("附魔", block)

    def test_snbt_roundtrip(self):
        sample = '''{
  id: "1234ABCD"
  title: "&6Chapter 1: Forgotten Realms"
  description: [
    "Welcome to &aFaerûn&r, adventurer!"
    "{image:otherworld:textures/banner.png width:100 height:50}"
    "Roll a \\"d20\\" for initiative."
  ]
}'''
        spans = extract_snbt_spans(sample, "test.snbt")
        self.assertEqual(len(spans), 3)
        tr = {
            spans[0].span_id: "&6第一章：被遗忘的国度",
            spans[1].span_id: "欢迎来到&a费伦&r，冒险者！",
            spans[2].span_id: '投掷一枚"d20 骰"决定先攻。',
        }
        patched = apply_snbt_translations(sample, spans, tr)
        self.assertEqual(validate_snbt_syntax(patched), [])
        self.assertIn("第一章：被遗忘的国度", patched)
        self.assertIn("{image:otherworld:textures/banner.png width:100 height:50}", patched)

    def test_build_resource_pack(self):
        with tempfile.TemporaryDirectory() as td:
            zp = os.path.join(td, "test_pack.zip")
            info = build_resource_pack(
                zp,
                lang_files={"otherworld": {"item.otherworld.dice": "二十面骰"}},
                mc_version="1.20.1",
            )
            self.assertEqual(info["namespaces"], 1)
            with zipfile.ZipFile(zp) as z:
                self.assertIn("pack.mcmeta", z.namelist())
                self.assertIn("assets/otherworld/lang/zh_cn.json", z.namelist())

    def test_decoupled_library_user_ai_priority_and_validation(self):
        """User/AI additions in external `packs/user_custom/` must override tier1 and reject Traditional Chinese."""
        with tempfile.TemporaryDirectory() as td:
            ext_lib = os.path.join(td, "my-external-lib")
            reg = VerifiedModRegistry(ext_lib)

            # Ingest Tier 1 base translation
            t1_src = os.path.join(td, "t1_src")
            os.makedirs(t1_src)
            with open(os.path.join(t1_src, "demo_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_mod.blade": "基础之刃", "item.demo_mod.ring": "基础之戒"}, f, ensure_ascii=False)
            reg.ingest_curated_dir(t1_src, target_tier="tier1_curated")

            # User's AI adds a custom override + a new mod + a bad Traditional file
            os.makedirs(reg.user_dir, exist_ok=True)
            with open(os.path.join(reg.user_dir, "demo_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_mod.blade": "用户AI自定义圣刃"}, f, ensure_ascii=False)
            with open(os.path.join(reg.user_dir, "ai_brand_new.json"), "w", encoding="utf-8") as f:
                json.dump({"item.ai_brand_new.orb": "个人AI法球"}, f, ensure_ascii=False)
            with open(os.path.join(reg.user_dir, "bad_trad.json"), "w", encoding="utf-8") as f:
                json.dump({"item.bad_trad.sword": "聖劍"}, f, ensure_ascii=False)

            ref = reg.refresh_user_custom()
            self.assertEqual(ref["accepted_namespaces"], 2)
            self.assertEqual(len(ref["rejected"]), 1)
            self.assertEqual(ref["rejected"][0]["file"], "bad_trad.json")

            fake_scan = ModpackScanResult(
                instance_dir=td,
                mod_en={
                    "demo_mod": {"item.demo_mod.blade": "Blade", "item.demo_mod.ring": "Ring"},
                    "ai_brand_new": {"item.ai_brand_new.orb": "Orb"},
                    "unlisted_mod": {"item.unlisted.x": "X"},
                },
                mod_zh={},
            )
            res = reg.match_instance_strict(fake_scan, mode="tier1_only")
            # User custom overrides blade while preserving Tier 1 ring!
            self.assertEqual(res["matched_lang"]["demo_mod"]["item.demo_mod.blade"], "用户AI自定义圣刃")
            self.assertEqual(res["matched_lang"]["demo_mod"]["item.demo_mod.ring"], "基础之戒")
            self.assertEqual(res["matched_lang"]["ai_brand_new"]["item.ai_brand_new.orb"], "个人AI法球")
            self.assertNotIn("unlisted_mod", res["matched_lang"])

            # Verify AI task export picks up ONLY unlisted_mod
            ai_task_dir = os.path.join(td, "ai_task_out")
            exp = reg.export_ai_task_bundle(fake_scan, ai_task_dir, mode="tier1_only")
            self.assertEqual(exp["mods_exported"], 1)
            self.assertTrue(os.path.isfile(exp["prompt_file"]))

    def test_targeted_folder_and_skip_already_localized(self):
        with tempfile.TemporaryDirectory() as td:
            folder = os.path.join(td, "selected_mods")
            os.makedirs(folder)
            with zipfile.ZipFile(os.path.join(folder, "alpha.jar"), "w") as z:
                z.writestr("assets/alpha/lang/en_us.json", json.dumps({"item.alpha.gem": "Alpha Gem"}))
            with zipfile.ZipFile(os.path.join(folder, "already_zh.jar"), "w") as z:
                z.writestr("assets/already_zh/lang/en_us.json", json.dumps({"item.already_zh.x": "X"}))
                z.writestr("assets/already_zh/lang/zh_cn.json", json.dumps({"item.already_zh.x": "模组自带原译"}))

            reg = VerifiedModRegistry(os.path.join(td, "ext_lib"))
            tr_dir = os.path.join(td, "curated")
            os.makedirs(tr_dir)
            with open(os.path.join(tr_dir, "alpha.json"), "w", encoding="utf-8") as f:
                json.dump({"item.alpha.gem": "阿尔法宝石"}, f, ensure_ascii=False)
            with open(os.path.join(tr_dir, "already_zh.json"), "w", encoding="utf-8") as f:
                json.dump({"item.already_zh.x": "外部覆盖"}, f, ensure_ascii=False)
            reg.ingest_curated_dir(tr_dir)

            scan = scan_target_folder(folder, recursive=False)
            res = reg.match_instance_strict(scan, mode="tier1_only")
            self.assertEqual(res["already_localized_mods_count"], 1)
            self.assertEqual(res["supported_mods_count"], 1)
            self.assertEqual(res["matched_lang"], {"alpha": {"item.alpha.gem": "阿尔法宝石"}})

    def test_traditional_chinese_detector(self):
        self.assertFalse(has_traditional_chinese("圣武士施放了火球术与魔能爆"))
        self.assertTrue(has_traditional_chinese("聖武士施放了火球術"))

    def test_universal_ftb_v21_grounding_and_tm(self):
        """Test FTB Quests v21+ lang/ scanning, Mod Item Grounding, safe zh_cn writing, and TM reuse."""
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "pack_121")
            en_dir = os.path.join(inst, "config", "ftbquests", "quests", "lang", "en_us", "chapters")
            mods_dir = os.path.join(inst, "mods")
            os.makedirs(en_dir)
            os.makedirs(mods_dir)

            # Create a mock mod jar with Holystone Sword en_us + zh_cn so grounding picks it up!
            with zipfile.ZipFile(os.path.join(mods_dir, "aether.jar"), "w") as z:
                z.writestr("assets/aether/lang/en_us.json", json.dumps({"item.aether.holystone_sword": "Holystone Sword"}))
                z.writestr("assets/aether/lang/zh_cn.json", json.dumps({"item.aether.holystone_sword": "神圣石剑"}))

            en_snbt = (
                '{\n'
                '\tquest.AAA.title: "&7Holystone Sword"\n'
                '\tquest.AAA.quest_desc: [\n'
                '\t\t"Craft a &7Holystone Sword&r to fight mobs."\n'
                '\t\t"{image:aether:textures/pic.png width:100 height:50}"\n'
                '\t]\n'
                '}\n'
            )
            with open(os.path.join(en_dir, "aether.snbt"), "w", encoding="utf-8") as f:
                f.write(en_snbt)

            reg = VerifiedModRegistry(os.path.join(td, "ext_lib"))
            sc = scan_ftb_quests(inst, reg)
            self.assertEqual(sc["layout"], "lang_v21")
            self.assertEqual(sc["missing_entries"], 2)  # image tag skipped automatically

            # Export AI bundle and confirm Mod Item Grounding injected "Holystone Sword => 神圣石剑"
            bundle_dir = os.path.join(td, "ai_ftb_task")
            exp = export_ftb_ai_task_bundle(inst, bundle_dir, reg)
            self.assertGreaterEqual(exp["grounding_items_matched"], 1)
            with open(exp["prompt_file"], encoding="utf-8") as f_p:
                prompt_txt = f_p.read()
            self.assertIn("Holystone Sword => 神圣石剑", prompt_txt)

            # Simulate AI output and apply cleanly to lang/zh_cn/chapters/aether.snbt
            tr_dir = os.path.join(bundle_dir, "translated_ftb")
            os.makedirs(tr_dir)
            with open(os.path.join(tr_dir, "chapters__aether.snbt.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "file": "chapters/aether.snbt",
                    "entries": {
                        "quest.AAA.title": "&7神圣石剑",
                        "quest.AAA.quest_desc[0]": "合成一把&7神圣石剑&r来对抗怪物。",
                    },
                }, f, ensure_ascii=False)

            ap = apply_ftb_translations(inst, tr_dir, reg, save_to_tm=True)
            self.assertEqual(ap["patched_files"], 1)
            self.assertEqual(ap["applied_entries"], 2)
            self.assertEqual(ap["syntax_errors"], [])
            self.assertEqual(ap["tm_total_entries"], 2)

            # Verify lang/zh_cn/chapters/aether.snbt preserved the image tag intact!
            zh_file = os.path.join(inst, "config", "ftbquests", "quests", "lang", "zh_cn", "chapters", "aether.snbt")
            self.assertTrue(os.path.isfile(zh_file))
            with open(zh_file, encoding="utf-8") as f_z:
                parsed_zh = parse_ftb_lang_snbt(f_z.read())
            self.assertEqual(parsed_zh["quest.AAA.title"], "&7神圣石剑")
            self.assertEqual(parsed_zh["quest.AAA.quest_desc"][1], "{image:aether:textures/pic.png width:100 height:50}")

            # Re-scan confirms 0 missing!
            sc2 = scan_ftb_quests(inst, reg)
            self.assertEqual(sc2["missing_entries"], 0)
            self.assertEqual(sc2["coverage_pct"], 100.0)

    def test_visual_editor_save_reset_and_batch_replace(self):
        """Visual editor must write ONLY to user_custom, reject Traditional/broken placeholders, support batch replace & reset."""
        with tempfile.TemporaryDirectory() as td:
            reg = VerifiedModRegistry(os.path.join(td, "ext_lib"))
            t1_src = os.path.join(td, "t1")
            os.makedirs(t1_src)
            with open(os.path.join(t1_src, "tensura_demo.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "item.tensura_demo.crystal": "魔力结晶",
                    "tooltip.tensura_demo.cost": "消耗 %s 点魔力",
                    "item.tensura_demo.slime": "史莱姆核心",
                }, f, ensure_ascii=False)
            reg.ingest_curated_dir(t1_src, target_tier="tier1_curated")
            en_ref = {
                "item.tensura_demo.crystal": "Magicule Crystal",
                "tooltip.tensura_demo.cost": "Costs %s Magicules",
                "item.tensura_demo.slime": "Slime Core",
            }

            # 1. Preview batch replace "魔力" -> "魔素"
            prev = reg.batch_replace_namespace("tensura_demo", "魔力", "魔素", preview_only=True, en_reference=en_ref)
            self.assertEqual(prev["matched_count"], 2)

            # 2. Apply batch replace -> writes ONLY to user_custom
            app = reg.batch_replace_namespace("tensura_demo", "魔力", "魔素", preview_only=False, en_reference=en_ref)
            self.assertEqual(app["saved_count"], 2)
            self.assertEqual(app["rejected"], [])

            # Confirm Tier 1 untouched while effective_zh uses user_custom "魔素"!
            loaded = reg.load_namespace_for_editor("tensura_demo", en_reference=en_ref)
            by_k = {r["key"]: r for r in loaded["rows"]}
            self.assertEqual(by_k["item.tensura_demo.crystal"]["base_zh"], "魔力结晶")
            self.assertEqual(by_k["item.tensura_demo.crystal"]["effective_zh"], "魔素结晶")
            self.assertEqual(by_k["tooltip.tensura_demo.cost"]["effective_zh"], "消耗 %s 点魔素")
            self.assertEqual(by_k["item.tensura_demo.slime"]["source_tier"], "tier1_curated")

            # 3. Reject Traditional Chinese & broken placeholder on manual save
            bad = reg.save_user_custom_edits(
                "tensura_demo",
                updates={
                    "item.tensura_demo.slime": "史萊姆核心",
                    "tooltip.tensura_demo.cost": "消耗魔素",
                },
                en_reference=en_ref,
            )
            self.assertEqual(bad["saved_count"], 0)
            self.assertEqual(len(bad["rejected"]), 2)

            # 4. Reset single key back to Tier 1 default
            rst = reg.save_user_custom_edits("tensura_demo", resets=["item.tensura_demo.crystal"])
            self.assertEqual(rst["reset_count"], 1)
            loaded2 = reg.load_namespace_for_editor("tensura_demo", en_reference=en_ref)
            by_k2 = {r["key"]: r for r in loaded2["rows"]}
            self.assertEqual(by_k2["item.tensura_demo.crystal"]["effective_zh"], "魔力结晶")
            self.assertEqual(by_k2["item.tensura_demo.crystal"]["source_tier"], "tier1_curated")

    def test_zh_tw_converter_taiwan_mc_overrides_and_shielding(self):
        """TaiwanTraditionalConverter must apply official Taiwan MC lexicon and preserve all format tokens."""
        ov = os.path.join(LIB_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json")
        conv = TaiwanTraditionalConverter(ov)
        src = "§6使用下界合金剑击败末影龙，把%1$s放入潜影盒，查看生物群系配置 {image:mc:a.png width:50}"
        out = conv.convert(src)
        self.assertIn("獄髓劍", out)
        self.assertIn("終界龍", out)
        self.assertIn("界伏盒", out)
        self.assertIn("生態域", out)
        self.assertIn("設定", out)
        self.assertIn("§6", out)
        self.assertIn("%1$s", out)
        self.assertIn("{image:mc:a.png width:50}", out)
        self.assertFalse(has_simplified_chinese(out))
        self.assertTrue(has_simplified_chinese("简体中文配置"))

    def test_zh_tw_independent_missing_detection_and_packaging(self):
        """In zh_tw mode: mod with zh_cn but NO zh_tw MUST be detected & localized; mod with built-in zh_tw MUST be skipped."""
        with tempfile.TemporaryDirectory() as td:
            folder = os.path.join(td, "mods_tw_test")
            os.makedirs(folder)
            # Mod A: has 100% zh_cn inside jar, 0% zh_tw!
            with zipfile.ZipFile(os.path.join(folder, "only_cn.jar"), "w") as z:
                z.writestr("assets/only_cn/lang/en_us.json", json.dumps({"item.only_cn.ingot": "Netherite Ingot"}))
                z.writestr("assets/only_cn/lang/zh_cn.json", json.dumps({"item.only_cn.ingot": "下界合金锭"}))
            # Mod B: has 100% zh_tw inside jar -> MUST be skipped in zh_tw mode
            with zipfile.ZipFile(os.path.join(folder, "has_tw.jar"), "w") as z:
                z.writestr("assets/has_tw/lang/en_us.json", json.dumps({"item.has_tw.gem": "Gem"}))
                z.writestr("assets/has_tw/lang/zh_tw.json", json.dumps({"item.has_tw.gem": "模組原生繁中寶石"}))
            # Mod C: only en_us, present in Tier 1 curated library
            with zipfile.ZipFile(os.path.join(folder, "curated_c.jar"), "w") as z:
                z.writestr("assets/curated_c/lang/en_us.json", json.dumps({"item.curated_c.box": "Shulker Box"}))
            # Mod D: only en_us, NOT in allowlist
            with zipfile.ZipFile(os.path.join(folder, "unknown_d.jar"), "w") as z:
                z.writestr("assets/unknown_d/lang/en_us.json", json.dumps({"item.unknown_d.x": "Mystery"}))

            lib_dir = os.path.join(td, "ext_lib")
            os.makedirs(os.path.join(lib_dir, "glossaries"), exist_ok=True)
            with open(os.path.join(LIB_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json"), encoding="utf-8") as src_f:
                with open(os.path.join(lib_dir, "glossaries", "zh_tw_taiwan_mc_overrides.json"), "w", encoding="utf-8") as dst_f:
                    dst_f.write(src_f.read())

            reg = VerifiedModRegistry(lib_dir)
            t1_src = os.path.join(td, "t1")
            os.makedirs(t1_src)
            with open(os.path.join(t1_src, "curated_c.json"), "w", encoding="utf-8") as f:
                json.dump({"item.curated_c.box": "潜影盒"}, f, ensure_ascii=False)
            reg.ingest_curated_dir(t1_src, target_tier="tier1_curated")

            scan = scan_target_folder(folder, recursive=False)
            # In zh_cn mode: only_cn is skipped (already has zh_cn), curated_c is matched
            res_cn = reg.match_instance_strict(scan, mode="tier1_only", target_locale="zh_cn")
            self.assertEqual(res_cn["already_localized_mods_count"], 1)
            self.assertNotIn("only_cn", res_cn["matched_lang"])

            # In zh_tw mode: has_tw is skipped, BOTH only_cn (adapted from builtin zh_cn!) AND curated_c are matched!
            res_tw = reg.match_instance_strict(scan, mode="tier1_only", target_locale="zh_tw")
            self.assertEqual(res_tw["already_localized_mods_count"], 1)
            self.assertNotIn("has_tw", res_tw["matched_lang"])
            self.assertEqual(res_tw["matched_lang"]["only_cn"]["item.only_cn.ingot"], "獄髓錠")
            self.assertEqual(res_tw["matched_lang"]["curated_c"]["item.curated_c.box"], "界伏盒")
            self.assertNotIn("unknown_d", res_tw["matched_lang"])
            self.assertEqual(res_tw["unsupported_mods_count"], 1)

            # Package into zh_tw resource pack and verify file paths
            zp = os.path.join(td, "tw_pack.zip")
            info = build_resource_pack(zp, lang_files=res_tw["matched_lang"], target_locale="zh_tw")
            self.assertEqual(info["target_locale"], "zh_tw")
            with zipfile.ZipFile(zp) as z:
                self.assertIn("assets/only_cn/lang/zh_tw.json", z.namelist())
                self.assertIn("assets/curated_c/lang/zh_tw.json", z.namelist())

            # Visual editor in zh_tw mode saves to user_custom_zh_tw and rejects Simplified chars
            bad_tw = reg.save_user_custom_edits("curated_c", updates={"item.curated_c.box": "简体潜影盒"}, target_locale="zh_tw")
            self.assertEqual(bad_tw["saved_count"], 0)
            self.assertEqual(len(bad_tw["rejected"]), 1)

            ok_tw = reg.save_user_custom_edits("curated_c", updates={"item.curated_c.box": "自訂界伏盒"}, target_locale="zh_tw")
            self.assertEqual(ok_tw["saved_count"], 1)
            res_tw2 = reg.match_instance_strict(scan, mode="tier1_only", target_locale="zh_tw")
            self.assertEqual(res_tw2["matched_lang"]["curated_c"]["item.curated_c.box"], "自訂界伏盒")

    def test_ftb_quests_zh_tw_cn2tw_conversion(self):
        """FTB Quests lang_v21 zh_tw scanner & one-click cn2tw converter must adapt Taiwan MC terms cleanly."""
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "pack_ftb_tw")
            en_dir = os.path.join(inst, "config", "ftbquests", "quests", "lang", "en_us", "chapters")
            cn_dir = os.path.join(inst, "config", "ftbquests", "quests", "lang", "zh_cn", "chapters")
            os.makedirs(en_dir)
            os.makedirs(cn_dir)
            with open(os.path.join(en_dir, "boss.snbt"), "w", encoding="utf-8") as f:
                f.write('{\n\tquest.1.title: "&6Slay the Ender Dragon"\n}\n')
            with open(os.path.join(cn_dir, "boss.snbt"), "w", encoding="utf-8") as f:
                f.write('{\n\tquest.1.title: "&6使用下界合金剑击败末影龙"\n}\n')

            lib_dir = os.path.join(td, "ext_lib")
            os.makedirs(os.path.join(lib_dir, "glossaries"), exist_ok=True)
            with open(os.path.join(LIB_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json"), encoding="utf-8") as sf:
                with open(os.path.join(lib_dir, "glossaries", "zh_tw_taiwan_mc_overrides.json"), "w", encoding="utf-8") as df:
                    df.write(sf.read())
            reg = VerifiedModRegistry(lib_dir)

            # Scanning in zh_tw before conversion shows 1 missing & 1 zh_cn source file
            sc_tw = scan_ftb_quests(inst, reg, target_locale="zh_tw")
            self.assertEqual(sc_tw["missing_entries"], 1)
            self.assertEqual(sc_tw["has_zh_cn_files"], 1)

            # One-click convert lang/zh_cn -> lang/zh_tw
            conv_res = convert_ftb_cn_to_tw(inst, reg)
            self.assertEqual(conv_res["converted_files"], 1)
            self.assertEqual(conv_res["syntax_errors"], [])

            tw_file = os.path.join(inst, "config", "ftbquests", "quests", "lang", "zh_tw", "chapters", "boss.snbt")
            with open(tw_file, encoding="utf-8") as f_tw:
                parsed_tw = parse_ftb_lang_snbt(f_tw.read())
            self.assertEqual(parsed_tw["quest.1.title"], "&6使用獄髓劍擊敗終界龍")

            sc_tw2 = scan_ftb_quests(inst, reg, target_locale="zh_tw")
            self.assertEqual(sc_tw2["missing_entries"], 0)
            self.assertEqual(sc_tw2["coverage_pct"], 100.0)

    def test_legacy_1122_lang_format_scan_and_package(self):
        """Scanner & packager must support MC 1.12.2/1.10.2 `.lang` files in both zh_cn and zh_tw."""
        with tempfile.TemporaryDirectory() as td:
            folder = os.path.join(td, "rlcraft_mods")
            os.makedirs(folder)
            with zipfile.ZipFile(os.path.join(folder, "legacy_demo.jar"), "w") as z:
                z.writestr("assets/legacy_demo/lang/en_us.lang", "item.dragon_blade.name=Dragon Blade\n")
            scan = scan_target_folder(folder, recursive=False)
            self.assertEqual(scan.mod_en["legacy_demo"]["item.dragon_blade.name"], "Dragon Blade")

            zp = os.path.join(td, "legacy_tw.zip")
            info = build_resource_pack(
                zp,
                lang_files={"legacy_demo": {"item.dragon_blade.name": "龍之刃"}},
                mc_version="1.12.2",
                target_locale="zh_tw",
            )
            self.assertEqual(info["namespaces"], 1)
            with zipfile.ZipFile(zp) as z:
                self.assertIn("assets/legacy_demo/lang/zh_tw.lang", z.namelist())
                meta = json.loads(z.read("pack.mcmeta").decode("utf-8"))
                self.assertEqual(meta["pack"]["pack_format"], 3)

    def test_community_hotfix_patch_export_verify_and_import(self):
        """Hotfix patches must carry SHA-256 checksums, preserve both zh_cn/zh_tw, and reject tampered archives."""
        with tempfile.TemporaryDirectory() as td:
            lib_a = VerifiedModRegistry(os.path.join(td, "lib_author"))
            lib_b = VerifiedModRegistry(os.path.join(td, "lib_player"))

            # Author edits both zh_cn and zh_tw custom overrides
            lib_a.save_user_custom_edits("tensura", updates={"item.tensura.orb": "魔素核心"}, target_locale="zh_cn")
            lib_a.save_user_custom_edits("tensura", updates={"item.tensura.orb": "魔素核心（繁體特調）"}, target_locale="zh_tw")

            patch_zip = os.path.join(td, "tensura-hotfix.mcl10n-patch.zip")
            exp = export_hotfix_patch(lib_a, patch_zip, patch_name="Tensura Fix", author="Tester")
            self.assertEqual(exp["manifest"]["stats"]["zh_cn"]["keys"], 1)
            self.assertEqual(exp["manifest"]["stats"]["zh_tw"]["keys"], 1)

            # Inspect verifies SHA-256 cleanly
            insp = inspect_hotfix_patch(patch_zip)
            self.assertTrue(insp["valid_integrity"])

            # Player imports patch into a clean library
            imp = import_hotfix_patch(lib_b, patch_zip)
            self.assertEqual(imp["imported_cn_keys"], 1)
            self.assertEqual(imp["imported_tw_keys"], 1)
            self.assertEqual(imp["rejected"], [])
            self.assertEqual(lib_b.load_namespace_translations("tensura", mode="user_only", target_locale="zh_cn")["item.tensura.orb"], "魔素核心")
            self.assertEqual(lib_b.load_namespace_translations("tensura", mode="user_only", target_locale="zh_tw")["item.tensura.orb"], "魔素核心（繁體特調）")

            # Tamper with zh_cn/tensura.json inside zip -> inspect/import MUST reject!
            bad_zip = os.path.join(td, "tampered.zip")
            with zipfile.ZipFile(patch_zip, "r") as zin, zipfile.ZipFile(bad_zip, "w") as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename == "zh_cn/tensura.json":
                        data = json.dumps({"item.tensura.orb": "被篡改的译文"}, ensure_ascii=False).encode("utf-8")
                    zout.writestr(item, data)
            self.assertFalse(inspect_hotfix_patch(bad_zip)["valid_integrity"])
            with self.assertRaises(ValueError):
                import_hotfix_patch(lib_b, bad_zip)

    def test_cloud_hotfix_feed_build_check_and_install(self):
        """Cloud hotfix_feed.json must index patches with SHA-256, detect updates, and mark up-to-date after install."""
        with tempfile.TemporaryDirectory() as td:
            lib_author = VerifiedModRegistry(os.path.join(td, "lib_a"))
            lib_client = VerifiedModRegistry(os.path.join(td, "lib_c"))
            lib_author.save_user_custom_edits("demo_ip", updates={"item.demo_ip.mana": "魔素"}, target_locale="zh_cn")

            patches_dir = os.path.join(td, "patches")
            os.makedirs(patches_dir)
            p_zip = os.path.join(patches_dir, "demo_ip.mcl10n-patch.zip")
            export_hotfix_patch(lib_author, p_zip, patch_name="Demo IP Patch", author="Admin")

            feed_path = os.path.join(td, "hotfix_feed.json")
            feed = build_hotfix_feed(patches_dir, out_feed_path=feed_path)
            self.assertEqual(len(feed["patches"]), 1)

            chk1 = check_hotfix_feed(feed_path, lib_client)
            self.assertEqual(chk1["updates_available"], 1)

            imp = install_hotfix_from_feed(lib_client, chk1["patches"][0], os.path.join(td, "cache"))
            self.assertEqual(imp["imported_cn_keys"], 1)

            chk2 = check_hotfix_feed(feed_path, lib_client)
            self.assertEqual(chk2["updates_available"], 0)
            self.assertTrue(chk2["patches"][0]["up_to_date"])

    def test_kubejs_fancymenu_extras_scan_cn2tw_and_apply(self):
        """KubeJS lang/scripts + FancyMenu engine must scan, convert zh_cn->zh_tw, and safely patch with backup."""
        with tempfile.TemporaryDirectory() as td:
            inst = os.path.join(td, "pack_extras")
            kjs_lang = os.path.join(inst, "kubejs", "assets", "kubejs", "lang")
            kjs_cli = os.path.join(inst, "kubejs", "client_scripts")
            fm_dir = os.path.join(inst, "config", "fancymenu", "customization")
            os.makedirs(kjs_lang)
            os.makedirs(kjs_cli)
            os.makedirs(fm_dir)

            with open(os.path.join(kjs_lang, "en_us.json"), "w", encoding="utf-8") as f:
                json.dump({"item.kubejs.star": "ATM Star"}, f)
            with open(os.path.join(kjs_lang, "zh_cn.json"), "w", encoding="utf-8") as f:
                json.dump({"item.kubejs.star": "下界合金之星"}, f, ensure_ascii=False)
            with open(os.path.join(kjs_cli, "tooltips.js"), "w", encoding="utf-8") as f:
                f.write("ItemEvents.tooltip(e => { e.add('minecraft:stone', Text.of('Press Shift for details')); });\n")
            with open(os.path.join(fm_dir, "title.txt"), "w", encoding="utf-8") as f:
                f.write("type = button\n  label = Play Singleplayer\n  hoverlabel = Start your adventure\n")

            sc_cn = scan_modpack_extras(inst, target_locale="zh_cn")
            self.assertEqual(sc_cn["kubejs_lang"]["missing_keys"], 0)
            self.assertEqual(sc_cn["kubejs_scripts"]["translatable_strings"], 1)
            self.assertEqual(sc_cn["fancymenu"]["missing_entries"], 2)

            # Convert KubeJS zh_cn -> zh_tw using Taiwan overrides
            lib_dir = os.path.join(td, "lib")
            os.makedirs(os.path.join(lib_dir, "glossaries"), exist_ok=True)
            with open(os.path.join(LIB_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json"), encoding="utf-8") as sf:
                with open(os.path.join(lib_dir, "glossaries", "zh_tw_taiwan_mc_overrides.json"), "w", encoding="utf-8") as df:
                    df.write(sf.read())
            reg = VerifiedModRegistry(lib_dir)
            conv = convert_kubejs_cn_to_tw(inst, reg)
            self.assertEqual(conv["converted_keys"], 1)
            with open(os.path.join(kjs_lang, "zh_tw.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["item.kubejs.star"], "獄髓之星")

            # Export & apply FancyMenu translation safely
            bundle = os.path.join(td, "extras_bundle")
            exp = export_extras_ai_bundle(inst, bundle, reg, target_locale="zh_cn")
            self.assertEqual(exp["fancymenu_missing_entries"], 2)
            tr_fm = os.path.join(bundle, "translated_fancymenu")
            os.makedirs(tr_fm)
            with open(os.path.join(tr_fm, "title.json"), "w", encoding="utf-8") as f:
                json.dump({
                    "file": "config/fancymenu/customization/title.txt",
                    "entries": {"L2": "单人游戏", "L3": "开始你的冒险"},
                }, f, ensure_ascii=False)
            ap = apply_extras_translations(inst, bundle, target_locale="zh_cn")
            self.assertEqual(ap["fancymenu_patched_lines"], 2)
            with open(os.path.join(fm_dir, "title.txt"), encoding="utf-8") as f:
                txt = f.read()
                self.assertIn("label = 单人游戏", txt)
                self.assertIn("hoverlabel = 开始你的冒险", txt)

    def test_qa_linter_overflow_and_cross_mod_conflicts(self):
        """QA linter must detect GUI width overflow, dangling § codes, and cross-mod term conflicts."""
        with tempfile.TemporaryDirectory() as td:
            reg = VerifiedModRegistry(os.path.join(td, "lib"))
            scan = ModpackScanResult(
                instance_dir=td,
                mod_en={
                    "mod_a": {
                        "item.mod_a.steel_dust": "Steel Dust",
                        "key.mod_a.open": "Open",
                    },
                    "mod_b": {
                        "item.mod_b.steel_dust": "Steel Dust",
                        "item.mod_b.bad": "Dangling",
                    },
                },
                mod_zh={
                    "mod_a": {
                        "item.mod_a.steel_dust": "钢粉",
                        "key.mod_a.open": "这是一个超级无敌长到绝对会挤出游戏按钮边框的按键名称测试文本",
                    },
                    "mod_b": {
                        "item.mod_b.steel_dust": "钢铁粉末",
                        "item.mod_b.bad": "残缺格式§",
                    },
                },
            )
            rep = run_modpack_qa_lint(scan, reg, mode="all_verified", target_locale="zh_cn")
            self.assertEqual(rep["overflow_count"], 1)
            self.assertEqual(rep["format_count"], 1)
            self.assertEqual(rep["conflict_count"], 1)
            self.assertEqual(rep["conflict_samples"][0]["en"], "Steel Dust")
            self.assertGreater(estimate_mc_pixel_width("超级长按钮"), 40)

    def test_remote_glossary_sync_and_dedup_hash(self):
        """sync_remote_glossary must parse flat/structured JSON glossaries, mount in custom/, and detect unchanged SHA-256."""
        with tempfile.TemporaryDirectory() as td:
            lib = VerifiedModRegistry(os.path.join(td, "lib"))
            remote_json = os.path.join(td, "team_anime_glossary.json")
            with open(remote_json, "w", encoding="utf-8") as f:
                json.dump({
                    "meta": {"name": "Tensura Team Glossary"},
                    "terms": [
                        {"en": "Magicule", "zh_cn": "魔素", "category": "lore", "note": "转生史莱姆官方译名"},
                        {"en": "Ultimate Skill", "zh_cn": "究极技能", "category": "skill"},
                    ],
                }, f, ensure_ascii=False)

            r1 = sync_remote_glossary(lib, remote_json)
            self.assertFalse(r1["unchanged"])
            self.assertEqual(r1["terms_count"], 2)

            # Second sync with identical file detects unchanged SHA-256
            r2 = sync_remote_glossary(lib, remote_json)
            self.assertTrue(r2["unchanged"])

            # Verify loaded glossary immediately contains the synced terms!
            g = lib.load_glossaries()
            self.assertEqual(g.lookup("Magicule")[0]["zh_cn"], "魔素")

    def test_dynamic_template_regex_matcher_and_fuzzy_tm(self):
        """DynamicTemplateMatcher must transfer verified numeric-variable patterns accurately and suggest fuzzy matches."""
        m = DynamicTemplateMatcher.from_pairs([
            ("Deals 12 Fire Damage", "造成 12 点火焰伤害"),
            ("Produces 250 FE/t (+10%)", "产生 250 FE/t（+10%）"),
            ("Requires Level 5", "需要等级 5"),
        ])
        self.assertEqual(m.match_dynamic("k1", "Deals 35 Fire Damage"), "造成 35 点火焰伤害")
        self.assertEqual(m.match_dynamic("k2", "Produces 1200 FE/t (+45%)"), "产生 1200 FE/t（+45%）")
        self.assertEqual(m.match_dynamic("k3", "Requires Level 20"), "需要等级 20")
        self.assertIsNone(m.match_dynamic("k4", "Completely Unrelated Text 99"))

        sug = m.suggest_fuzzy("Deals 18 Fire Damage Bonus", min_score=0.5)
        self.assertTrue(len(sug) >= 1)
        self.assertEqual(sug[0]["zh_cn"], "造成 12 点火焰伤害")

    def test_ci_build_pipeline_end_to_end(self):
        """CLI `ci-build` must validate library, generate BOTH zh_cn & zh_tw packs with template match, and emit QA report."""
        with tempfile.TemporaryDirectory() as td:
            lib_dir = os.path.join(td, "lib")
            os.makedirs(os.path.join(lib_dir, "glossaries"), exist_ok=True)
            with open(os.path.join(LIB_ROOT, "glossaries", "zh_tw_taiwan_mc_overrides.json"), encoding="utf-8") as sf:
                with open(os.path.join(lib_dir, "glossaries", "zh_tw_taiwan_mc_overrides.json"), "w", encoding="utf-8") as df:
                    df.write(sf.read())
            reg = VerifiedModRegistry(lib_dir)
            t1 = os.path.join(td, "t1")
            os.makedirs(t1)
            with open(os.path.join(t1, "ci_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.ci_mod.tier1": "下界合金核心（等级 1）"}, f, ensure_ascii=False)
            reg.ingest_curated_dir(t1, target_tier="tier1_curated")

            mods_dir = os.path.join(td, "modpack_mods")
            os.makedirs(mods_dir)
            with zipfile.ZipFile(os.path.join(mods_dir, "ci_mod.jar"), "w") as z:
                z.writestr("assets/ci_mod/lang/en_us.json", json.dumps({
                    "item.ci_mod.tier1": "Netherite Core (Level 1)",
                    "item.ci_mod.tier5": "Netherite Core (Level 5)",
                }))

            out_dir = os.path.join(td, "ci_out")
            rc = cli_main(["--library", lib_dir, "ci-build", mods_dir, "--out-dir", out_dir, "--mode", "tier1_only", "--template-match"])
            self.assertEqual(rc, 0)
            rep_p = os.path.join(out_dir, "ci_l10n_report.json")
            self.assertTrue(os.path.isfile(rep_p))
            with open(rep_p, encoding="utf-8") as f:
                rep = json.load(f)
            # Both keys covered (tier1 exact + tier5 via dynamic regex template match!) in BOTH zh_cn & zh_tw!
            self.assertEqual(rep["outputs"]["zh_cn"]["lang_keys"], 2)
            self.assertEqual(rep["outputs"]["zh_cn"]["template_matched_keys"], 1)
            self.assertEqual(rep["outputs"]["zh_tw"]["lang_keys"], 2)
            with zipfile.ZipFile(rep["outputs"]["zh_tw"]["zip"]) as z:
                tw_d = json.loads(z.read("assets/ci_mod/lang/zh_tw.json").decode("utf-8"))
                self.assertEqual(tw_d["item.ci_mod.tier5"], "獄髓核心（等級 5）")


if __name__ == "__main__":
    unittest.main()
