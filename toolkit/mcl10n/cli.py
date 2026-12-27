"""Command-line interface for MC Modpack Localization Toolkit v3.0 (Decoupled Engine + External Library)."""

from __future__ import annotations

import argparse
import json
import os

from . import __version__
from .cfpa import ensure_cfpa_packs, load_cfpa_corpus, match_cfpa_for_namespace
from .ftbquests import apply_ftb_translations, convert_ftb_cn_to_tw, export_ftb_ai_task_bundle, scan_ftb_quests
from .glossary_sync import sync_remote_glossary
from .hotfix import (
    build_hotfix_feed,
    check_hotfix_feed,
    export_hotfix_patch,
    import_hotfix_patch,
    inspect_hotfix_patch,
    install_hotfix_from_feed,
)
from .packager import build_resource_pack, install_resource_pack_and_enable
from .popular_crawler import crawl_popular_mods
from .qa_linter import run_modpack_qa_lint
from .registry import VerifiedModRegistry, resolve_default_library_dir, save_toolkit_library_path
from .scanner import build_summary_dict, scan_instance, scan_target_folder
from .scripts_ext import (
    apply_extras_translations,
    convert_kubejs_cn_to_tw,
    export_extras_ai_bundle,
    scan_modpack_extras,
)
from .translator_client import translate_dict_in_batches
from .validator import validate_lang_dict

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CACHE = os.path.join(DEFAULT_ROOT, "cache")


def cmd_use_library(args: argparse.Namespace) -> int:
    """Mount a different external translation library directory cleanly."""
    saved = save_toolkit_library_path(args.library_dir)
    reg = VerifiedModRegistry(saved)
    s = reg.summary()
    print(f"已切换挂载外部翻译库: {saved}")
    print(f"当前库统计: 自定义/AI扩展 {s['user_custom_namespaces']} | Tier 1 精校 {s['tier1_namespaces']} | Tier 2 社区 {s['tier2_namespaces']} | 去重总支持 {s['total_unique_namespaces']} 模组")
    return 0


def cmd_refresh_library(args: argparse.Namespace) -> int:
    """Validate and activate any new translations added by the user or their AI in packs/user_custom/ & packs/user_custom_zh_tw/."""
    reg = VerifiedModRegistry(args.library)
    res = reg.refresh_user_custom()
    print(f"独立翻译库路径: {reg.registry_dir}")
    print(f"已校验激活 packs/user_custom/ (zh_cn): {res['accepted_namespaces']} 个模组 / {res['total_keys']} 条纯简中词条")
    print(f"已校验激活 packs/user_custom_zh_tw/ (zh_tw): {res.get('accepted_tw_namespaces', 0)} 个模组 / {res.get('total_tw_keys', 0)} 条纯繁中词条")
    all_rej = list(res["rejected"]) + list(res.get("rejected_tw", []))
    if all_rej:
        print(f"拦截了 {len(all_rej)} 个不合格文件:")
        for r in all_rej:
            print(f"  - {r['file']}: {r['error']}")
        return 1
    return 0


def cmd_export_ai_task(args: argparse.Namespace) -> int:
    """Export an AI-ready task bundle (PROMPT_FOR_YOUR_AI.md + pending_en/*.json) for user's own AI."""
    scan = scan_target_folder(args.target, recursive=not args.no_recursive)
    reg = VerifiedModRegistry(args.library)
    res = reg.export_ai_task_bundle(scan, args.out_dir, mode=args.mode, target_locale=args.locale)
    print(f"已导出 AI 待译任务包 ({res['target_locale']}) 至: {res['out_dir']}")
    print(f"待译模组: {res['mods_exported']} 个 / 实缺词条: {res['total_missing_keys']} 条")
    print(f"请将 {res['prompt_file']} 与 pending_en/ 交给你的 AI，输出文件放入: {res['target_user_custom_dir']}")
    return 0


def cmd_apply_verified(args: argparse.Namespace) -> int:
    """Strict allowlist + targeted folder mode: ONLY localize verified mods/keys that lack target locale."""
    scan = scan_target_folder(args.target, recursive=not args.no_recursive)
    reg = VerifiedModRegistry(args.library)
    res = reg.match_instance_strict(
        scan,
        mode=args.mode,
        override_builtin=args.override_builtin,
        target_locale=args.locale,
        enable_template_match=getattr(args, "template_match", False),
    )
    loc = res["target_locale"]
    loc_label = "繁體中文・台灣正體 (zh_tw)" if loc == "zh_tw" else "简体中文 (zh_cn)"
    print(f"=== 定向文件夹 + 严格白名单模式 ({args.mode}, 目标={loc_label}, 跳过已自带完整汉化={not args.override_builtin}) ===")
    if loc == "zh_tw":
        print(f"繁中转换引擎: {res.get('tw_engine', '')} + 台湾 Minecraft 官方词库覆写 (逐模组独立检测 lang/zh_tw.json)")
    print(f"挂载翻译库: {reg.registry_dir}")
    print(f"选定目录: {scan.instance_dir} (共发现 {scan.jar_count} 个 .jar)")
    print(f"已自带完整 {loc}（自动跳过不覆盖）: {res['already_localized_mods_count']} 个命名空间")
    print(f"已验证支持且缺 {loc}（将补充汉化）: {res['supported_mods_count']} 个命名空间 / {res['total_applied_keys']} 条词条 / {res['total_applied_books']} 份手册")
    print(f"未收录且无内置中文（已严格跳过）: {res['unsupported_mods_count']} 个命名空间")

    out_zip = args.output_zip
    if not out_zip and args.install:
        safe = (scan.modpack_name or "SelectedFolder").replace(" ", "_")
        out_zip = os.path.join(DEFAULT_ROOT, "workspace", "dist", f"{safe}-Verified-{loc.upper()}.zip")

    if out_zip:
        desc = args.description
        if loc == "zh_tw" and desc == "MC 已验证模组简体中文汉化包 (Verified-Only)":
            desc = "MC 已驗證模組繁體中文（台灣正體）漢化包 (Verified-Only)"
        info = build_resource_pack(
            out_zip,
            lang_files=res["matched_lang"],
            extra_assets=res["matched_books"],
            mc_version=scan.mc_version or "1.20.1",
            description=desc,
            target_locale=loc,
        )
        print(f"已生成定向白名单汉化资源包 ({loc}): {info['output_zip']} ({info['size_bytes']/1024:.1f} KB)")
        if args.install:
            if os.path.isfile(os.path.join(scan.instance_dir, "options.txt")):
                inst_res = install_resource_pack_and_enable(scan.instance_dir, out_zip, target_locale=loc)
                print(f"已安装并启用 ({inst_res['language_set']}): {inst_res['installed_zip']} | 一键回滚脚本: {inst_res['rollback_script']}")
            else:
                print("提示：选定目录为独立资料夹（非完整整合包根目录），已直接输出资源包至上述路径，未改动外部配置。")
    return 0


def cmd_upgrade(args: argparse.Namespace) -> int:
    """Upgrade the mounted external translation library with curated mods or CFPA community packs."""
    reg = VerifiedModRegistry(args.library)
    if args.from_dir:
        r1 = reg.ingest_curated_dir(
            args.from_dir,
            target_tier=args.target_tier,
            source_pack=args.source_name,
            mc_version=args.mc_version,
            extra_books_zip=args.books_zip or None,
        )
        print(f"[{r1['tier']} 入库完成] 新增/更新 {r1['namespaces_ingested']} 个命名空间，共 {r1['total_keys']} 条词条，手册 {r1['books_saved']} 份。")
    if args.sync_cfpa:
        vers = [v.strip() for v in args.mc_versions.split(",") if v.strip()]
        r2 = reg.upgrade_from_cfpa(args.cache_dir, mc_versions=vers, download_missing=not args.offline)
        print(
            f"[Tier 2 CFPA 扩容完成] 载入 {len(r2['packs_loaded'])} 个社区包，"
            f"验证入库 {r2['namespaces_verified']} 个命名空间 / {r2['keys_verified']} 条纯简中词条"
            f"（拦截繁体 {r2['skipped_traditional_keys']} 条），累计手册 {r2['total_verified_books']} 份。"
        )
    s = reg.summary()
    print(
        f"当前翻译库总规模 ({s['library_dir']}): "
        f"用户/AI自定义 {s['user_custom_namespaces']} | Tier 1 精校 {s['tier1_namespaces']} ({s['tier1_keys']} 词条) | "
        f"Tier 2 社区 {s['tier2_namespaces']} | 去重总支持 {s['total_unique_namespaces']} 个模组 + {s['verified_books']} 份手册。"
    )
    return 0


def cmd_registry(args: argparse.Namespace) -> int:
    reg = VerifiedModRegistry(args.library)
    s = reg.summary()
    print(json.dumps(s, ensure_ascii=False, indent=2))
    if args.search:
        q = args.search.lower()
        u = set(reg.index.get("tiers", {}).get("user_custom", {}).get("namespaces", {}).keys())
        t1 = set(reg.index.get("tiers", {}).get("tier1_curated", {}).get("namespaces", {}).keys())
        all_ns = sorted(ns for ns in reg.get_allowed_namespaces("all_verified") if q in ns.lower())
        print(f"\n搜索 '{args.search}' 命中 {len(all_ns)} 个已验证模组:")
        for ns in all_ns[:50]:
            tag = "用户/AI自定义" if ns in u else ("Tier 1 精校" if ns in t1 else "Tier 2 社区已验证")
            print(f"  - {ns} [{tag}]")
    return 0


def cmd_discover_popular(args: argparse.Namespace) -> int:
    res = crawl_popular_mods(
        resolve_default_library_dir(args.library),
        args.cache_dir,
        mc_version=args.mc_version,
        top_n=args.top,
        max_workers=args.workers,
    )
    if args.out_dir:
        os.makedirs(args.out_dir, exist_ok=True)
        for ns, kv in res["missing_by_ns"].items():
            with open(os.path.join(args.out_dir, f"{ns}.json"), "w", encoding="utf-8") as f:
                json.dump(kv, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(
        f"Modrinth {args.mc_version} Top {res['top_requested']}: 成功扫描 {res['scanned_jars']} 个官方 jar，"
        f"已满覆盖 {res['already_full_namespaces']} 个，检出缺简中 {res['namespaces_with_missing']} 个模组 ({res['total_missing_keys']} 词条)。"
    )
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    scan = scan_instance(args.instance)
    cfpa_lang, _, cfpa_lower = {}, {}, set()
    if args.with_cfpa:
        packs = ensure_cfpa_packs(args.cache_dir, scan.mc_version or "1.20.1", download_missing=not args.offline)
        cfpa_lang, _, cfpa_lower = load_cfpa_corpus(packs)
    summary = build_summary_dict(scan, cfpa_lang, cfpa_lower)
    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"整合包: {summary['modpack_name']} {summary['modpack_version']} (MC {summary['mc_version']} / {summary['mod_loader']})")
    print(f"Mod 词条: 总计 {summary['total_en_keys']} | 内置汉化 {summary['total_builtin_zh']} | CFPA 命中 {summary['total_cfpa_zh']} | 仍缺 {summary['total_still_missing']}")
    return 0


def cmd_translate(args: argparse.Namespace) -> int:
    reg = VerifiedModRegistry(args.library)
    glossary = reg.load_glossaries()
    in_dir = os.path.abspath(args.in_dir)
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    api_key = args.api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    for fname in sorted(f for f in os.listdir(in_dir) if f.endswith(".json")):
        ns = fname[:-5]
        with open(os.path.join(in_dir, fname), encoding="utf-8") as f:
            en_dict = json.load(f)
        res = translate_dict_in_batches(
            en_dict,
            provider=args.provider,
            api_base=args.api_base,
            api_key=api_key,
            model=args.model,
            glossary=glossary,
            batch_size=args.batch_size,
            checkpoint_path=os.path.join(out_dir, fname),
            context_hint=f"Minecraft 模组命名空间: {ns}",
        )
        print(f"[{ns}] translated={res['translated']}/{res['total']} failed={res['failed_count']}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    scan = scan_target_folder(args.instance)
    reg = VerifiedModRegistry(args.library)
    glossary = reg.load_glossaries()
    translated_dir = os.path.abspath(args.translated_dir)
    total_errors = total_warnings = glossary_hits = total_keys = covered_keys = 0
    for ns in sorted(scan.mod_en.keys()):
        en = dict(scan.mod_en[ns])
        zh = dict(scan.mod_zh.get(ns, {}))
        tr_file = os.path.join(translated_dir, f"{ns}.json")
        if os.path.isfile(tr_file):
            with open(tr_file, encoding="utf-8") as f:
                zh.update(json.load(f))
        rep = validate_lang_dict(en, zh)
        total_keys += len(en)
        covered_keys += rep["checked_keys"]
        total_errors += rep["error_count"]
        total_warnings += rep["warning_count"]
        glossary_hits += len(glossary.audit_translations(en, zh))
    pct = round(covered_keys / total_keys * 100.0, 2) if total_keys else 100.0
    print(f"覆盖率: {covered_keys}/{total_keys} ({pct}%) | 硬性错误: {total_errors} | 警告: {total_warnings} | 术语违规: {glossary_hits}")
    return 1 if total_errors > 0 else 0


def cmd_ftb_scan(args: argparse.Namespace) -> int:
    """Scan any modpack's FTB Quests (auto-detects v21+ lang/ vs legacy inline SNBT)."""
    reg = VerifiedModRegistry(args.library)
    res = scan_ftb_quests(args.target, reg, target_locale=args.locale)
    loc = res["target_locale"]
    print(f"=== 通用 FTB Quests 任务书扫描 ({loc}) ===")
    print(f"检测架构: {res['layout']} | 目录: {res['quests_dir'] or '未找到'}")
    print(
        f"章节/文件数: {res['files_total']} | 总词条: {res['entries_total']} | "
        f"已有 {loc}: {res['already_zh']} | 句库记忆可复用: {res['tm_reusable']} | "
        f"实缺待译: {res['missing_entries']} (当前覆盖率 {res['coverage_pct']}%)"
    )
    if loc == "zh_tw" and res.get("has_zh_cn_files", 0) > 0:
        print(f"提示：检测到 {res['has_zh_cn_files']} 个已有 lang/zh_cn/ 文件，可运行 `ftb-cn2tw` 一键转为台湾正体 lang/zh_tw/！")
    if res["chapters"]:
        print("缺漏最多的前 15 个章节/文件:")
        for ch in res["chapters"][:15]:
            if ch["missing"] > 0:
                print(f"  - {ch['file']:48s} 缺 {ch['missing']:4d} / {ch['total']:4d} (已有{ch['already_zh']}, TM复用{ch['tm_reusable']})")
    return 0


def cmd_ftb_cn2tw(args: argparse.Namespace) -> int:
    """One-click convert existing FTB Quests v21+ lang/zh_cn/ to authentic Taiwan Traditional lang/zh_tw/."""
    reg = VerifiedModRegistry(args.library)
    try:
        res = convert_ftb_cn_to_tw(args.target, reg, overwrite_existing_tw=args.overwrite)
    except ValueError as e:
        print(f"无法转换: {e}。旧版架构请改用 ftb-export-ai 导出任务包翻译。")
        return 1
    print(
        f"FTB 任务书一键转台湾正体完成 ({res['tw_engine']}): "
        f"转换 {res['converted_files']} 文件 / {res['converted_entries']} 条 -> {res['tw_dir']}"
    )
    return 0


def cmd_ftb_export_ai(args: argparse.Namespace) -> int:
    """Export an AI-ready FTB Quests task bundle with Mod Item Grounding + Dual Glossaries."""
    reg = VerifiedModRegistry(args.library)
    res = export_ftb_ai_task_bundle(args.target, args.out_dir, reg, chapter_filter=args.chapter, target_locale=args.locale)
    print(f"已导出通用 FTB 任务书 AI 待译包 ({res['target_locale']}): {res['out_dir']}")
    print(
        f"格式: {res['layout']} | 导出章节: {res['files_exported']} 个 | 待译词条: {res['keys_exported']} 条 | "
        f"自动对齐游戏内真实物品名: {res['grounding_items_matched']} 条 | 提示词: {res['prompt_file']}"
    )
    return 0


def cmd_ftb_apply(args: argparse.Namespace) -> int:
    """Validate & apply translated FTB Quests JSONs safely (with backup + TM persistence)."""
    reg = VerifiedModRegistry(args.library)
    res = apply_ftb_translations(args.target, args.translated_dir, reg, save_to_tm=not args.no_tm, target_locale=args.locale)
    print(
        f"FTB 任务书应用完成 ({res['layout']} / {res['target_locale']}): 更新 {res['patched_files']} 文件 / "
        f"应用 {res['applied_entries']} 条 | 拦截异常 {res['rejected_count']} 条 | "
        f"SNBT 语法错 {len(res['syntax_errors'])} | 翻译记忆库累计 {res['tm_total_entries']} 条"
    )
    if res["rollback_script"]:
        print(f"一键回滚脚本: {res['rollback_script']}")
    return 0


def cmd_export_patch(args: argparse.Namespace) -> int:
    """Export user custom zh_cn / zh_tw overrides into a SHA-256 verified community hotfix patch zip."""
    reg = VerifiedModRegistry(args.library)
    ns_list = [x.strip() for x in args.namespaces.split(",") if x.strip()] if args.namespaces else None
    res = export_hotfix_patch(
        reg,
        args.output_zip,
        patch_name=args.name,
        author=args.author,
        description=args.description,
        namespaces=ns_list,
        include_tier1_if_named=args.include_tier1,
    )
    st = res["manifest"]["stats"]
    print(f"已导出社区热修补丁包: {res['output_zip']} ({res['size_bytes']/1024:.1f} KB)")
    print(f"  zh_cn: {st['zh_cn']['namespaces']} 模组 / {st['zh_cn']['keys']} 条 | zh_tw: {st['zh_tw']['namespaces']} 模组 / {st['zh_tw']['keys']} 条")
    return 0


def cmd_import_patch(args: argparse.Namespace) -> int:
    """Verify SHA-256 integrity and safely merge a community hotfix patch into packs/user_custom*."""
    reg = VerifiedModRegistry(args.library)
    if args.inspect_only:
        info = inspect_hotfix_patch(args.patch_zip)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info["valid_integrity"] else 1
    res = import_hotfix_patch(reg, args.patch_zip, overwrite_existing=not args.no_overwrite)
    print(
        f"社区热修补丁导入完成 ({res['patch_name']}): "
        f"zh_cn +{res['imported_cn_namespaces']} 模组/{res['imported_cn_keys']} 条 | "
        f"zh_tw +{res['imported_tw_namespaces']} 模组/{res['imported_tw_keys']} 条 | 拦截 {len(res['rejected'])} 条"
    )
    return 0


def cmd_extras_scan(args: argparse.Namespace) -> int:
    """Scan KubeJS lang/scripts, FancyMenu customization, and Patchouli books for missing translations."""
    res = scan_modpack_extras(args.target, target_locale=args.locale)
    kl = res["kubejs_lang"]
    ks = res["kubejs_scripts"]
    fm = res["fancymenu"]
    pa = res["patchouli"]
    print(f"=== 整合包扩展文本扫描 (KubeJS / FancyMenu / Patchouli, locale={res['target_locale']}) ===")
    print(f"KubeJS lang: 缺 {kl['missing_keys']}/{kl['total_keys']} 条（涉及 {kl['namespaces_missing']} 命名空间；已有 zh_cn 文件 {kl['has_zh_cn_files']} 个）")
    print(f"KubeJS scripts: 扫描 {ks['files_scanned']} 个 JS，检出 {ks['translatable_strings']} 条英文提示文本（{ks['files_with_english']} 文件）")
    print(f"FancyMenu: 扫描 {fm['files_scanned']} 个布局文件，检出 {fm['missing_entries']} 条未汉化按钮/标签（{fm['files_with_english']} 文件）")
    print(f"Patchouli 手册: 总计 {pa['total_en_pages']} 页，缺失 {res['target_locale']} {pa['missing_pages']} 页（涉及 {len(pa['namespaces'])} 个模组）")
    return 0


def cmd_extras_export_ai(args: argparse.Namespace) -> int:
    reg = VerifiedModRegistry(args.library)
    res = export_extras_ai_bundle(args.target, args.out_dir, reg, target_locale=args.locale)
    print(f"已导出 KubeJS + FancyMenu AI 任务包 ({res['target_locale']}): {res['out_dir']}")
    print(f"  KubeJS lang 缺 {res['kubejs_missing_keys']} 条 | FancyMenu 缺 {res['fancymenu_missing_entries']} 条 | 提示词: {res['prompt_file']}")
    return 0


def cmd_extras_apply(args: argparse.Namespace) -> int:
    res = apply_extras_translations(args.target, args.bundle_dir, target_locale=args.locale)
    print(
        f"扩展文本写入完成 ({res['target_locale']}): KubeJS +{res['kubejs_written_namespaces']} 命名空间/{res['kubejs_written_keys']} 条 | "
        f"FancyMenu +{res['fancymenu_patched_files']} 文件/{res['fancymenu_patched_lines']} 行 | 拦截 {res['rejected_count']}"
    )
    if res["rollback_script"]:
        print(f"一键回滚脚本: {res['rollback_script']}")
    return 0


def cmd_extras_kjs_cn2tw(args: argparse.Namespace) -> int:
    reg = VerifiedModRegistry(args.library)
    res = convert_kubejs_cn_to_tw(args.target, reg, overwrite_existing_tw=args.overwrite)
    print(f"KubeJS 简中一键转台湾正体完成 ({res['tw_engine']}): {res['converted_namespaces']} 命名空间 / {res['converted_keys']} 条")
    return 0


def cmd_qa_lint(args: argparse.Namespace) -> int:
    """Run local static UI overflow + formatting + cross-mod terminology consistency linter."""
    scan = scan_target_folder(args.target, recursive=True)
    reg = VerifiedModRegistry(args.library)
    rep = run_modpack_qa_lint(scan, reg, mode=args.mode, target_locale=args.locale)
    print(f"=== 整合包本地静态 QA 体检报告 ({rep['target_locale']}) ===")
    print(f"健康分: {rep['health_score']}/100 | 检查词条: {rep['checked_keys']:,}")
    print(f"UI 宽度溢出风险: {rep['overflow_count']} | 格式/颜色码告警: {rep['format_count']} | 跨模组术语冲突: {rep['conflict_count']}")
    if rep["conflict_samples"]:
        print("跨模组术语冲突 Top 8:")
        for c in rep["conflict_samples"][:8]:
            vtxt = " vs ".join(f"{v['zh']}({v['mod_count']}mod)" for v in c["variants"][:3])
            print(f"  - {c['en']:30s} => {vtxt}")
    if rep["overflow_samples"]:
        print("UI 过长告警 Top 5:")
        for o in rep["overflow_samples"][:5]:
            print(f"  - [{o['namespace']}] {o['key']} ({o['est_px']}px > {o['limit_px']}px): {o['zh']}")
    return 0


def cmd_hotfix_feed_build(args: argparse.Namespace) -> int:
    feed = build_hotfix_feed(args.patches_dir, base_url=args.base_url, out_feed_path=args.output)
    print(f"已生成云端热修订阅源: {args.output}（收录 {len(feed['patches'])} 个 SHA-256 校验补丁）")
    return 0


def cmd_hotfix_feed_check(args: argparse.Namespace) -> int:
    reg = VerifiedModRegistry(args.library)
    res = check_hotfix_feed(args.feed_url, reg)
    print(f"云端热修订阅源 ({res['channel_name']}): 共 {res['total_patches']} 个补丁，可更新 {res['updates_available']} 个")
    for p in res["patches"]:
        st = "最新" if p["up_to_date"] else "可更新"
        print(f"  - [{st}] {p['id']} ({p['patch_name']}) sha256={p['zip_sha256'][:10]}")
        if args.install_all and not p["up_to_date"]:
            imp = install_hotfix_from_feed(reg, p, os.path.join(DEFAULT_CACHE, "hotfix_downloads"))
            print(f"      -> 已自动校验并安装: zh_cn +{imp['imported_cn_keys']}, zh_tw +{imp['imported_tw_keys']}")
    return 0


def cmd_glossary_sync(args: argparse.Namespace) -> int:
    """Sync a remote GitHub/HTTP or local JSON glossary into glossaries/custom/."""
    reg = VerifiedModRegistry(args.library)
    res = sync_remote_glossary(reg, args.source, alias=args.alias)
    status = "已是最新（无需重写）" if res["unchanged"] else "已同步更新"
    print(f"云端术语表{status}: {res['slug']} ({res['terms_count']} 条术语 / {res['rules_count']} 条分流规则) -> {res['path']}")
    return 0


def cmd_ci_build(args: argparse.Namespace) -> int:
    """CI/CD one-shot modpack auto-localization pipeline: builds zh_cn + zh_tw packs + QA lint report."""
    reg = VerifiedModRegistry(args.library)
    ref = reg.refresh_user_custom()
    if ref["rejected"] or ref.get("rejected_tw"):
        print(f"[CI FAIL] user_custom 校验失败: {ref['rejected']} {ref.get('rejected_tw')}")
        return 1

    scan = scan_target_folder(args.target, recursive=True)
    os.makedirs(args.out_dir, exist_ok=True)
    safe = (scan.modpack_name or os.path.basename(os.path.abspath(args.target)) or "Modpack").replace(" ", "_")

    report: dict[str, object] = {"modpack": safe, "jar_count": scan.jar_count, "outputs": {}}
    for loc in ("zh_cn", "zh_tw"):
        mres = reg.match_instance_strict(
            scan,
            mode=args.mode,
            target_locale=loc,
            enable_template_match=args.template_match,
        )
        out_zip = os.path.join(args.out_dir, f"{safe}-Verified-{loc.upper()}.zip")
        desc = f"{safe} {'台灣正體繁體中文' if loc == 'zh_tw' else '简体中文'} CI 自动汉化包"
        pinfo = build_resource_pack(
            out_zip,
            lang_files=mres["matched_lang"],
            extra_assets=mres["matched_books"],
            mc_version=scan.mc_version or "1.20.1",
            description=desc,
            target_locale=loc,
        )
        qa = run_modpack_qa_lint(scan, reg, mode=args.mode, target_locale=loc)
        report["outputs"][loc] = {
            "zip": pinfo["output_zip"],
            "namespaces": pinfo["namespaces"],
            "lang_keys": pinfo["lang_keys"],
            "template_matched_keys": mres.get("template_matched_keys", 0),
            "qa_health_score": qa["health_score"],
            "qa_overflow": qa["overflow_count"],
            "qa_conflicts": qa["conflict_count"],
        }
        print(f"[CI {loc}] {pinfo['namespaces']} 模组 / {pinfo['lang_keys']} 词条 (模板匹配 +{mres.get('template_matched_keys', 0)}) -> {pinfo['output_zip']}")

    rep_path = os.path.join(args.out_dir, "ci_l10n_report.json")
    with open(rep_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"[CI OK] 完整构建与体检报告已输出: {rep_path}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web_ui import is_online_mode, run_server
    online = is_online_mode()
    host = args.host or os.environ.get("HOST", "").strip() or ("0.0.0.0" if online else "127.0.0.1")
    port_raw = args.port if args.port is not None else os.environ.get("PORT", "").strip()
    port = int(port_raw) if port_raw else 8765
    open_browser = (not args.no_browser) and (not online)
    run_server(host=host, port=port, open_browser=open_browser)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mcl10n", description=f"Minecraft 库/工具分离式汉化引擎 v{__version__}")
    p.add_argument("--library", default="", help="指定外部独立翻译库目录（默认读取 toolkit.config.json）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s_use = sub.add_parser("use-library", help="切换并保存默认挂载的外部独立翻译库目录")
    s_use.add_argument("library_dir", help="独立翻译库目录路径（如 ../mc-l10n-library）")
    s_use.set_defaults(func=cmd_use_library)

    s_ref = sub.add_parser("refresh-library", help="校验并激活用户或其 AI 放入 packs/user_custom/ 的新模组译文")
    s_ref.set_defaults(func=cmd_refresh_library)

    s_ai = sub.add_parser("export-ai-task", help="为用户的个人 AI 导出标准化待译任务包（附术语表与13组分流规则）")
    s_ai.add_argument("target", help="目标整合包或独立模组资料夹")
    s_ai.add_argument("-o", "--out-dir", required=True, help="AI 任务包输出目录")
    s_ai.add_argument("--mode", choices=["user_only", "tier1_only", "all_verified"], default="all_verified")
    s_ai.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn", help="目标汉化语言 (zh_cn / zh_tw)")
    s_ai.add_argument("--no-recursive", action="store_true")
    s_ai.set_defaults(func=cmd_export_ai_task)

    s0 = sub.add_parser("apply-verified", help="【推荐】定向文件夹 + 严格白名单模式：只汉化选定资料夹内缺失目标语言且已验证的模组")
    s0.add_argument("target", help="任意目标资料夹路径（完整整合包目录或单独的 mods/.jar 文件夹）")
    s0.add_argument("--mode", choices=["user_only", "tier1_only", "all_verified"], default="tier1_only")
    s0.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn", help="目标汉化语言 (zh_cn 简体中文 / zh_tw 台灣正體)")
    s0.add_argument("--no-recursive", action="store_true")
    s0.add_argument("--override-builtin", action="store_true", help="强制覆盖模组自带目标语言（默认关闭：自动跳过已汉化模组）")
    s0.add_argument("--template-match", action="store_true", help="启用动态数字/百分比正则模板匹配补充动态文本")
    s0.add_argument("-o", "--output-zip", default="")
    s0.add_argument("--description", default="MC 已验证模组简体中文汉化包 (Verified-Only)")
    s0.add_argument("--install", action="store_true")
    s0.set_defaults(func=cmd_apply_verified)

    su = sub.add_parser("upgrade", help="向外部翻译库入库新精校模组或同步最新 CFPA 社区库")
    su.add_argument("--from-dir", default="")
    su.add_argument("--target-tier", choices=["tier1_curated", "user_custom"], default="tier1_curated")
    su.add_argument("--books-zip", default="")
    su.add_argument("--source-name", default="Custom_Curated")
    su.add_argument("--mc-version", default="1.20.1/1.21.1")
    su.add_argument("--sync-cfpa", action="store_true")
    su.add_argument("--mc-versions", default="1.20.1,1.21.1,1.19.2")
    su.add_argument("--offline", action="store_true")
    su.add_argument("--cache-dir", default=DEFAULT_CACHE)
    su.set_defaults(func=cmd_upgrade)

    sr = sub.add_parser("registry", help="查看当前挂载外部翻译库的规模并检索支持的模组")
    sr.add_argument("--search", default="")
    sr.set_defaults(func=cmd_registry)

    sdp = sub.add_parser("discover-popular", help="从 Modrinth 拉取热门模组官方源档并审计缺漏词条")
    sdp.add_argument("--mc-version", default="1.20.1")
    sdp.add_argument("--top", type=int, default=150)
    sdp.add_argument("--workers", type=int, default=10)
    sdp.add_argument("--cache-dir", default=DEFAULT_CACHE)
    sdp.add_argument("-o", "--out-dir", default="")
    sdp.set_defaults(func=cmd_discover_popular)

    s1 = sub.add_parser("scan", help="扫描整合包并生成覆盖率报告")
    s1.add_argument("instance")
    s1.add_argument("--with-cfpa", action="store_true")
    s1.add_argument("--offline", action="store_true")
    s1.add_argument("--cache-dir", default=DEFAULT_CACHE)
    s1.add_argument("-o", "--output")
    s1.set_defaults(func=cmd_scan)

    s3 = sub.add_parser("translate", help="使用外部翻译库全部术语表调用 LLM API 批量翻译新模组")
    s3.add_argument("in_dir")
    s3.add_argument("out_dir")
    s3.add_argument("--provider", choices=["openai", "gemini", "ollama"], default="openai")
    s3.add_argument("--api-base", default="https://api.openai.com/v1")
    s3.add_argument("--api-key", default="")
    s3.add_argument("--model", default="gpt-4o-mini")
    s3.add_argument("--batch-size", type=int, default=60)
    s3.set_defaults(func=cmd_translate)

    s4 = sub.add_parser("validate", help="校验占位符、格式码与双词典术语一致性")
    s4.add_argument("instance")
    s4.add_argument("translated_dir")
    s4.set_defaults(func=cmd_validate)

    s_ftb1 = sub.add_parser("ftb-scan", help="【通用FTB】自动识别 1.16–1.21+ FTB Quests 并统计各章节缺漏与句库复用")
    s_ftb1.add_argument("target", help="整合包根目录或 config/ftbquests/quests 目录")
    s_ftb1.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn", help="目标语言 (zh_cn / zh_tw)")
    s_ftb1.set_defaults(func=cmd_ftb_scan)

    s_ftb_tw = sub.add_parser("ftb-cn2tw", help="【通用FTB】将 1.21+ 现有 lang/zh_cn/ 一键精校转为台湾正体 lang/zh_tw/")
    s_ftb_tw.add_argument("target", help="整合包根目录或 config/ftbquests/quests 目录")
    s_ftb_tw.add_argument("--overwrite", action="store_true", help="覆盖已存在的 zh_tw 词条")
    s_ftb_tw.set_defaults(func=cmd_ftb_cn2tw)

    s_ftb2 = sub.add_parser("ftb-export-ai", help="【通用FTB】导出带「游戏内真实物品中文名对齐+双精校术语表」的 AI 任务包")
    s_ftb2.add_argument("target", help="整合包根目录")
    s_ftb2.add_argument("-o", "--out-dir", required=True, help="导出目录")
    s_ftb2.add_argument("--chapter", default="", help="可选：只导出路径含该关键词的章节（如 aether / mekanism）")
    s_ftb2.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn", help="目标语言 (zh_cn / zh_tw)")
    s_ftb2.set_defaults(func=cmd_ftb_export_ai)

    s_ftb3 = sub.add_parser("ftb-apply", help="【通用FTB】校验并无损写回 FTB 任务译文（1.21+写lang/<locale>；旧版自动备份回滚）")
    s_ftb3.add_argument("target", help="整合包根目录")
    s_ftb3.add_argument("translated_dir", help="AI 译完的 translated_ftb 目录（空字符串则仅应用句库记忆复用）")
    s_ftb3.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn", help="目标语言 (zh_cn / zh_tw)")
    s_ftb3.add_argument("--no-tm", action="store_true", help="不写入跨包翻译记忆库")
    s_ftb3.set_defaults(func=cmd_ftb_apply)

    s_ep = sub.add_parser("export-patch", help="将自定义精校词条导出为带 SHA-256 校验的社区热修补丁包 (.mcl10n-patch.zip)")
    s_ep.add_argument("-o", "--output-zip", required=True, help="输出补丁 zip 路径")
    s_ep.add_argument("--name", default="Community Hotfix Patch", help="补丁名称")
    s_ep.add_argument("--author", default="", help="作者名")
    s_ep.add_argument("--description", default="", help="补丁说明")
    s_ep.add_argument("--namespaces", default="", help="可选：逗号分隔的模组命名空间过滤")
    s_ep.add_argument("--include-tier1", action="store_true", help="当指定 --namespaces 时，若 user_custom 无记录则从 Tier 1 导出")
    s_ep.set_defaults(func=cmd_export_patch)

    s_ip = sub.add_parser("import-patch", help="校验 SHA-256 与繁简纯度并安全导入社区热修补丁包至 user_custom")
    s_ip.add_argument("patch_zip", help="社区热修补丁 .zip 路径")
    s_ip.add_argument("--inspect-only", action="store_true", help="仅预览和校验完整性，不写入本地库")
    s_ip.add_argument("--no-overwrite", action="store_true", help="不覆盖本地 user_custom 中已存在的同名键")
    s_ip.set_defaults(func=cmd_import_patch)

    s_ex1 = sub.add_parser("extras-scan", help="【扩展】扫描 KubeJS / FancyMenu / Patchouli 未汉化内容")
    s_ex1.add_argument("target", help="整合包根目录")
    s_ex1.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn")
    s_ex1.set_defaults(func=cmd_extras_scan)

    s_ex2 = sub.add_parser("extras-export-ai", help="【扩展】导出 KubeJS + FancyMenu 待译 AI 任务包")
    s_ex2.add_argument("target", help="整合包根目录")
    s_ex2.add_argument("-o", "--out-dir", required=True)
    s_ex2.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn")
    s_ex2.set_defaults(func=cmd_extras_export_ai)

    s_ex3 = sub.add_parser("extras-apply", help="【扩展】安全校验并回写 KubeJS + FancyMenu 译文（自动备份）")
    s_ex3.add_argument("target", help="整合包根目录")
    s_ex3.add_argument("bundle_dir", help="包含 translated_kubejs_lang / translated_fancymenu 的目录")
    s_ex3.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn")
    s_ex3.set_defaults(func=cmd_extras_apply)

    s_ex4 = sub.add_parser("extras-kjs-cn2tw", help="【扩展】一键将 KubeJS 现有 zh_cn.json 精校转为台湾正体 zh_tw.json")
    s_ex4.add_argument("target", help="整合包根目录")
    s_ex4.add_argument("--overwrite", action="store_true")
    s_ex4.set_defaults(func=cmd_extras_kjs_cn2tw)

    s_qa = sub.add_parser("qa-lint", help="【质检】本地静态体检 UI 文本溢出、格式码异常与跨模组术语冲突")
    s_qa.add_argument("target", help="整合包根目录或 mods 资料夹")
    s_qa.add_argument("--mode", choices=["user_only", "tier1_only", "all_verified"], default="all_verified")
    s_qa.add_argument("--locale", choices=["zh_cn", "zh_tw"], default="zh_cn")
    s_qa.set_defaults(func=cmd_qa_lint)

    s_fb = sub.add_parser("hotfix-feed-build", help="【云端热修】根据补丁目录生成可托管于 GitHub 的 hotfix_feed.json")
    s_fb.add_argument("patches_dir", help="存放 .mcl10n-patch.zip 的目录")
    s_fb.add_argument("--base-url", default="", help="GitHub Releases / Raw 基础下载 URL")
    s_fb.add_argument("-o", "--output", required=True, help="输出 hotfix_feed.json 路径")
    s_fb.set_defaults(func=cmd_hotfix_feed_build)

    s_fc = sub.add_parser("hotfix-feed-check", help="【云端热修】检查订阅源更新，可选一键校验并安装全部更新")
    s_fc.add_argument("feed_url", help="hotfix_feed.json 的 URL 或本地路径")
    s_fc.add_argument("--install-all", action="store_true", help="自动下载、校验 SHA-256 并安装全部可用更新")
    s_fc.set_defaults(func=cmd_hotfix_feed_check)

    s_gs = sub.add_parser("glossary-sync", help="【云端术语】从 GitHub/HTTP URL 或本地路径同步团队术语表至 glossaries/custom/")
    s_gs.add_argument("source", help="远端 JSON 术语表 URL 或本地路径")
    s_gs.add_argument("--alias", default="", help="可选：本地保存别名")
    s_gs.set_defaults(func=cmd_glossary_sync)

    s_ci = sub.add_parser("ci-build", help="【CI/CD】整合包作者一键打包即汉化：校验库 + 同时生成 zh_cn/zh_tw 资源包 + QA 报告")
    s_ci.add_argument("target", help="整合包根目录或 mods 目录")
    s_ci.add_argument("--out-dir", required=True, help="CI 产物输出目录")
    s_ci.add_argument("--mode", choices=["user_only", "tier1_only", "all_verified"], default="all_verified")
    s_ci.add_argument("--template-match", action="store_true", help="启用动态变量正则模板匹配")
    s_ci.set_defaults(func=cmd_ci_build)

    s6 = sub.add_parser("serve", help=f"启动本地浏览器可视化汉化工作台 (v{__version__})")
    s6.add_argument("--host", default=None, help="监听地址（默认读取 HOST 环境变量；线上 0.0.0.0，本地 127.0.0.1）")
    s6.add_argument("--port", type=int, default=None, help="监听端口（默认读取 PORT 环境变量，否则 8765）")
    s6.add_argument("--no-browser", action="store_true")
    s6.set_defaults(func=cmd_serve)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    for attr in ("target", "instance"):
        val = getattr(args, attr, None)
        if val and not os.path.isdir(val):
            print(f"错误: 目标路径不存在或不是目录: {val}")
            return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
