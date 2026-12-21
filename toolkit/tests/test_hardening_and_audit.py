"""Tests for blind-spot scanning (Jar-in-Jar, Paxi/OpenLoader, Datapack, GuideME, PonderJS), hardened validator, auto-wrap, and full-scope audit."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from mcl10n.full_audit import audit_modpack_full
from mcl10n.launchers import LAUNCHER_GUIDES, ONE_CLICK_JOBS, detect_installed_launchers, one_click_localize_instance
from mcl10n.qa_linter import estimate_mc_pixel_width, run_modpack_qa_lint, wrap_mc_text_lines
from mcl10n.registry import VerifiedModRegistry
from mcl10n.scanner import scan_target_folder
from mcl10n.scripts_ext import scan_modpack_extras
from mcl10n.validator import validate_translation_pair


class TestHardeningAndAudit(unittest.TestCase):
    def test_jar_in_jar_paxi_openloader_datapack_guideme_and_ponder(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mcl10n-blindspot-") as td:
            # 1. Mod jar with nested Jar-in-Jar (META-INF/jarjar/embedded.jar) + GuideME .md + data/ Patchouli + hardcoded Advancement
            mods_dir = os.path.join(td, "mods")
            os.makedirs(mods_dir)
            inner_buf = io.BytesIO()
            with zipfile.ZipFile(inner_buf, "w") as iz:
                iz.writestr(
                    "assets/ars_nouveau/lang/en_us.json",
                    json.dumps({"ars_nouveau.adopter": "Adopted by %s"}),
                )

            outer_jar = os.path.join(mods_dir, "parent_mod.jar")
            with zipfile.ZipFile(outer_jar, "w") as oz:
                oz.writestr("META-INF/jarjar/ars_embedded.jar", inner_buf.getvalue())
                oz.writestr("assets/ae2/ae2guide/index.md", "# Applied Energistics Guide")
                oz.writestr("data/custommod/patchouli_books/guide/en_us/entries/intro.json", json.dumps({"name": "Intro"}))
                oz.writestr(
                    "data/custommod/advancements/story/first.json",
                    json.dumps({
                        "display": {
                            "title": {"text": "First Hardcoded Quest"},
                            "description": {"text": "Craft a wooden gear"},
                        }
                    }),
                )

            # 2. Paxi auto-loaded resourcepack + OpenLoader datapack (Heracles quest)
            paxi_rp = os.path.join(td, "config", "paxi", "resourcepacks", "pack_overrides", "assets", "paxi_mod", "lang")
            os.makedirs(paxi_rp)
            with open(os.path.join(paxi_rp, "en_us.json"), "w", encoding="utf-8") as f:
                json.dump({"item.paxi_mod.relic": "Ancient Relic"}, f)

            ol_dp = os.path.join(td, "config", "openloader", "data", "custom_quests", "data", "pack", "heracles", "quests", "ch1")
            os.makedirs(ol_dp)
            with open(os.path.join(ol_dp, "q1.json"), "w", encoding="utf-8") as f:
                json.dump({"display": {"title": "Welcome Adventurer", "subtitle": "Start your journey"}}, f)

            # 3. KubeJS PonderJS (client_scripts) + server_scripts tell()
            kjs_cli = os.path.join(td, "kubejs", "client_scripts")
            kjs_srv = os.path.join(td, "kubejs", "server_scripts")
            os.makedirs(kjs_cli)
            os.makedirs(kjs_srv)
            with open(os.path.join(kjs_cli, "ponder.js"), "w", encoding="utf-8") as f:
                f.write("scene.text(60, 'Rotate the cogwheel to generate stress');\n")
            with open(os.path.join(kjs_srv, "welcome.js"), "w", encoding="utf-8") as f:
                f.write("player.tell('Welcome to the Hardcore Server!');\n")

            scan = scan_target_folder(td, recursive=True)
            # Nested Jar-in-Jar discovered
            self.assertEqual(scan.nested_jar_count, 1)
            self.assertIn("ars_nouveau", scan.mod_en)
            # GuideME discovered
            self.assertTrue(any("ae2guide/index.md" in b["en_path"] for b in scan.other_books))
            # Datapack-side Patchouli discovered
            self.assertTrue(any(b.get("side") == "data" for b in scan.patchouli_books))
            # Paxi resourcepack discovered
            self.assertIn("paxi_mod", scan.rp_en)
            # Hardcoded Advancement + Heracles quest discovered
            kinds = {x["kind"] for x in scan.datapack_hardcoded}
            self.assertIn("advancement", kinds)
            self.assertIn("heracles_quest", kinds)

            # PonderJS + server_scripts discovered by extras scanner
            extras = scan_modpack_extras(td, target_locale="zh_cn")
            self.assertGreaterEqual(extras["kubejs_scripts"]["translatable_strings"], 2)

            # Full-scope audit combines everything and flags server sync items
            report = audit_modpack_full(td, target_locale="zh_cn")
            self.assertEqual(report["mods"]["nested_jar_count"], 1)
            self.assertGreaterEqual(report["mods"]["supported_mods_count"], 1)
            self.assertGreaterEqual(len(report["server_sync_required"]), 2)

    def test_hardened_validator_gates(self) -> None:
        # 1. Literal %% broken into single % inside String.format template
        iss_pct = validate_translation_pair("desc.speed", "Boosts speed by %s (50%% max)", "提升速度 %s（最高 50%）")
        codes_pct = {i["code"] for i in iss_pct}
        self.assertIn("LITERAL_PERCENT_BROKEN", codes_pct)

        # Valid %% passes cleanly
        iss_pct_ok = validate_translation_pair("desc.speed", "Boosts speed by %s (50%% max)", "提升速度 %s（最高 50%%）")
        self.assertEqual([i for i in iss_pct_ok if i["severity"] == "error"], [])

        # 2. MiniMessage tag mismatch
        iss_mm = validate_translation_pair("msg.warn", "<red><bold>Warning!</bold></red>", "<red>警告！</red>")
        self.assertIn("MINIMESSAGE_TAG_MISMATCH", {i["code"] for i in iss_mm})

        # 3. Ampersand color broken
        iss_amp = validate_translation_pair("quest.title", "&aStart Quest", "&z开始任务")
        self.assertIn("AMPERSAND_COLOR_BROKEN", {i["code"] for i in iss_amp})

        # 4. Key leaked as value
        iss_key = validate_translation_pair("item.example.magic_wand", "Magic Wand", "item.example.magic_wand")
        self.assertIn("KEY_LEAKED_AS_VALUE", {i["code"] for i in iss_key})

        # 5. Patchouli macro inside standard lang file checked automatically
        iss_pat = validate_translation_pair("book.entry.desc", "Read $(l:basics/intro)Intro$() first", "请先阅读 $(l:basics/introIntro")
        self.assertIn("PATCHOULI_UNCLOSED_TAG", {i["code"] for i in iss_pat})

    def test_mc_auto_wrap_preserves_placeholders_and_bounds_width(self) -> None:
        long_tip = "§e当玩家手持 %1$s 右键点击机械动力水车时，系统会自动将旋转应力提升至最高 250%% 并同步输出给周围相邻方块。"
        wrapped = wrap_mc_text_lines(long_tip, max_px=180)
        lines = wrapped.split("\n")
        self.assertGreater(len(lines), 1)
        # Every line fits safely and preserves color continuity + placeholders
        self.assertIn("%1$s", wrapped)
        self.assertIn("250%%", wrapped)
        for ln in lines[1:]:
            self.assertTrue(ln.startswith("§e"))
        for ln in lines:
            self.assertLessEqual(estimate_mc_pixel_width(ln), 200)

        # QA linter detects unwrapped long tooltip and provides suggested_wrap
        with tempfile.TemporaryDirectory() as td:
            mods = os.path.join(td, "mods")
            os.makedirs(mods)
            with zipfile.ZipFile(os.path.join(mods, "tipmod.jar"), "w") as zf:
                zf.writestr("assets/tipmod/lang/en_us.json", json.dumps({"item.tipmod.orb.tooltip": "Right click to activate arcane shield."}))
                zf.writestr("assets/tipmod/lang/zh_cn.json", json.dumps({"item.tipmod.orb.tooltip": long_tip}))
            scan = scan_target_folder(td)
            qa = run_modpack_qa_lint(scan, VerifiedModRegistry(), mode="all_verified")
            self.assertGreaterEqual(qa["overflow_count"], 1)
            self.assertIn("suggested_wrap", qa["overflow_samples"][0])

    def test_14_launcher_discovery_prism_ftb_pcl2_and_one_click_play(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mcl10n-launchers-") as td:
            def _write_mod_jar(mods_dir: str) -> None:
                os.makedirs(mods_dir, exist_ok=True)
                with zipfile.ZipFile(os.path.join(mods_dir, "ars_nouveau.jar"), "w") as zf:
                    zf.writestr(
                        "assets/ars_nouveau/lang/en_us.json",
                        json.dumps({"ars_nouveau.adopter": "Adopted by %s", "ars_nouveau.add_bookmark": "Add Bookmark"}),
                    )

            # 1. Prism Launcher nested `minecraft/` + instance.cfg display name
            prism_inst = os.path.join(td, "prism_root", "atm10_dir")
            os.makedirs(os.path.join(prism_inst, "minecraft"), exist_ok=True)
            with open(os.path.join(prism_inst, "instance.cfg"), "w", encoding="utf-8") as f:
                f.write("name=ATM10 Prism Pack\n")
            _write_mod_jar(os.path.join(prism_inst, "minecraft", "mods"))

            # 2. FTB App UUID folder + instance.json real name
            ftb_inst = os.path.join(td, "ftb_root", "9a8b7c6d-1234-5678")
            os.makedirs(ftb_inst, exist_ok=True)
            with open(os.path.join(ftb_inst, "instance.json"), "w", encoding="utf-8") as f:
                json.dump({"name": "FTB Skies 2"}, f)
            _write_mod_jar(os.path.join(ftb_inst, "mods"))

            # 3. PCL2 / HMCL version-isolated `.minecraft/versions/1.20.1-Forge/`
            pcl_ver = os.path.join(td, "dot_mc", "versions", "1.20.1-Forge")
            _write_mod_jar(os.path.join(pcl_ver, "mods"))

            # 4. Lunar Client profile
            lunar_prof = os.path.join(td, "lunar_root", "fabric-1.20.1")
            _write_mod_jar(os.path.join(lunar_prof, "mods"))

            det = detect_installed_launchers(extra_roots={
                "prism": [os.path.join(td, "prism_root")],
                "ftb": [os.path.join(td, "ftb_root")],
                "minecraft": [os.path.join(td, "dot_mc")],
                "lunar": [os.path.join(td, "lunar_root")],
            })
            names = {x["name"] for x in det["instances"]}
            self.assertIn("ATM10 Prism Pack", names)
            self.assertIn("FTB Skies 2", names)
            self.assertIn("1.20.1-Forge", names)
            self.assertIn("fabric-1.20.1", names)
            self.assertGreaterEqual(len(LAUNCHER_GUIDES), 10)

            # One-click install on Prism outer dir automatically resolves inner `minecraft/`, creates options.txt & enables zh_cn!
            res = one_click_localize_instance(prism_inst, target_locale="zh_cn", launcher_name="Prism Launcher")
            self.assertTrue(res["ready_to_play"])
            self.assertTrue(res["game_dir"].endswith("minecraft"))
            self.assertTrue(os.path.isfile(res["output_zip"]))
            opt_path = os.path.join(res["game_dir"], "options.txt")
            self.assertTrue(os.path.isfile(opt_path))
            with open(opt_path, "r", encoding="utf-8") as f:
                opt_txt = f.read()
            self.assertIn("lang:zh_cn", opt_txt)
            self.assertIn(f'file/{os.path.basename(res["output_zip"])}', opt_txt)

            # Clone mode + live progress job: original FTB instance stays untouched, sibling `-ZH_CN` clone gets localized!
            jid = ONE_CLICK_JOBS.start(ftb_inst, target_locale="zh_cn", install_mode="clone", launcher_name="FTB App")
            final = None
            for _ in range(100):
                job = ONE_CLICK_JOBS.get(jid)
                if job and job["status"] in ("done", "error"):
                    final = job
                    break
                import time
                time.sleep(0.05)
            self.assertIsNotNone(final)
            self.assertEqual(final["status"], "done", final.get("error"))
            self.assertEqual(final["pct"], 100)
            clone_res = final["result"]
            self.assertEqual(clone_res["install_mode"], "clone")
            self.assertNotEqual(os.path.realpath(clone_res["game_dir"]), os.path.realpath(ftb_inst))
            # Original FTB folder remains completely untouched (no options.txt created there)
            self.assertFalse(os.path.exists(os.path.join(ftb_inst, "options.txt")))
            # Cloned folder has resourcepack + options.txt enabled
            self.assertTrue(os.path.isfile(clone_res["output_zip"]))
            self.assertTrue(os.path.isfile(os.path.join(clone_res["game_dir"], "options.txt")))

    def test_independent_tier1_zh_tw_precedence_and_preserve_existing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="mcl10n-zhtw-tier-") as td:
            lib_dir = os.path.join(td, "lib")
            cn_in = os.path.join(td, "cn_in")
            tw_in = os.path.join(td, "tw_in")
            tw_in2 = os.path.join(td, "tw_in2")
            for d in (lib_dir, cn_in, tw_in, tw_in2):
                os.makedirs(d, exist_ok=True)

            # Ingest zh_cn baseline
            with open(os.path.join(cn_in, "demo_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_mod.chest": "下界合金箱子", "item.demo_mod.other": "普通方块"}, f, ensure_ascii=False)
            # Ingest independent Taiwan zh_tw curated layer
            with open(os.path.join(tw_in, "demo_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_mod.chest": "獄髓儲物箱"}, f, ensure_ascii=False)
            # Second ingest attempting to overwrite existing key while adding a new key
            with open(os.path.join(tw_in2, "demo_mod.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_mod.chest": "不應覆蓋的舊值", "item.demo_mod.extra": "終界珍珠"}, f, ensure_ascii=False)

            reg = VerifiedModRegistry(lib_dir)
            reg.ingest_curated_dir(cn_in, target_tier="tier1_curated", source_pack="TestCN")
            reg.ingest_curated_dir(tw_in, target_tier="tier1_curated_zh_tw", source_pack="TestTW", preserve_existing=True)
            reg.ingest_curated_dir(tw_in2, target_tier="tier1_curated_zh_tw", source_pack="TestTW2", preserve_existing=True)

            # Independent zh_tw wins over zh_cn converter fallback, and preserve_existing keeps original curated value
            tw_tr = reg.load_namespace_translations("demo_mod", mode="tier1_only", target_locale="zh_tw")
            self.assertEqual(tw_tr["item.demo_mod.chest"], "獄髓儲物箱")
            self.assertEqual(tw_tr["item.demo_mod.extra"], "終界珍珠")
            # Keys not yet in tier1_curated_zh_tw still fall back cleanly from zh_cn
            self.assertEqual(tw_tr["item.demo_mod.other"], "普通方塊")

            # Summary exposes independent tier1_tw counts separately from tier1 (zh_cn)
            summary = reg.summary()
            self.assertEqual(summary["tier1_tw_namespaces"], 1)
            self.assertEqual(summary["tier1_tw_keys"], 2)

    def test_bulk_layer_isolation_and_taiwan_terminology_pipeline(self) -> None:
        from mcl10n.bulk_pipeline import MAINLAND_MC_LEAK_RE, run_zh_tw_bulk_pipeline

        with tempfile.TemporaryDirectory(prefix="mcl10n-bulk-iso-") as td:
            lib_dir = os.path.join(td, "lib")
            cn_in = os.path.join(td, "cn_in")
            tw_in = os.path.join(td, "tw_in")
            for d in (lib_dir, cn_in, tw_in):
                os.makedirs(d, exist_ok=True)

            # Seed glossaries into temp lib
            os.makedirs(os.path.join(lib_dir, "glossaries"), exist_ok=True)
            real_ov = os.path.join(os.path.dirname(ROOT), "library", "glossaries", "zh_tw_taiwan_mc_overrides.json")
            with open(real_ov, "r", encoding="utf-8") as sf, open(
                os.path.join(lib_dir, "glossaries", "zh_tw_taiwan_mc_overrides.json"), "w", encoding="utf-8"
            ) as df:
                df.write(sf.read())

            # Curated tier1 zh_cn & 1 curated zh_tw entry that MUST NOT be overwritten by bulk
            with open(os.path.join(cn_in, "demo_bulk.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "item.demo_bulk.netherite_chest": "§6下界合金箱子 (%s)",
                        "item.demo_bulk.sculk_sensor": "幽匿感测体",
                        "item.demo_bulk.curated_key": "精校测试键",
                    },
                    f,
                    ensure_ascii=False,
                )
            with open(os.path.join(tw_in, "demo_bulk.json"), "w", encoding="utf-8") as f:
                json.dump({"item.demo_bulk.curated_key": "精校專屬繁中譯文"}, f, ensure_ascii=False)

            reg = VerifiedModRegistry(lib_dir)
            reg.ingest_curated_dir(cn_in, target_tier="tier1_curated", source_pack="TestCN")
            reg.ingest_curated_dir(tw_in, target_tier="tier1_curated_zh_tw", source_pack="TestTW")

            gaps = {
                "demo_bulk": {
                    "license": "MIT",
                    "pack_count": 5,
                    "tw_missing": {
                        "item.demo_bulk.netherite_chest": "§6Netherite Chest (%s)",
                        "item.demo_bulk.sculk_sensor": "Sculk Sensor",
                        "item.demo_bulk.curated_key": "Curated Key",
                    },
                }
            }
            res = run_zh_tw_bulk_pipeline(reg, gaps, curated_en_tw_tm={}, write_to_library=True)
            self.assertEqual(res["generated_keys"], 2)  # curated_key skipped!
            self.assertEqual(res["mainland_leak_rejected"], 0)

            # Verify bulk layer wrote ONLY to tier2_bulk_zh_tw, never touching tier1_curated_zh_tw
            with open(os.path.join(reg.tier2_bulk_tw_dir, "demo_bulk.json"), encoding="utf-8") as f:
                bulk_data = json.load(f)
            self.assertNotIn("item.demo_bulk.curated_key", bulk_data)
            self.assertEqual(bulk_data["item.demo_bulk.netherite_chest"], "§6獄髓儲物箱 (%s)")
            self.assertEqual(bulk_data["item.demo_bulk.sculk_sensor"], "伏聆振測器")
            self.assertIsNone(MAINLAND_MC_LEAK_RE.search(bulk_data["item.demo_bulk.netherite_chest"]))

            # Verify runtime resolution priority: tier1_curated_zh_tw > tier2_bulk_zh_tw
            resolved = reg.load_namespace_translations("demo_bulk", mode="all_verified", target_locale="zh_tw")
            self.assertEqual(resolved["item.demo_bulk.curated_key"], "精校專屬繁中譯文")
            self.assertEqual(resolved["item.demo_bulk.netherite_chest"], "§6獄髓儲物箱 (%s)")

    def test_wave2_zh_tw_dir_autoload_url_shield_key_disambig_and_book_json(self) -> None:
        from mcl10n.zh_tw import TaiwanTraditionalConverter, has_simplified_chinese

        real_lib = os.path.join(os.path.dirname(ROOT), "library")
        # 1. Passing library directory auto-resolves glossaries/zh_tw_taiwan_mc_overrides.json
        conv = TaiwanTraditionalConverter(real_lib)
        self.assertGreaterEqual(len(conv.pre_phrases), 200)
        self.assertEqual(conv.convert("下界合金潜影盒"), "獄髓界伏盒")

        # 2. URL shield must NOT swallow adjacent Chinese characters after URL
        url_sample = conv.convert("打开浏览器访问§bhttp://localhost%1$s§f。（游戏内地图不可用）")
        self.assertIn("http://localhost%1$s§f", url_sample)
        self.assertIn("遊戲內地圖不可用", url_sample)
        self.assertFalse(has_simplified_chinese(url_sample))

        # 3. Key-aware slab/stairs/shovel + Taiwan idiom polish even without en_us
        self.assertEqual(conv.convert_with_en("", "平滑魔源石台阶", key="block.demo.smooth_slab"), "平滑魔源石半磚")
        self.assertEqual(conv.convert_with_en("", "水星圆石楼梯", key="block.demo.mercury_stairs"), "水星鵝卵石階梯")
        self.assertEqual(conv.convert_with_en("", "水晶锹", key="item.demo.crystal_shovel"), "水晶鏟")
        self.assertEqual(conv.convert("木头类型与魔力回复，宇航员"), "木頭類型與魔力回復，太空人")

        # 4. Recursive book JSON conversion covers list strings, value/blurb, and preserves resource IDs
        book_payload = json.dumps(
            {
                "icon": "minecraft:netherite_ingot",
                "value": "下界合金与生物群系",
                "pages": ["进入末地击败末影龙", {"blurb": "使用潜影盒与刷怪笼"}],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        converted_book = json.loads(conv.convert_json_bytes(book_payload).decode("utf-8"))
        self.assertEqual(converted_book["icon"], "minecraft:netherite_ingot")
        self.assertEqual(converted_book["value"], "獄髓與生態域")
        self.assertEqual(converted_book["pages"][0], "進入終界擊敗終界龍")
        self.assertEqual(converted_book["pages"][1]["blurb"], "使用界伏盒與生怪磚")


if __name__ == "__main__":
    unittest.main()
