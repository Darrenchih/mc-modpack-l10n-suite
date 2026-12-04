"""Zero-dependency local Web Workbench v3.4.0 — Bilingual UI (zh_cn / zh_tw) + External AI-Extensible Library."""

from __future__ import annotations

import json
import os
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import __version__
from .ftbquests import (
    apply_ftb_translations,
    convert_ftb_cn_to_tw,
    export_ftb_ai_task_bundle,
    scan_ftb_quests,
)
from .packager import build_resource_pack, install_resource_pack_and_enable
from .registry import VerifiedModRegistry, normalize_locale, resolve_default_library_dir, save_toolkit_library_path
from .scanner import scan_target_folder

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT_DIR, "cache")


def _open_native_folder_dialog(title: str = "选择资料夹") -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        folder = filedialog.askdirectory(title=title)
        root.destroy()
        return folder or ""
    except Exception:
        return ""


HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>MC 分离式汉化工作台 v""" + __version__ + """</title>
<style>
  :root {
    --bg: #0f131a; --card: #171d27; --border: #283244;
    --text: #e6edf3; --muted: #94a3b8; --accent: #38bdf8;
    --ok: #34d399; --warn: #fbbf24; --err: #f87171; --purple: #a78bfa;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", "Microsoft JhengHei", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }
  header { padding: 14px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; background: #121721; }
  header h1 { margin: 0; font-size: 18px; }
  .header-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .lang-box { display: flex; align-items: center; gap: 6px; background: #182130; border: 1px solid #30415c; padding: 4px 10px; border-radius: 999px; font-size: 12px; }
  .lang-box select { background: transparent; border: none; color: var(--text); padding: 2px 4px; font-size: 12px; font-weight: 600; outline: none; cursor: pointer; }
  .lang-box select option { background: #121721; color: var(--text); }
  .badge { background: rgba(52,211,153,.14); color: var(--ok); border: 1px solid rgba(52,211,153,.35); padding: 5px 11px; border-radius: 999px; font-size: 12px; }
  main { max-width: 1280px; margin: 18px auto; padding: 0 20px 60px; display: grid; gap: 16px; }
  .libbar { background: #131a26; border: 1px solid #2b3a52; border-radius: 10px; padding: 12px 16px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; }
  .card h2 { margin: 0 0 12px; font-size: 16px; color: #f8fafc; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  input[type=text], input[type=search], select { background: #0d1117; border: 1px solid var(--border); color: var(--text); padding: 9px 12px; border-radius: 8px; font-size: 13px; }
  input[type=text] { flex: 1; min-width: 240px; }
  button { background: var(--accent); color: #081018; border: none; border-radius: 8px; padding: 9px 14px; font-weight: 600; cursor: pointer; font-size: 13px; }
  button.sec { background: #232c3d; color: var(--text); border: 1px solid var(--border); }
  button.okbtn { background: var(--ok); color: #052016; }
  button.aibtn { background: var(--purple); color: #120b24; }
  button.twbtn { background: #f59e0b; color: #1c1204; }
  button:disabled { opacity: .5; cursor: not-allowed; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-top: 14px; }
  .stat { background: #10151f; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
  .stat .label { color: var(--muted); font-size: 12px; }
  .stat .val { font-size: 20px; font-weight: 700; margin-top: 4px; }
  .ok { color: var(--ok); } .warn { color: var(--warn); } .err { color: var(--err); } .purp { color: var(--purple); }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .pill-ok { background: rgba(52,211,153,.15); color: var(--ok); }
  .pill-ai { background: rgba(167,139,250,.18); color: var(--purple); }
  .pill-tw { background: rgba(245,158,11,.18); color: #fbbf24; }
  .pill-skip { background: rgba(251,191,36,.15); color: var(--warn); }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }
  th, td { border-bottom: 1px solid var(--border); padding: 8px 10px; text-align: left; }
  th { color: var(--muted); font-weight: 600; background: #121822; position: sticky; top: 0; }
  .scroll { max-height: 280px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; }
  .log { background: #0a0e14; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; white-space: pre-wrap; max-height: 170px; overflow: auto; color: #cbd5e1; }
  .tabs { display: flex; gap: 8px; border-bottom: 1px solid var(--border); padding-bottom: 10px; flex-wrap: wrap; }
  .tab { background: transparent; color: var(--muted); border: 1px solid transparent; padding: 7px 14px; }
  .tab.active { background: #1f293a; color: var(--accent); border-color: var(--border); }
  .hidden { display: none; }
</style>
</head>
<body>
<header>
  <h1 data-i18n="appTitle">MC 分离式汉化工作台（工具 / 翻译库解耦架构）</h1>
  <div class="header-controls">
    <div class="lang-box" title="切换工具网页界面的显示语言">
      <span data-i18n="uiLangLabel">🌐 界面语言</span>
      <select id="uiLangSel" onchange="setUiLang(this.value)">
        <option value="zh_cn">简体中文</option>
        <option value="zh_tw">繁體中文（台灣）</option>
      </select>
    </div>
    <div class="lang-box" style="border-color:#2d5a4c;background:#122421" title="切换汉化输出、扫描判定与编辑器的目标语言">
      <span data-i18n="targetLocaleLabel">🎯 汉化输出</span>
      <select id="targetLocaleSel" onchange="onTargetLocaleChange(this.value)">
        <option value="zh_cn" data-i18n="optLocCn">简体中文 (zh_cn)</option>
        <option value="zh_tw" data-i18n="optLocTw">繁體中文・台灣正體 (zh_tw)</option>
      </select>
    </div>
    <span class="badge" id="regBadge">v""" + __version__ + """ · 加载外部翻译库中...</span>
  </div>
</header>
<main>
  <div class="libbar">
    <span style="font-size:13px;color:var(--muted)" data-i18n="libLabel">📚 当前挂载的独立翻译库：</span>
    <input id="libPath" type="text" data-i18n-ph="libPh" placeholder="独立翻译库目录（如 ..\\mc-l10n-library）" />
    <button class="sec" onclick="pickLibrary()" data-i18n="btnPickLib">📂 浏览切换翻译库</button>
    <button class="sec" onclick="mountLibrary()" data-i18n="btnMountLib">挂载并加载</button>
    <button class="aibtn" onclick="refreshCustom()" data-i18n="btnRefreshCustom">✅ 校验并刷新我的 AI 扩展库</button>
  </div>

  <div class="tabs">
    <button class="tab active" onclick="showTab('apply')" data-i18n="tab1">1. 定向资料夹汉化 + AI 任务导出</button>
    <button class="tab" onclick="showTab('ftb')" data-i18n="tab2">2. 通用 FTB 任务书汉化 (1.16–1.21+)</button>
    <button class="tab" onclick="showTab('editor')" data-i18n="tab3">3. ✏️ 可视化词条编辑器</button>
    <button class="tab" onclick="showTab('upgrade')" data-i18n="tab4">4. 翻译库检索与升级 (Upgrade)</button>
    <button class="tab" onclick="showTab('glossary')" data-i18n="tab5">5. 双精校术语库与 13 组分流规则</button>
  </div>

  <section id="tab-apply" class="card">
    <h2 data-i18n="hApply">定向资料夹 + 严格白名单（自动跳过已自带完整目标语言模组）</h2>
    <div class="row">
      <input id="instPath" type="text" data-i18n-ph="instPh" placeholder="选择或粘贴任意目标资料夹（完整整合包根目录，或仅含 .jar 的单独文件夹）" />
      <button class="sec" onclick="pickFolder()" data-i18n="btnPickFolder">📁 浏览选择资料夹</button>
      <select id="modeSel">
        <option value="tier1_only" data-i18n="modeT1">严格白名单：用户AI库 + Tier 1 精校库</option>
        <option value="all_verified" data-i18n="modeAll">扩展白名单：全部已验证库 (含 Tier 2 社区库)</option>
        <option value="user_only" data-i18n="modeUser">仅我的 AI 自定义库 (packs/user_custom)</option>
      </select>
      <label style="font-size:12px;color:var(--muted)"><input id="recChk" type="checkbox" checked /> <span data-i18n="lblRec">包含子文件夹</span></label>
      <button id="btnMatch" onclick="runStrictScan()" data-i18n="btnScan">扫描此资料夹</button>
    </div>
    <div id="stats" class="stats"></div>
    <div class="row" style="margin-top:14px">
      <button class="sec" onclick="runStrictPackage(false, true)" data-i18n="btnPkgLocal">在选定资料夹内生成汉化包 (.zip)</button>
      <button class="okbtn" onclick="runStrictPackage(true, false)" data-i18n="btnPkgInstall">打包并安装启用（完整整合包）</button>
      <button class="aibtn" onclick="exportAiTask()" data-i18n="btnExportAi">🤖 为我的 AI 导出未收录模组待译任务包</button>
    </div>
    <h3 style="margin:16px 0 6px;font-size:14px;color:var(--ok)" data-i18n="hSup">✅ 已验证支持且缺目标语言（将补充汉化）</h3>
    <div class="scroll">
      <table>
        <thead><tr><th data-i18n="thNs">命名空间</th><th data-i18n="thTier">来源层</th><th data-i18n="thMod">所属 Mod</th><th data-i18n="thTot">总词条</th><th data-i18n="thApplied">本次补充词条</th></tr></thead>
        <tbody id="supBody"><tr><td colspan="5" style="color:var(--muted)" data-i18n="emptyScan">请先选定资料夹并点击「扫描此资料夹」。</td></tr></tbody>
      </table>
    </div>
    <h3 style="margin:16px 0 6px;font-size:14px;color:var(--warn)" data-i18n="hUnsup">⏭️ 未收录模组（已跳过；可点上方紫色按钮导出给你的 AI 扩展入库）</h3>
    <div class="scroll" style="max-height:190px">
      <table>
        <thead><tr><th data-i18n="thNs">命名空间</th><th data-i18n="thMod">所属 Mod</th><th data-i18n="thTot">总词条</th><th data-i18n="thMiss">缺失条数</th><th data-i18n="thStatus">状态</th></tr></thead>
        <tbody id="unsupBody"><tr><td colspan="5" style="color:var(--muted)" data-i18n="emptyData">暂无数据。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="statusLog" class="log" data-i18n="logInitApply">就绪：支持简体中文 (zh_cn) 与台湾正体 (zh_tw) 双目标语言；选择 zh_tw 时将逐模组独立核对 lang/zh_tw.json，避免自带简中却缺繁中时漏翻！</div>
  </section>

  <section id="tab-ftb" class="card hidden">
    <h2 data-i18n="hFtb">通用 FTB Quests 任务书汉化引擎（自动兼容 1.16–1.20 内联 SNBT 与 1.21+ 原生多语言 lang/）</h2>
    <div class="row">
      <input id="ftbInst" type="text" data-i18n-ph="ftbInstPh" placeholder="选择或粘贴含 FTB Quests 的整合包根目录（如 ATM10 或 Otherworld）" />
      <button class="sec" onclick="pickFtbFolder()" data-i18n="btnPickFtb">📁 选择整合包</button>
      <input id="ftbChapterFilter" type="text" data-i18n-ph="ftbChPh" placeholder="可选：按章节名过滤（如 aether）" style="min-width:170px;flex:0" />
      <button onclick="runFtbScan()" data-i18n="btnFtbScan">扫描任务书缺口</button>
    </div>
    <div id="ftbStats" class="stats"></div>
    <div class="row" style="margin-top:14px">
      <button class="aibtn" onclick="runFtbExportAi()" data-i18n="btnFtbExport">🤖 导出带「游戏内真实物品名对齐」的 FTB AI 任务包</button>
      <button class="twbtn" id="btnFtbCn2Tw" onclick="runFtbCn2Tw()" data-i18n="btnFtbCn2Tw">🔄 现有 lang/zh_cn 一键精校转为台湾正体 (lang/zh_tw)</button>
    </div>
    <div class="row" style="margin-top:10px">
      <input id="ftbTrDir" type="text" data-i18n-ph="ftbTrPh" placeholder="AI 翻译完成后的 translated_ftb 目录（留空则仅应用句库记忆复用）" />
      <button class="okbtn" onclick="runFtbApply()" data-i18n="btnFtbApply">✅ 校验并安全写入任务书（自动备份 + 存入句库记忆）</button>
    </div>
    <div style="margin-top:12px" class="scroll">
      <table>
        <thead><tr><th data-i18n="thFtbFile">任务章节 / 文件</th><th data-i18n="thTot">总词条</th><th data-i18n="thFtbHas">已有译文</th><th data-i18n="thFtbTm">句库记忆可复用</th><th data-i18n="thFtbMiss">仍缺待译</th></tr></thead>
        <tbody id="ftbBody"><tr><td colspan="5" style="color:var(--muted)" data-i18n="emptyFtb">请先选定整合包并点击「扫描任务书缺口」。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="ftbLog" class="log" data-i18n="logInitFtb">特性：1.21+ 直接无损写入 lang/zh_cn/ 或 lang/zh_tw/（不改原任务逻辑，可随时切换语言）；支持把已有简中任务书一键转为台湾正体（自动替换狱髓/终界龙/界伏盒/生态域等官方译名）！</div>
  </section>

  <section id="tab-editor" class="card hidden">
    <h2 data-i18n="hEditor">✏️ 可视化词条编辑器（零 AI 精细校对 · 仅写入 user_custom / user_custom_zh_tw 绝不污染底库）</h2>
    <div class="row">
      <input id="edNs" list="edNsList" type="text" data-i18n-ph="edNsPh" placeholder="选择或输入模组命名空间（如 otherworldorigins / distanthorizons / mekanism）" style="min-width:240px;flex:1" />
      <datalist id="edNsList"></datalist>
      <input id="edSearch" type="search" data-i18n-ph="edSearchPh" placeholder="筛选键名 / 英文 / 中文..." style="min-width:190px;flex:0.8" onkeydown="if(event.key==='Enter')loadEditorPage(0)" />
      <label style="font-size:12px;color:var(--muted)"><input id="edOnlyCustom" type="checkbox" onchange="loadEditorPage(0)" /> <span data-i18n="lblOnlyCustom">仅看已自定义覆写</span></label>
      <button onclick="loadEditorPage(0)" data-i18n="btnLoadEd">加载词条</button>
    </div>
    <div class="row" style="margin-top:10px">
      <input id="edRefDir" type="text" data-i18n-ph="edRefPh" placeholder="可选：关联整合包或 mods 资料夹以并排显示英文原词 en_us（留空则直接编辑翻译库）" />
      <button class="sec" onclick="pickEdRefDir()" data-i18n="btnPickEdRef">📁 关联英文源目录</button>
    </div>
    <div class="row" style="margin-top:10px;padding:10px 12px;background:#101622;border:1px solid var(--border);border-radius:8px">
      <span style="font-size:12px;color:var(--warn);font-weight:600" data-i18n="lblBatch">🔁 批量替换（IP/动漫专名一键统一）：</span>
      <input id="edFind" type="text" data-i18n-ph="edFindPh" placeholder="查找中文原词（如 魔力）" style="min-width:140px;flex:0.5" />
      <input id="edRepl" type="text" data-i18n-ph="edReplPh" placeholder="替换为（如 魔素）" style="min-width:140px;flex:0.5" />
      <button class="sec" onclick="runBatchReplace(true)" data-i18n="btnPreviewRepl">预览命中</button>
      <button class="aibtn" onclick="runBatchReplace(false)" data-i18n="btnApplyRepl">确认批量替换并保存</button>
    </div>
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <div id="edMeta" style="font-size:13px;color:var(--muted)" data-i18n="edMetaInit">请先选择或输入一个模组命名空间并点击「加载词条」。</div>
      <div class="row">
        <button class="sec" onclick="edPrevPage()" data-i18n="btnPrev">◀ 上一页</button>
        <button class="sec" onclick="edNextPage()" data-i18n="btnNext">下一页 ▶</button>
        <button class="okbtn" id="btnEdSave" onclick="saveEditorDirty()">💾 保存本页修改 (0)</button>
      </div>
    </div>
    <div class="scroll" style="max-height:400px;margin-top:10px">
      <table>
        <thead><tr><th style="width:24%" data-i18n="thKey">键名 (Key)</th><th style="width:22%" data-i18n="thEn">英文参考 (en_us)</th><th style="width:38%" id="thEdVal" data-i18n="thEdVal">中文译文（可直接修改）</th><th style="width:16%" data-i18n="thAct">来源 / 操作</th></tr></thead>
        <tbody id="edBody"><tr><td colspan="4" style="color:var(--muted)" data-i18n="emptyEd">尚未加载词条。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="edLog" class="log" data-i18n="logInitEd">提示：当目标输出为 zh_cn 时写入 packs/user_custom/；当目标输出为 zh_tw 时自动呈现台湾正体预览，且手动覆写独立写入 packs/user_custom_zh_tw/，绝不污染底库！</div>
  </section>

  <section id="tab-upgrade" class="card hidden">
    <h2 data-i18n="hUpgrade">独立翻译库检索与升级</h2>
    <div id="regStats" class="stats" style="margin-bottom:14px"></div>
    <div class="row" style="margin-bottom:12px">
      <button onclick="upgradeCfpa()" data-i18n="btnSyncCfpa">同步最新 CFPA 社区纯简中库（扩充 Tier 2）</button>
      <input id="ingestDir" type="text" data-i18n-ph="ingestPh" placeholder="本地已翻译好的 <namespace>.json 目录路径" />
      <select id="ingestTier">
        <option value="user_custom" data-i18n="optIngestUser">导入至用户/AI自定义库 (最高优先级)</option>
        <option value="tier1_curated" data-i18n="optIngestT1">导入至 Tier 1 精校库</option>
      </select>
      <button class="sec" onclick="ingestCurated()" data-i18n="btnIngest">校验并导入翻译库</button>
    </div>
    <div class="row" style="margin-bottom:10px">
      <input id="modSearch" type="search" data-i18n-ph="modSearchPh" placeholder="检索外部翻译库已支持的模组命名空间..." oninput="renderSupportedCatalog()" style="flex:1" />
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th data-i18n="thCatNs">已支持模组命名空间</th><th data-i18n="thTier">层级</th><th data-i18n="thCnt">词条数</th><th data-i18n="thSrc">来源</th></tr></thead>
        <tbody id="catBody"></tbody>
      </table>
    </div>
  </section>

  <section id="tab-glossary" class="card hidden">
    <h2 data-i18n="hGlossary">当前挂载翻译库的精校术语表与「不可机翻直翻」分流规则</h2>
    <h3 style="font-size:14px;color:var(--warn);margin:8px 0" data-i18n="hDisambig">⚠️ 一词多义分流规则（严禁机翻直翻）</h3>
    <div class="scroll" style="max-height:190px;margin-bottom:14px">
      <table>
        <thead><tr><th data-i18n="thPolyEn">英文多义词</th><th data-i18n="thPolyMap">按语境分流译法</th></tr></thead>
        <tbody id="disambigBody"></tbody>
      </table>
    </div>
    <div class="row" style="margin-bottom:10px">
      <input id="termSearch" type="search" data-i18n-ph="termSearchPh" placeholder="搜索 D&amp;D 5E / Minecraft 术语（支持按英文、中文、类别搜索）..." oninput="renderGlossary()" style="flex:1" />
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th data-i18n="thTermEn">英文原词</th><th data-i18n="thTermZh">标准中文译名</th><th data-i18n="thTermCat">类别 (复合key)</th><th data-i18n="thTermNote">状态 / 备注</th></tr></thead>
        <tbody id="gBody"></tbody>
      </table>
    </div>
  </section>
</main>
<script>
const APP_VER = '""" + __version__ + """';
const I18N = {
  zh_cn: {
    pageTitle: `MC 分离式汉化工作台 v${APP_VER}`,
    appTitle: 'MC 分离式汉化工作台（工具 / 翻译库解耦架构）',
    uiLangLabel: '🌐 界面语言',
    targetLocaleLabel: '🎯 汉化输出',
    optLocCn: '简体中文 (zh_cn)',
    optLocTw: '繁體中文・台灣正體 (zh_tw)',
    libLabel: '📚 当前挂载的独立翻译库：',
    libPh: '独立翻译库目录（如 ..\\\\mc-l10n-library）',
    btnPickLib: '📂 浏览切换翻译库',
    btnMountLib: '挂载并加载',
    btnRefreshCustom: '✅ 校验并刷新我的 AI 扩展库',
    tab1: '1. 定向资料夹汉化 + AI 任务导出',
    tab2: '2. 通用 FTB 任务书汉化 (1.16–1.21+)',
    tab3: '3. ✏️ 可视化词条编辑器',
    tab4: '4. 翻译库检索与升级 (Upgrade)',
    tab5: '5. 双精校术语库与 13 组分流规则',
    hApply: '定向资料夹 + 严格白名单（自动跳过已自带完整目标语言模组）',
    instPh: '选择或粘贴任意目标资料夹（完整整合包根目录，或仅含 .jar 的单独文件夹）',
    btnPickFolder: '📁 浏览选择资料夹',
    modeT1: '严格白名单：用户AI库 + Tier 1 精校库',
    modeAll: '扩展白名单：全部已验证库 (含 Tier 2 社区库)',
    modeUser: '仅我的 AI 自定义库 (packs/user_custom)',
    lblRec: '包含子文件夹',
    btnScan: '扫描此资料夹',
    btnPkgLocal: '在选定资料夹内生成汉化包 (.zip)',
    btnPkgInstall: '打包并安装启用（完整整合包）',
    btnExportAi: '🤖 为我的 AI 导出未收录模组待译任务包',
    hSup: '✅ 已验证支持且缺目标语言（将补充汉化）',
    hUnsup: '⏭️ 未收录模组（已跳过；可点上方紫色按钮导出给你的 AI 扩展入库）',
    thNs: '命名空间', thTier: '来源层', thMod: '所属 Mod', thTot: '总词条', thApplied: '本次补充词条', thMiss: '缺失条数', thStatus: '状态',
    emptyScan: '请先选定资料夹并点击「扫描此资料夹」。',
    emptyData: '暂无数据。',
    logInitApply: '就绪：支持简体中文 (zh_cn) 与台湾正体 (zh_tw) 双目标语言；选择 zh_tw 时将逐模组独立核对 lang/zh_tw.json，避免自带简中却缺繁中时漏翻！',
    hFtb: '通用 FTB Quests 任务书汉化引擎（自动兼容 1.16–1.20 内联 SNBT 与 1.21+ 原生多语言 lang/）',
    ftbInstPh: '选择或粘贴含 FTB Quests 的整合包根目录（如 ATM10 或 Otherworld）',
    btnPickFtb: '📁 选择整合包',
    ftbChPh: '可选：按章节名过滤（如 aether）',
    btnFtbScan: '扫描任务书缺口',
    btnFtbExport: '🤖 导出带「游戏内真实物品名对齐」的 FTB AI 任务包',
    btnFtbCn2Tw: '🔄 现有 lang/zh_cn 一键精校转为台湾正体 (lang/zh_tw)',
    ftbTrPh: 'AI 翻译完成后的 translated_ftb 目录（留空则仅应用句库记忆复用）',
    btnFtbApply: '✅ 校验并安全写入任务书（自动备份 + 存入句库记忆）',
    thFtbFile: '任务章节 / 文件', thFtbHas: '已有译文', thFtbTm: '句库记忆可复用', thFtbMiss: '仍缺待译',
    emptyFtb: '请先选定整合包并点击「扫描任务书缺口」。',
    logInitFtb: '特性：1.21+ 直接无损写入 lang/zh_cn/ 或 lang/zh_tw/（不改原任务逻辑，可随时切换语言）；支持把已有简中任务书一键转为台湾正体（自动替换狱髓/终界龙/界伏盒/生态域等官方译名）！',
    hEditor: '✏️ 可视化词条编辑器（零 AI 精细校对 · 仅写入 user_custom / user_custom_zh_tw 绝不污染底库）',
    edNsPh: '选择或输入模组命名空间（如 otherworldorigins / distanthorizons / mekanism）',
    edSearchPh: '筛选键名 / 英文 / 中文...',
    lblOnlyCustom: '仅看已自定义覆写',
    btnLoadEd: '加载词条',
    edRefPh: '可选：关联整合包或 mods 资料夹以并排显示英文原词 en_us（留空则直接编辑翻译库）',
    btnPickEdRef: '📁 关联英文源目录',
    lblBatch: '🔁 批量替换（IP/动漫专名一键统一）：',
    edFindPh: '查找中文原词（如 魔力）',
    edReplPh: '替换为（如 魔素）',
    btnPreviewRepl: '预览命中',
    btnApplyRepl: '确认批量替换并保存',
    edMetaInit: '请先选择或输入一个模组命名空间并点击「加载词条」。',
    btnPrev: '◀ 上一页', btnNext: '下一页 ▶',
    thKey: '键名 (Key)', thEn: '英文参考 (en_us)', thEdVal: '中文译文（可直接修改）', thAct: '来源 / 操作',
    emptyEd: '尚未加载词条。',
    logInitEd: '提示：当目标输出为 zh_cn 时写入 packs/user_custom/；当目标输出为 zh_tw 时自动呈现台湾正体预览，且手动覆写独立写入 packs/user_custom_zh_tw/，绝不污染底库！',
    hUpgrade: '独立翻译库检索与升级',
    btnSyncCfpa: '同步最新 CFPA 社区纯简中库（扩充 Tier 2）',
    ingestPh: '本地已翻译好的 <namespace>.json 目录路径',
    optIngestUser: '导入至用户/AI自定义库 (最高优先级)',
    optIngestT1: '导入至 Tier 1 精校库',
    btnIngest: '校验并导入翻译库',
    modSearchPh: '检索外部翻译库已支持的模组命名空间...',
    thCatNs: '已支持模组命名空间', thCnt: '词条数', thSrc: '来源',
    hGlossary: '当前挂载翻译库的精校术语表与「不可机翻直翻」分流规则',
    hDisambig: '⚠️ 一词多义分流规则（严禁机翻直翻）',
    thPolyEn: '英文多义词', thPolyMap: '按语境分流译法',
    termSearchPh: '搜索 D&D 5E / Minecraft 术语（支持按英文、中文、类别搜索）...',
    thTermEn: '英文原词', thTermZh: '标准中文译名', thTermCat: '类别 (复合key)', thTermNote: '状态 / 备注',
    saveBtnPrefix: '💾 保存本页修改',
    resetBtn: '↩️恢复',
    skippedBadge: '已跳过'
  },
  zh_tw: {
    pageTitle: `MC 分離式漢化工作台 v${APP_VER}`,
    appTitle: 'MC 分離式漢化工作台（工具 / 翻譯庫解耦架構）',
    uiLangLabel: '🌐 介面語言',
    targetLocaleLabel: '🎯 漢化輸出',
    optLocCn: '簡體中文 (zh_cn)',
    optLocTw: '繁體中文・台灣正體 (zh_tw)',
    libLabel: '📚 目前掛載的獨立翻譯庫：',
    libPh: '獨立翻譯庫目錄（如 ..\\\\mc-l10n-library）',
    btnPickLib: '📂 瀏覽切換翻譯庫',
    btnMountLib: '掛載並載入',
    btnRefreshCustom: '✅ 校驗並重新整理我的 AI 擴充庫',
    tab1: '1. 定向資料夾漢化 + AI 任務匯出',
    tab2: '2. 通用 FTB 任務書漢化 (1.16–1.21+)',
    tab3: '3. ✏️ 視覺化詞條編輯器',
    tab4: '4. 翻譯庫檢索與升級 (Upgrade)',
    tab5: '5. 雙精校術語庫與 13 組分流規則',
    hApply: '定向資料夾 + 嚴格白名單（自動跳過已內建完整目標語言模組）',
    instPh: '選擇或貼上任意目標資料夾（完整整合包根目錄，或僅含 .jar 的獨立資料夾）',
    btnPickFolder: '📁 瀏覽選擇資料夾',
    modeT1: '嚴格白名單：使用者AI庫 + Tier 1 精校庫',
    modeAll: '擴充白名單：全部已驗證庫 (含 Tier 2 社群庫)',
    modeUser: '僅我的 AI 自訂庫 (packs/user_custom)',
    lblRec: '包含子資料夾',
    btnScan: '掃描此資料夾',
    btnPkgLocal: '在選定資料夾內產生漢化包 (.zip)',
    btnPkgInstall: '打包並安裝啟用（完整整合包）',
    btnExportAi: '🤖 為我的 AI 匯出未收錄模組待譯任務包',
    hSup: '✅ 已驗證支援且缺目標語言（將補充漢化）',
    hUnsup: '⏭️ 未收錄模組（已跳過；可點上方紫色按鈕匯出給你的 AI 擴充入庫）',
    thNs: '命名空間', thTier: '來源層', thMod: '所屬 Mod', thTot: '總詞條', thApplied: '本次補充詞條', thMiss: '缺失條數', thStatus: '狀態',
    emptyScan: '請先選定資料夾並點擊「掃描此資料夾」。',
    emptyData: '暫無資料。',
    logInitApply: '就緒：支援簡體中文 (zh_cn) 與台灣正體 (zh_tw) 雙目標語言；選擇 zh_tw 時將逐模組獨立核對 lang/zh_tw.json，避免只內建簡中卻缺繁中時漏翻！',
    hFtb: '通用 FTB Quests 任務書漢化引擎（自動相容 1.16–1.20 內聯 SNBT 與 1.21+ 原生多語言 lang/）',
    ftbInstPh: '選擇或貼上含 FTB Quests 的整合包根目錄（如 ATM10 或 Otherworld）',
    btnPickFtb: '📁 選擇整合包',
    ftbChPh: '選填：依章節名篩選（如 aether）',
    btnFtbScan: '掃描任務書缺口',
    btnFtbExport: '🤖 匯出帶「遊戲內真實物品名對齊」的 FTB AI 任務包',
    btnFtbCn2Tw: '🔄 現有 lang/zh_cn 一鍵精校轉為台灣正體 (lang/zh_tw)',
    ftbTrPh: 'AI 翻譯完成後的 translated_ftb 目錄（留空則僅套用句庫記憶復用）',
    btnFtbApply: '✅ 校驗並安全寫入任務書（自動備份 + 存入句庫記憶）',
    thFtbFile: '任務章節 / 檔案', thFtbHas: '已有譯文', thFtbTm: '句庫記憶可復用', thFtbMiss: '仍缺待譯',
    emptyFtb: '請先選定整合包並點擊「掃描任務書缺口」。',
    logInitFtb: '特性：1.21+ 直接無損寫入 lang/zh_cn/ 或 lang/zh_tw/（不改原任務邏輯，可隨時切換語言）；支援把已有簡中任務書一鍵轉為台灣正體（自動套用獄髓/終界龍/界伏盒/生態域等官方譯名）！',
    hEditor: '✏️ 視覺化詞條編輯器（零 AI 精細校對 · 僅寫入 user_custom / user_custom_zh_tw 絕不污染底庫）',
    edNsPh: '選擇或輸入模組命名空間（如 otherworldorigins / distanthorizons / mekanism）',
    edSearchPh: '篩選鍵名 / 英文 / 中文...',
    lblOnlyCustom: '僅看已自訂覆寫',
    btnLoadEd: '載入詞條',
    edRefPh: '選填：關聯整合包或 mods 資料夾以並排顯示英文原詞 en_us（留空則直接編輯翻譯庫）',
    btnPickEdRef: '📁 關聯英文源目錄',
    lblBatch: '🔁 批次取代（IP/動漫專名一鍵統一）：',
    edFindPh: '尋找中文原詞（如 魔力）',
    edReplPh: '取代為（如 魔素）',
    btnPreviewRepl: '預覽命中',
    btnApplyRepl: '確認批次取代並儲存',
    edMetaInit: '請先選擇或輸入一個模組命名空間並點擊「載入詞條」。',
    btnPrev: '◀ 上一頁', btnNext: '下一頁 ▶',
    thKey: '鍵名 (Key)', thEn: '英文參考 (en_us)', thEdVal: '中文譯文（可直接修改）', thAct: '來源 / 操作',
    emptyEd: '尚未載入詞條。',
    logInitEd: '提示：目標輸出為 zh_cn 時寫入 packs/user_custom/；目標輸出為 zh_tw 時自動呈現台灣正體預覽，手動覆寫獨立寫入 packs/user_custom_zh_tw/，絕不污染底庫！',
    hUpgrade: '獨立翻譯庫檢索與升級',
    btnSyncCfpa: '同步最新 CFPA 社群純簡中庫（擴充 Tier 2）',
    ingestPh: '本機已翻譯好的 <namespace>.json 目錄路徑',
    optIngestUser: '匯入至使用者/AI自訂庫 (最高優先級)',
    optIngestT1: '匯入至 Tier 1 精校庫',
    btnIngest: '校驗並匯入翻譯庫',
    modSearchPh: '檢索外部翻譯庫已支援的模組命名空間...',
    thCatNs: '已支援模組命名空間', thCnt: '詞條數', thSrc: '來源',
    hGlossary: '目前掛載翻譯庫的精校術語表與「不可機翻直翻」分流規則',
    hDisambig: '⚠️ 一詞多義分流規則（嚴禁機翻直翻）',
    thPolyEn: '英文多義詞', thPolyMap: '依語境分流譯法',
    termSearchPh: '搜尋 D&D 5E / Minecraft 術語（支援依英文、中文、類別搜尋）...',
    thTermEn: '英文原詞', thTermZh: '標準中文譯名', thTermCat: '類別 (複合key)', thTermNote: '狀態 / 備註',
    saveBtnPrefix: '💾 儲存本頁修改',
    resetBtn: '↩️還原',
    skippedBadge: '已跳過'
  }
};

let uiLang = localStorage.getItem('mcl10n_ui_lang') || 'zh_cn';
let targetLocale = localStorage.getItem('mcl10n_target_locale') || 'zh_cn';
let glossaryData = {terms:[], disambiguation_rules:[]};
let catalogList = [];

function t(k){ return (I18N[uiLang] || I18N.zh_cn)[k] || k; }
function getTargetLocale(){ return document.getElementById('targetLocaleSel').value || 'zh_cn'; }
function applyUiLang(){
  document.documentElement.lang = uiLang === 'zh_tw' ? 'zh-TW' : 'zh-CN';
  document.title = t('pageTitle');
  document.getElementById('uiLangSel').value = uiLang;
  document.getElementById('targetLocaleSel').value = targetLocale;
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    if (I18N[uiLang][key] !== undefined) el.textContent = I18N[uiLang][key];
  });
  document.querySelectorAll('[data-i18n-ph]').forEach(el => {
    const key = el.getAttribute('data-i18n-ph');
    if (I18N[uiLang][key] !== undefined) el.placeholder = I18N[uiLang][key];
  });
  updateSaveBtn();
}
function setUiLang(lang){
  uiLang = lang === 'zh_tw' ? 'zh_tw' : 'zh_cn';
  localStorage.setItem('mcl10n_ui_lang', uiLang);
  applyUiLang();
  loadRegistry();
}
function onTargetLocaleChange(loc){
  targetLocale = loc === 'zh_tw' ? 'zh_tw' : 'zh_cn';
  localStorage.setItem('mcl10n_target_locale', targetLocale);
  updateSaveBtn();
  const label = targetLocale === 'zh_tw' ? '繁體中文・台灣正體 (zh_tw)' : '简体中文 (zh_cn)';
  log(`🎯 已切换汉化输出目标语言为：${label}`);
  if(edState.ns) loadEditorPage(0);
  if(!document.getElementById('tab-glossary').classList.contains('hidden')) loadGlossary();
}

function log(msg){ const el=document.getElementById('statusLog'); el.textContent = `[${new Date().toLocaleTimeString()}] ${msg}\\n` + el.textContent; }
async function api(path, body){
  const res = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
  const data = await res.json();
  if(!res.ok || data.error) throw new Error(data.error || res.statusText);
  return data;
}
function showTab(name){
  ['apply','ftb','editor','upgrade','glossary'].forEach(t => document.getElementById('tab-'+t).classList.toggle('hidden', t!==name));
  document.querySelectorAll('.tab').forEach((b,i) => b.classList.toggle('active', ['apply','ftb','editor','upgrade','glossary'][i]===name));
  if(name==='upgrade' || name==='editor') loadRegistry();
  if(name==='glossary') loadGlossary();
}
let edState = {ns: '', offset: 0, limit: 80, totalFiltered: 0, dirty: {}, rows: []};
function edLog(msg){ const el=document.getElementById('edLog'); el.textContent = `[${new Date().toLocaleTimeString()}] ${msg}\\n` + el.textContent; }
function updateSaveBtn(){
  const n = Object.keys(edState.dirty).length;
  const loc = getTargetLocale();
  const dst = loc === 'zh_tw' ? 'user_custom_zh_tw' : 'user_custom';
  const btn = document.getElementById('btnEdSave');
  if(btn) btn.textContent = `${t('saveBtnPrefix')} → ${dst} (${n})`;
}
async function pickEdRefDir(){
  const d = await api('/api/pick-folder', {title: '选择整合包或 mods 资料夹以读取英文原词'});
  if(d.path){ document.getElementById('edRefDir').value = d.path; edLog('已关联英文源目录: ' + d.path); if(edState.ns) loadEditorPage(0); }
}
async function loadEditorPage(offset){
  const ns = document.getElementById('edNs').value.trim();
  if(!ns) return alert(uiLang==='zh_tw'?'請先輸入或選擇一個模組命名空間':'请先输入或选择一个模组命名空间');
  const query = document.getElementById('edSearch').value.trim();
  const only_custom = document.getElementById('edOnlyCustom').checked;
  const source_folder = document.getElementById('edRefDir').value.trim();
  const target_locale = getTargetLocale();
  try {
    const d = await api('/api/editor/load', {namespace: ns, query, only_custom, source_folder, offset, limit: edState.limit, target_locale});
    edState = {ns, offset: d.offset, limit: d.limit, totalFiltered: d.filtered_count, dirty: {}, rows: d.rows};
    updateSaveBtn();
    const endIdx = Math.min(d.offset + d.rows.length, d.filtered_count);
    document.getElementById('edMeta').textContent = `${uiLang==='zh_tw'?'模組':'模组'}: ${ns} [${d.target_locale}] | ${uiLang==='zh_tw'?'總詞條':'总词条'} ${d.total_all_keys} | ${uiLang==='zh_tw'?'自訂覆寫':'已自定义覆写'} ${d.custom_keys_count} | ${uiLang==='zh_tw'?'篩選':'当前筛选'} ${d.filtered_count}（${d.filtered_count?d.offset+1:0}–${endIdx}）`;
    const esc = s => String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
    const tierBadge = (st) => {
      if(st==='user_custom_zh_tw') return '<span class="pill pill-tw">自訂繁中</span>';
      if(st==='user_custom') return '<span class="pill pill-ai">自定义</span>';
      if(st==='tier1_curated') return '<span class="pill pill-ok">Tier 1</span>';
      if(st==='tier2_cfpa_verified') return '<span class="pill pill-ok">Tier 2</span>';
      return '<span class="pill pill-skip">EN</span>';
    };
    document.getElementById('edBody').innerHTML = d.rows.map((r, i) => `
      <tr id="ed-row-${i}">
        <td style="word-break:break-all;font-family:Consolas,monospace;font-size:12px">${esc(r.key)}</td>
        <td style="color:var(--muted);font-size:12px;word-break:break-word">${esc(r.en || '—')}</td>
        <td><input type="text" value="${esc(r.effective_zh)}" style="width:100%;min-width:180px" data-key="${esc(r.key)}" oninput="onEdInput(this)" /></td>
        <td>
          ${tierBadge(r.source_tier)}
          ${r.has_custom ? `<button class="sec" style="padding:3px 7px;font-size:11px;margin-left:4px" onclick="resetSingleKey('${esc(r.key)}')">${t('resetBtn')}</button>` : ''}
        </td>
      </tr>
    `).join('') || '<tr><td colspan="4" style="color:var(--muted)">—</td></tr>';
    edLog(`已加载 ${ns} [${d.target_locale}]（共 ${d.filtered_count} 条匹配，本页 ${d.rows.length} 条）。`);
  } catch(e){ edLog('加载失败: ' + e.message); alert(e.message); }
}
function onEdInput(el){
  const k = el.getAttribute('data-key');
  edState.dirty[k] = el.value;
  el.style.borderColor = 'var(--purple)';
  updateSaveBtn();
}
function edPrevPage(){ if(edState.offset > 0) loadEditorPage(Math.max(0, edState.offset - edState.limit)); }
function edNextPage(){ if(edState.offset + edState.limit < edState.totalFiltered) loadEditorPage(edState.offset + edState.limit); }
async function saveEditorDirty(){
  const keys = Object.keys(edState.dirty);
  if(!keys.length) return alert(uiLang==='zh_tw'?'目前頁面沒有尚未儲存的修改':'当前页没有尚未保存的修改');
  const source_folder = document.getElementById('edRefDir').value.trim();
  const target_locale = getTargetLocale();
  try {
    const d = await api('/api/editor/save', {namespace: edState.ns, updates: edState.dirty, resets: [], source_folder, target_locale});
    const folder = target_locale === 'zh_tw' ? 'packs/user_custom_zh_tw' : 'packs/user_custom';
    edLog(`💾 保存完成 [${d.target_locale}]：成功写入 ${d.saved_count} 条至 ${folder}/${edState.ns}.json；拦截异常 ${d.rejected.length} 条。` + (d.rejected.length ? ' 明细: ' + JSON.stringify(d.rejected) : ''));
    if(d.rejected.length) alert(uiLang==='zh_tw'?'部分詞條未通過繁簡/佔位符校驗，詳見下方日誌。':'部分词条未通过繁简/占位符校验，详见下方日志。');
    await loadEditorPage(edState.offset);
    await loadRegistry();
  } catch(e){ edLog('保存失败: ' + e.message); alert(e.message); }
}
async function resetSingleKey(key){
  try {
    const target_locale = getTargetLocale();
    await api('/api/editor/save', {namespace: edState.ns, updates: {}, resets: [key], target_locale});
    edLog(`↩️ 已将 ${key} [${target_locale}] 恢复为底库默认译文。`);
    await loadEditorPage(edState.offset);
    await loadRegistry();
  } catch(e){ edLog('恢复失败: ' + e.message); alert(e.message); }
}
async function runBatchReplace(previewOnly){
  const ns = document.getElementById('edNs').value.trim();
  const find_text = document.getElementById('edFind').value;
  const replace_text = document.getElementById('edRepl').value;
  const source_folder = document.getElementById('edRefDir').value.trim();
  const target_locale = getTargetLocale();
  if(!ns || !find_text) return alert(uiLang==='zh_tw'?'請先指定模組命名空間與尋找文字':'请先指定模组命名空间与查找文本');
  try {
    const d = await api('/api/editor/batch-replace', {namespace: ns, find_text, replace_text, preview_only: previewOnly, source_folder, target_locale});
    if(previewOnly){
      const sampleText = (d.samples||[]).slice(0,8).map(s => `  ${s.key}: "${s.before}" => "${s.after}"`).join('\\n');
      edLog(`🔍 预览结果 [${d.target_locale}]：在 ${ns} 中共命中 ${d.matched_count} 条包含「${find_text}」的词条：\\n${sampleText || '（无命中）'}`);
    } else {
      edLog(`✅ 批量替换完成 [${d.target_locale}]：共命中 ${d.matched_count} 条，成功保存 ${d.saved_count} 条（拦截 ${(d.rejected||[]).length} 条）。`);
      await loadEditorPage(0);
      await loadRegistry();
    }
  } catch(e){ edLog('批量替换失败: ' + e.message); alert(e.message); }
}
function ftbLog(msg){ const el=document.getElementById('ftbLog'); el.textContent = `[${new Date().toLocaleTimeString()}] ${msg}\\n` + el.textContent; }
async function pickFtbFolder(){
  const d = await api('/api/pick-folder', {title: '选择含 FTB Quests 的整合包根目录'});
  if(d.path){ document.getElementById('ftbInst').value = d.path; ftbLog('已选定整合包: ' + d.path); }
}
async function runFtbScan(){
  const inst = document.getElementById('ftbInst').value.trim();
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇整合包目錄':'请先选择整合包目录');
  ftbLog(`正在扫描 FTB Quests [${target_locale}] 架构与各章节缺口...`);
  try {
    const d = await api('/api/ftb-scan', {instance: inst, target_locale});
    document.getElementById('ftbStats').innerHTML = `
      <div class="stat"><div class="label">FTB Quests (${d.target_locale})</div><div class="val" style="font-size:15px">${d.layout==='lang_v21'?'1.21+ lang/':'inline_legacy'}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'章節 / 總詞條':'章节 / 总词条'}</div><div class="val">${d.files_total} / ${d.entries_total}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'已有譯文 + 句庫復用':'已有译文 + 句库复用'}</div><div class="val ok">${d.already_zh} + ${d.tm_reusable} (${d.coverage_pct}%)</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'實缺待譯詞條':'实缺待译词条'}</div><div class="val warn">${d.missing_entries}</div></div>
    `;
    document.getElementById('ftbBody').innerHTML = (d.chapters||[]).map(c => `
      <tr><td><code>${c.file}</code></td><td>${c.total}</td><td class="ok">${c.already_zh}</td><td class="purp">${c.tm_reusable}</td><td class="${c.missing>0?'warn':'ok'}">${c.missing}</td></tr>
    `).join('') || '<tr><td colspan="5">—</td></tr>';
    let hint = '';
    if(d.target_locale==='zh_tw' && d.has_zh_cn_files > 0) hint = `（检测到 ${d.has_zh_cn_files} 个 lang/zh_cn 文件，可点橙色按钮一键精校转为台湾正体 lang/zh_tw！）`;
    ftbLog(`扫描完成 (${d.layout} / ${d.target_locale})：总计 ${d.entries_total} 条，已有 ${d.already_zh}，句库复用 ${d.tm_reusable}，实缺 ${d.missing_entries} 条。${hint}`);
  } catch(e){ ftbLog('错误: ' + e.message); alert(e.message); }
}
async function runFtbCn2Tw(){
  const inst = document.getElementById('ftbInst').value.trim();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇整合包目錄':'请先选择整合包目录');
  ftbLog('正在将 lang/zh_cn/ 精校转换为台湾正体 lang/zh_tw/（含台湾官方 MC 词库覆写）...');
  try {
    const d = await api('/api/ftb-cn2tw', {instance: inst, overwrite: false});
    ftbLog(`✅ 一键转换完成 (${d.tw_engine})：写入 ${d.converted_files} 文件 / ${d.converted_entries} 条 -> ${d.tw_dir}`);
    document.getElementById('targetLocaleSel').value = 'zh_tw';
    targetLocale = 'zh_tw';
    await runFtbScan();
  } catch(e){ ftbLog('转换失败: ' + e.message); alert(e.message); }
}
async function runFtbExportAi(){
  const inst = document.getElementById('ftbInst').value.trim();
  const chapter = document.getElementById('ftbChapterFilter').value.trim();
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇整合包目錄':'请先选择整合包目录');
  ftbLog(`正在生成 FTB AI 任务包 [${target_locale}]（含真实 JEI 物品名对齐）...`);
  try {
    const d = await api('/api/ftb-export-ai', {instance: inst, chapter, target_locale});
    document.getElementById('ftbTrDir').value = d.out_dir + '\\\\translated_ftb';
    ftbLog(`🤖 导出完成 [${d.target_locale}]：${d.out_dir}（${d.files_exported} 章节 / ${d.keys_exported} 条待译；注入 ${d.grounding_items_matched} 条游戏内真实物品名）。`);
  } catch(e){ ftbLog('导出失败: ' + e.message); alert(e.message); }
}
async function runFtbApply(){
  const inst = document.getElementById('ftbInst').value.trim();
  const trDir = document.getElementById('ftbTrDir').value.trim();
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇整合包目錄':'请先选择整合包目录');
  try {
    const d = await api('/api/ftb-apply', {instance: inst, translated_dir: trDir, target_locale});
    ftbLog(`✅ 写入完成 (${d.layout} / ${d.target_locale})：更新 ${d.patched_files} 文件 / ${d.applied_entries} 条；拦截 ${d.rejected_count}；句库累计 ${d.tm_total_entries} 条。` + (d.rollback_script ? ` 回滚: ${d.rollback_script}` : ''));
    await runFtbScan();
  } catch(e){ ftbLog('应用失败: ' + e.message); alert(e.message); }
}
async function loadRegistry(){
  try {
    const d = await api('/api/registry');
    const s = d.summary;
    document.getElementById('libPath').value = s.library_dir || '';
    const modW = uiLang==='zh_tw'?'模組':'模组';
    document.getElementById('regBadge').textContent = `v${APP_VER} · ${uiLang==='zh_tw'?'總計':'总计'} ${s.total_unique_namespaces} ${modW} (简中自定义 ${s.user_custom_namespaces} · 繁中自訂 ${s.user_custom_tw_namespaces||0})`;
    document.getElementById('regStats').innerHTML = `
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'使用者 / AI 自訂庫 (简/繁)':'用户 / 个人 AI 扩展库 (简/繁)'}</div><div class="val purp">${s.user_custom_namespaces} / ${s.user_custom_tw_namespaces||0}</div></div>
      <div class="stat"><div class="label">Tier 1 ${uiLang==='zh_tw'?'精校庫':'精校库'}</div><div class="val ok">${s.tier1_namespaces} ${modW} (${s.tier1_keys})</div></div>
      <div class="stat"><div class="label">Tier 2 ${uiLang==='zh_tw'?'社群驗證庫':'社区验证库'}</div><div class="val">${s.tier2_namespaces} ${modW}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'去重總支援 / 手冊':'去重总支持 / 手册'}</div><div class="val ok">${s.total_unique_namespaces} / ${s.verified_books}</div></div>
    `;
    catalogList = d.catalog || [];
    const dl = document.getElementById('edNsList');
    if(dl) dl.innerHTML = catalogList.map(x => `<option value="${x.namespace}"></option>`).join('');
    renderSupportedCatalog();
  } catch(e){ log('读取外部翻译库失败: ' + e.message); }
}
async function pickLibrary(){
  const d = await api('/api/pick-folder', {title: '选择独立翻译库目录（如 mc-l10n-library）'});
  if(d.path){ document.getElementById('libPath').value = d.path; await mountLibrary(); }
}
async function mountLibrary(){
  const p = document.getElementById('libPath').value.trim();
  if(!p) return alert('请填写翻译库目录');
  const d = await api('/api/use-library', {library_dir: p});
  log('已挂载外部翻译库: ' + d.library_dir);
  await loadRegistry();
}
async function refreshCustom(){
  const d = await api('/api/refresh-library', {});
  log(`自定义库刷新完成：简中 ${d.accepted_namespaces} 模组 (${d.total_keys} 条) | 繁中 ${d.accepted_tw_namespaces||0} 模组 (${d.total_tw_keys||0} 条) | 拦截 ${(d.rejected||[]).length + (d.rejected_tw||[]).length} 个。`);
  await loadRegistry();
}
function renderSupportedCatalog(){
  const q = (document.getElementById('modSearch').value||'').toLowerCase();
  const rows = catalogList.filter(x => !q || x.namespace.toLowerCase().includes(q) || (x.source||'').toLowerCase().includes(q)).slice(0, 200);
  document.getElementById('catBody').innerHTML = rows.map(r => `
    <tr><td><code>${r.namespace}</code></td><td><span class="pill ${r.tier.includes('繁')?'pill-tw':(r.tier.includes('AI')?'pill-ai':'pill-ok')}">${r.tier}</span></td><td>${r.keys}</td><td style="color:var(--muted)">${r.source||''}</td></tr>
  `).join('');
}
async function pickFolder(){
  const d = await api('/api/pick-folder', {title: '选择要定向汉化的资料夹（整合包或 mods 文件夹）'});
  if(d.path){ document.getElementById('instPath').value = d.path; log('已选定目标资料夹: ' + d.path); }
}
async function runStrictScan(){
  const inst = document.getElementById('instPath').value.trim();
  const mode = document.getElementById('modeSel').value;
  const recursive = document.getElementById('recChk').checked;
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇或填寫目標資料夾':'请先选择或填写目标资料夹');
  document.getElementById('btnMatch').disabled = true;
  try {
    const d = await api('/api/strict-scan', {instance: inst, mode, recursive, target_locale});
    const modW = uiLang==='zh_tw'?'個模組':'个模组';
    document.getElementById('stats').innerHTML = `
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'命中可補全':'白名单命中（将补充）'} [${d.target_locale}]</div><div class="val ok">${d.supported_mods_count} ${modW}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'將補充缺失詞條 / 手冊':'将补充缺失词条 / 手册'}</div><div class="val ok">${d.total_applied_keys} / ${d.total_applied_books}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'已內建完整':'已自带完整'} ${d.target_locale} (${uiLang==='zh_tw'?'自動跳過':'自动跳过'})</div><div class="val" style="color:var(--accent)">${d.already_localized_mods_count || 0} ${modW}</div></div>
      <div class="stat"><div class="label">${uiLang==='zh_tw'?'未收錄（可匯出給 AI）':'未收录（可导出给 AI）'}</div><div class="val warn">${d.unsupported_mods_count} ${modW}</div></div>
    `;
    document.getElementById('supBody').innerHTML = d.supported_rows.map(r => `
      <tr><td><code>${r.namespace}</code></td><td><span class="pill ${r.tier.includes('台湾')||r.tier.includes('繁')?'pill-tw':(r.tier.includes('AI')?'pill-ai':'pill-ok')}">${r.tier}</span></td><td style="color:var(--muted)">${(r.jars||[]).join(', ')}</td><td>${r.total_en}</td><td class="ok">${r.registry_applied}</td></tr>
    `).join('') || '<tr><td colspan="5">—</td></tr>';
    document.getElementById('unsupBody').innerHTML = d.unsupported_rows.map(r => `
      <tr><td><code>${r.namespace}</code></td><td style="color:var(--muted)">${(r.jars||[]).join(', ')}</td><td>${r.total_en}</td><td class="warn">${r.missing}</td><td><span class="pill pill-skip">${t('skippedBadge')}</span></td></tr>
    `).join('') || '<tr><td colspan="5" class="ok">100% Covered!</td></tr>';
    log(`扫描完成 [${d.target_locale}${d.tw_engine?' / '+d.tw_engine:''}]：需补充 ${d.supported_mods_count} 个模组 (${d.total_applied_keys} 条)，自动跳过已完整 ${d.target_locale} ${d.already_localized_mods_count} 个，未收录 ${d.unsupported_mods_count} 个。`);
  } catch(e){ log('错误: ' + e.message); alert(e.message); }
  finally { document.getElementById('btnMatch').disabled = false; }
}
async function runStrictPackage(install, outputInTarget){
  const inst = document.getElementById('instPath').value.trim();
  const mode = document.getElementById('modeSel').value;
  const recursive = document.getElementById('recChk').checked;
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇目標資料夾':'请先选择目标资料夹');
  try {
    const d = await api('/api/strict-package', {instance: inst, mode, recursive, install, output_in_target: !!outputInTarget, target_locale});
    log(`打包成功 [${d.target_locale}]：${d.output_zip}（${d.namespaces} 命名空间 / ${d.lang_keys} 词条 / ${d.extra_assets} 手册）` + (d.installed ? `；已安装启用 (${d.installed.language_set})，回滚脚本：${d.installed.rollback_script}` : ''));
  } catch(e){ log('错误: ' + e.message); alert(e.message); }
}
async function exportAiTask(){
  const inst = document.getElementById('instPath').value.trim();
  const mode = document.getElementById('modeSel').value;
  const recursive = document.getElementById('recChk').checked;
  const target_locale = getTargetLocale();
  if(!inst) return alert(uiLang==='zh_tw'?'請先選擇目標資料夾':'请先选择目标资料夹');
  try {
    const d = await api('/api/export-ai-task', {instance: inst, mode, recursive, target_locale});
    log(`🤖 AI 任务包已生成 [${d.target_locale}]：${d.out_dir}（含 ${d.mods_exported} 个待译模组 / ${d.total_missing_keys} 条缺失词条 + PROMPT_FOR_YOUR_AI.md）。输出目录：${d.target_user_custom_dir}`);
  } catch(e){ log('导出失败: ' + e.message); alert(e.message); }
}
async function upgradeCfpa(){
  const d = await api('/api/upgrade-cfpa', {});
  log(`Tier 2 社区库已更新：${d.namespaces_verified} 模组 / ${d.keys_verified} 词条。`);
  await loadRegistry();
}
async function ingestCurated(){
  const dir = document.getElementById('ingestDir').value.trim();
  const target_tier = document.getElementById('ingestTier').value;
  if(!dir) return alert('请填写待导入目录');
  const d = await api('/api/ingest-curated', {from_dir: dir, target_tier});
  log(`已导入 ${d.tier}：${d.namespaces_ingested} 模组 / ${d.total_keys} 词条。`);
  await loadRegistry();
}
async function loadGlossary(){
  const loc = getTargetLocale();
  glossaryData = await api('/api/glossary?locale=' + encodeURIComponent(loc));
  document.getElementById('disambigBody').innerHTML = (glossaryData.disambiguation_rules||[]).map(r => `
    <tr><td><b>${r.en}</b></td><td>${r.context_mapping}</td></tr>
  `).join('');
  renderGlossary();
}
function renderGlossary(){
  const q = (document.getElementById('termSearch').value||'').toLowerCase();
  const rows = (glossaryData.terms||[]).filter(t => !q || t.en.toLowerCase().includes(q) || t.zh_cn.includes(q) || (t.category||'').toLowerCase().includes(q));
  document.getElementById('gBody').innerHTML = rows.map(t => `
    <tr><td><b>${t.en}</b></td><td class="ok">${t.zh_cn}</td><td>${t.category||''}</td><td style="color:var(--muted)">${t.note||''}</td></tr>
  `).join('');
}
applyUiLang();
loadRegistry();
</script>
</body>
</html>
"""


class WorkbenchHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _send_json(self, obj: dict, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/api/registry":
            reg = VerifiedModRegistry()
            tiers = reg.index.get("tiers", {})
            utw = tiers.get("user_custom_zh_tw", {}).get("namespaces", {})
            u = tiers.get("user_custom", {}).get("namespaces", {})
            t1 = tiers.get("tier1_curated", {}).get("namespaces", {})
            t2 = tiers.get("tier2_cfpa_verified", {}).get("namespaces", {})
            catalog = []
            for ns in sorted(set(utw.keys()) | set(u.keys()) | set(t1.keys()) | set(t2.keys())):
                if ns in utw:
                    catalog.append({"namespace": ns, "tier": "用户/AI自定义繁中", **utw[ns]})
                elif ns in u:
                    catalog.append({"namespace": ns, "tier": "用户/AI自定义", **u[ns]})
                elif ns in t1:
                    catalog.append({"namespace": ns, "tier": "Tier 1 精校", **t1[ns]})
                else:
                    catalog.append({"namespace": ns, "tier": "Tier 2 社区已验证", **t2[ns]})
            self._send_json({"summary": reg.summary(), "catalog": catalog})
        elif parsed.path == "/api/glossary":
            qs = parse_qs(parsed.query)
            loc = normalize_locale((qs.get("locale") or ["zh_cn"])[0])
            reg = VerifiedModRegistry()
            g = reg.load_glossaries()
            rules = g.disambiguation_rules
            terms = g.terms
            if loc == "zh_tw":
                tw = reg.get_tw_converter()
                rules = [{"en": r["en"], "context_mapping": tw.convert(r.get("context_mapping", ""))} for r in rules]
                terms = [
                    {
                        **item,
                        "zh_cn": tw.convert(item.get("zh_cn", "")),
                        "note": tw.convert(item.get("note", "")),
                    }
                    for item in terms
                ]
            self._send_json({"meta": g.meta, "locale": loc, "disambiguation_rules": rules, "terms": terms})
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            payload = self._read_json()
            if parsed.path == "/api/pick-folder":
                chosen = _open_native_folder_dialog(payload.get("title", "选择资料夹"))
                return self._send_json({"path": chosen})

            if parsed.path == "/api/use-library":
                lib_dir = payload.get("library_dir", "").strip()
                if not os.path.isdir(lib_dir):
                    return self._send_json({"error": f"翻译库目录不存在: {lib_dir}"}, 400)
                saved = save_toolkit_library_path(lib_dir)
                return self._send_json({"library_dir": saved})

            if parsed.path == "/api/refresh-library":
                reg = VerifiedModRegistry()
                return self._send_json(reg.refresh_user_custom())

            if parsed.path == "/api/strict-scan":
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc)
                res.pop("matched_lang", None)
                res.pop("matched_books", None)
                return self._send_json(res)

            if parsed.path == "/api/strict-package":
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                output_in_target = bool(payload.get("output_in_target", False))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc)
                safe_name = (scan.modpack_name or os.path.basename(inst) or "SelectedFolder").replace(" ", "_")
                suffix = loc.upper()
                out_zip = (
                    os.path.join(inst, f"{safe_name}-Verified-{suffix}.zip")
                    if output_in_target
                    else os.path.join(ROOT_DIR, "workspace", "dist", f"{safe_name}-Verified-{suffix}.zip")
                )
                desc = (
                    f"已驗證模組繁體中文（台灣正體）漢化包 ({mode})"
                    if loc == "zh_tw"
                    else f"已验证模组简体中文汉化包 ({mode})"
                )
                info = build_resource_pack(
                    out_zip,
                    lang_files=res["matched_lang"],
                    extra_assets=res["matched_books"],
                    mc_version=scan.mc_version or "1.20.1",
                    description=desc,
                    target_locale=loc,
                )
                if payload.get("install") and os.path.isfile(os.path.join(inst, "options.txt")):
                    info["installed"] = install_resource_pack_and_enable(inst, out_zip, target_locale=loc)
                return self._send_json(info)

            if parsed.path == "/api/export-ai-task":
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "all_verified")
                recursive = bool(payload.get("recursive", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                safe_name = (scan.modpack_name or os.path.basename(inst) or "SelectedFolder").replace(" ", "_")
                out_dir = os.path.join(ROOT_DIR, "workspace", "ai_tasks", f"{safe_name}_{loc}")
                return self._send_json(reg.export_ai_task_bundle(scan, out_dir, mode=mode, target_locale=loc))

            if parsed.path == "/api/editor/load":
                ns = payload.get("namespace", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not ns:
                    return self._send_json({"error": "请指定模组命名空间"}, 400)
                reg = VerifiedModRegistry()
                en_ref: dict[str, str] = {}
                src_dir = payload.get("source_folder", "").strip()
                if src_dir and os.path.isdir(src_dir):
                    sc = scan_target_folder(src_dir, recursive=True)
                    en_ref = dict(sc.mod_en.get(ns, {}))
                    if ns in sc.rp_en:
                        en_ref.update(sc.rp_en[ns])
                return self._send_json(reg.load_namespace_for_editor(
                    ns,
                    en_reference=en_ref,
                    query=payload.get("query", ""),
                    only_custom=bool(payload.get("only_custom", False)),
                    offset=int(payload.get("offset", 0)),
                    limit=int(payload.get("limit", 80)),
                    target_locale=loc,
                ))

            if parsed.path == "/api/editor/save":
                ns = payload.get("namespace", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not ns:
                    return self._send_json({"error": "请指定模组命名空间"}, 400)
                reg = VerifiedModRegistry()
                en_ref = {}
                src_dir = payload.get("source_folder", "").strip()
                if src_dir and os.path.isdir(src_dir):
                    sc = scan_target_folder(src_dir, recursive=True)
                    en_ref = dict(sc.mod_en.get(ns, {}))
                return self._send_json(reg.save_user_custom_edits(
                    ns,
                    updates=payload.get("updates", {}),
                    resets=payload.get("resets", []),
                    en_reference=en_ref,
                    target_locale=loc,
                ))

            if parsed.path == "/api/editor/batch-replace":
                ns = payload.get("namespace", "").strip()
                find_text = payload.get("find_text", "")
                replace_text = payload.get("replace_text", "")
                preview_only = bool(payload.get("preview_only", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not ns or not find_text:
                    return self._send_json({"error": "请指定命名空间与查找文本"}, 400)
                reg = VerifiedModRegistry()
                en_ref = {}
                src_dir = payload.get("source_folder", "").strip()
                if src_dir and os.path.isdir(src_dir):
                    sc = scan_target_folder(src_dir, recursive=True)
                    en_ref = dict(sc.mod_en.get(ns, {}))
                return self._send_json(reg.batch_replace_namespace(
                    ns,
                    find_text,
                    replace_text,
                    preview_only=preview_only,
                    en_reference=en_ref,
                    target_locale=loc,
                ))

            if parsed.path == "/api/ftb-scan":
                inst = payload.get("instance", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                res = scan_ftb_quests(inst, reg, target_locale=loc)
                res.pop("missing_by_file", None)
                res.pop("tm_hits_by_file", None)
                return self._send_json(res)

            if parsed.path == "/api/ftb-cn2tw":
                inst = payload.get("instance", "").strip()
                overwrite = bool(payload.get("overwrite", False))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(convert_ftb_cn_to_tw(inst, reg, overwrite_existing_tw=overwrite))

            if parsed.path == "/api/ftb-export-ai":
                inst = payload.get("instance", "").strip()
                chapter = payload.get("chapter", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                safe = (os.path.basename(inst) or "Modpack").replace(" ", "_")
                out_dir = os.path.join(ROOT_DIR, "workspace", "ftb_ai_tasks", f"{safe}_{loc}")
                return self._send_json(export_ftb_ai_task_bundle(inst, out_dir, reg, chapter_filter=chapter, target_locale=loc))

            if parsed.path == "/api/ftb-apply":
                inst = payload.get("instance", "").strip()
                tr_dir = payload.get("translated_dir", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(apply_ftb_translations(inst, tr_dir, reg, save_to_tm=True, target_locale=loc))

            if parsed.path == "/api/upgrade-cfpa":
                reg = VerifiedModRegistry()
                return self._send_json(reg.upgrade_from_cfpa(CACHE_DIR, download_missing=True))

            if parsed.path == "/api/ingest-curated":
                from_dir = payload.get("from_dir", "").strip()
                target_tier = payload.get("target_tier", "user_custom")
                if not os.path.isdir(from_dir):
                    return self._send_json({"error": f"目录不存在: {from_dir}"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(reg.ingest_curated_dir(from_dir, target_tier=target_tier))

            self._send_json({"error": "Unknown API endpoint"}, 404)
        except Exception as e:
            self._send_json({"error": str(e)}, 500)


def run_server(host: str = "127.0.0.1", port: int = 8765, *, open_browser: bool = True) -> None:
    server = ThreadingHTTPServer((host, port), WorkbenchHandler)
    url = f"http://{host}:{port}/"
    print(f"MC 分离式汉化工作台 v{__version__} 已启动: {url} (挂载库: {resolve_default_library_dir()})")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        server.server_close()
