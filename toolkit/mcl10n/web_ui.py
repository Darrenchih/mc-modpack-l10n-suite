"""Zero-dependency local Web Workbench v3.0 — Decoupled Engine + External AI-Extensible Library."""

from __future__ import annotations

import json
import os
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import __version__
from .ftbquests import apply_ftb_translations, export_ftb_ai_task_bundle, scan_ftb_quests
from .packager import build_resource_pack, install_resource_pack_and_enable
from .registry import VerifiedModRegistry, resolve_default_library_dir, save_toolkit_library_path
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
<title>MC 分离式已验证汉化工作台 v""" + __version__ + """</title>
<style>
  :root {
    --bg: #0f131a; --card: #171d27; --border: #283244;
    --text: #e6edf3; --muted: #94a3b8; --accent: #38bdf8;
    --ok: #34d399; --warn: #fbbf24; --err: #f87171; --purple: #a78bfa;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }
  header { padding: 16px 26px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; background: #121721; }
  header h1 { margin: 0; font-size: 18px; }
  .badge { background: rgba(52,211,153,.14); color: var(--ok); border: 1px solid rgba(52,211,153,.35); padding: 4px 11px; border-radius: 999px; font-size: 12px; }
  main { max-width: 1260px; margin: 18px auto; padding: 0 20px 60px; display: grid; gap: 16px; }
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
  button:disabled { opacity: .5; cursor: not-allowed; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-top: 14px; }
  .stat { background: #10151f; border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; }
  .stat .label { color: var(--muted); font-size: 12px; }
  .stat .val { font-size: 20px; font-weight: 700; margin-top: 4px; }
  .ok { color: var(--ok); } .warn { color: var(--warn); } .err { color: var(--err); } .purp { color: var(--purple); }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }
  .pill-ok { background: rgba(52,211,153,.15); color: var(--ok); }
  .pill-ai { background: rgba(167,139,250,.18); color: var(--purple); }
  .pill-skip { background: rgba(251,191,36,.15); color: var(--warn); }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }
  th, td { border-bottom: 1px solid var(--border); padding: 8px 10px; text-align: left; }
  th { color: var(--muted); font-weight: 600; background: #121822; position: sticky; top: 0; }
  .scroll { max-height: 280px; overflow: auto; border: 1px solid var(--border); border-radius: 8px; }
  .log { background: #0a0e14; border: 1px solid var(--border); border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; white-space: pre-wrap; max-height: 170px; overflow: auto; color: #cbd5e1; }
  .tabs { display: flex; gap: 8px; border-bottom: 1px solid var(--border); padding-bottom: 10px; }
  .tab { background: transparent; color: var(--muted); border: 1px solid transparent; padding: 7px 14px; }
  .tab.active { background: #1f293a; color: var(--accent); border-color: var(--border); }
  .hidden { display: none; }
</style>
</head>
<body>
<header>
  <h1>MC 分离式汉化工作台（工具 / 翻译库解耦架构）</h1>
  <span class="badge" id="regBadge">v""" + __version__ + """ · 加载外部翻译库中...</span>
</header>
<main>
  <div class="libbar">
    <span style="font-size:13px;color:var(--muted)">📚 当前挂载的独立翻译库：</span>
    <input id="libPath" type="text" placeholder="独立翻译库目录（如 ..\\mc-l10n-library）" />
    <button class="sec" onclick="pickLibrary()">📂 浏览切换翻译库</button>
    <button class="sec" onclick="mountLibrary()">挂载并加载</button>
    <button class="aibtn" onclick="refreshCustom()">✅ 校验并刷新我的 AI 扩展库</button>
  </div>

  <div class="tabs">
    <button class="tab active" onclick="showTab('apply')">1. 定向资料夹汉化 + AI 任务导出</button>
    <button class="tab" onclick="showTab('ftb')">2. 通用 FTB 任务书汉化 (1.16–1.21+)</button>
    <button class="tab" onclick="showTab('editor')">3. ✏️ 可视化词条编辑器</button>
    <button class="tab" onclick="showTab('upgrade')">4. 翻译库检索与升级 (Upgrade)</button>
    <button class="tab" onclick="showTab('glossary')">5. 双精校术语库与 13 组分流规则</button>
  </div>

  <section id="tab-apply" class="card">
    <h2>定向资料夹 + 严格白名单（自动跳过已自带完整汉化模组）</h2>
    <div class="row">
      <input id="instPath" type="text" placeholder="选择或粘贴任意目标资料夹（完整整合包根目录，或仅含 .jar 的单独文件夹）" />
      <button class="sec" onclick="pickFolder()">📁 浏览选择资料夹</button>
      <select id="modeSel">
        <option value="tier1_only">严格白名单：用户AI库 + Tier 1 精校库</option>
        <option value="all_verified">扩展白名单：全部已验证库 (含 Tier 2 社区库)</option>
        <option value="user_only">仅我的 AI 自定义库 (packs/user_custom)</option>
      </select>
      <label style="font-size:12px;color:var(--muted)"><input id="recChk" type="checkbox" checked /> 包含子文件夹</label>
      <button id="btnMatch" onclick="runStrictScan()">扫描此资料夹</button>
    </div>
    <div id="stats" class="stats"></div>
    <div class="row" style="margin-top:14px">
      <button class="sec" onclick="runStrictPackage(false, true)">在选定资料夹内生成汉化包 (.zip)</button>
      <button class="okbtn" onclick="runStrictPackage(true, false)">打包并安装启用（完整整合包）</button>
      <button class="aibtn" onclick="exportAiTask()">🤖 为我的 AI 导出未收录模组待译任务包</button>
    </div>
    <h3 style="margin:16px 0 6px;font-size:14px;color:var(--ok)">✅ 已验证支持且缺简中（将补充汉化）</h3>
    <div class="scroll">
      <table>
        <thead><tr><th>命名空间</th><th>来源层</th><th>所属 Mod</th><th>总词条</th><th>本次补充词条</th></tr></thead>
        <tbody id="supBody"><tr><td colspan="5" style="color:var(--muted)">请先选定资料夹并点击「扫描此资料夹」。</td></tr></tbody>
      </table>
    </div>
    <h3 style="margin:16px 0 6px;font-size:14px;color:var(--warn)">⏭️ 未收录模组（已跳过；可点上方紫色按钮导出给你的 AI 扩展入库）</h3>
    <div class="scroll" style="max-height:190px">
      <table>
        <thead><tr><th>命名空间</th><th>所属 Mod</th><th>总词条</th><th>缺简中条数</th><th>状态</th></tr></thead>
        <tbody id="unsupBody"><tr><td colspan="5" style="color:var(--muted)">暂无数据。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="statusLog" class="log">就绪：翻译工具与翻译库完全分离，支持外部 AI 自由扩展 packs/user_custom/。</div>
  </section>

  <section id="tab-ftb" class="card hidden">
    <h2>通用 FTB Quests 任务书汉化引擎（自动兼容 1.16–1.20 内联 SNBT 与 1.21+ 原生多语言 lang/）</h2>
    <div class="row">
      <input id="ftbInst" type="text" placeholder="选择或粘贴含 FTB Quests 的整合包根目录（如 ATM10 或 Otherworld）" />
      <button class="sec" onclick="pickFtbFolder()">📁 选择整合包</button>
      <input id="ftbChapterFilter" type="text" placeholder="可选：按章节名过滤（如 aether）" style="min-width:170px;flex:0" />
      <button onclick="runFtbScan()">扫描任务书缺口</button>
    </div>
    <div id="ftbStats" class="stats"></div>
    <div class="row" style="margin-top:14px">
      <button class="aibtn" onclick="runFtbExportAi()">🤖 导出带「游戏内真实物品名对齐」的 FTB AI 任务包</button>
      <input id="ftbTrDir" type="text" placeholder="AI 翻译完成后的 translated_ftb 目录（留空则仅应用句库记忆复用）" />
      <button class="okbtn" onclick="runFtbApply()">✅ 校验并安全写入任务书（自动备份 + 存入句库记忆）</button>
    </div>
    <div style="margin-top:12px" class="scroll">
      <table>
        <thead><tr><th>任务章节 / 文件</th><th>总词条</th><th>已有简中</th><th>句库记忆可复用</th><th>仍缺待译</th></tr></thead>
        <tbody id="ftbBody"><tr><td colspan="5" style="color:var(--muted)">请先选定整合包并点击「扫描任务书缺口」。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="ftbLog" class="log">特性：1.21+ 直接无损写入 lang/zh_cn/（不改原任务逻辑，可随时切换语言）；导出给 AI 时自动读取该整合包全部 Mod 译名，保证任务书里的物品名与游戏内 JEI 一字不差！</div>
  </section>

  <section id="tab-editor" class="card hidden">
    <h2>✏️ 可视化词条编辑器（零 AI 精细校对 · 仅写入 packs/user_custom/ 绝不污染底库）</h2>
    <div class="row">
      <input id="edNs" list="edNsList" type="text" placeholder="选择或输入模组命名空间（如 otherworldorigins / distanthorizons / mekanism）" style="min-width:240px;flex:1" />
      <datalist id="edNsList"></datalist>
      <input id="edSearch" type="search" placeholder="筛选键名 / 英文 / 中文..." style="min-width:190px;flex:0.8" onkeydown="if(event.key==='Enter')loadEditorPage(0)" />
      <label style="font-size:12px;color:var(--muted)"><input id="edOnlyCustom" type="checkbox" onchange="loadEditorPage(0)" /> 仅看已自定义覆写</label>
      <button onclick="loadEditorPage(0)">加载词条</button>
    </div>
    <div class="row" style="margin-top:10px">
      <input id="edRefDir" type="text" placeholder="可选：关联整合包或 mods 资料夹以并排显示英文原词 en_us（留空则直接编辑翻译库）" />
      <button class="sec" onclick="pickEdRefDir()">📁 关联英文源目录</button>
    </div>
    <div class="row" style="margin-top:10px;padding:10px 12px;background:#101622;border:1px solid var(--border);border-radius:8px">
      <span style="font-size:12px;color:var(--warn);font-weight:600">🔁 批量替换（IP/动漫专名一键统一）：</span>
      <input id="edFind" type="text" placeholder="查找中文原词（如 魔力）" style="min-width:140px;flex:0.5" />
      <input id="edRepl" type="text" placeholder="替换为（如 魔素）" style="min-width:140px;flex:0.5" />
      <button class="sec" onclick="runBatchReplace(true)">预览命中</button>
      <button class="aibtn" onclick="runBatchReplace(false)">确认批量替换并保存</button>
    </div>
    <div class="row" style="margin-top:12px;justify-content:space-between">
      <div id="edMeta" style="font-size:13px;color:var(--muted)">请先选择或输入一个模组命名空间并点击「加载词条」。</div>
      <div class="row">
        <button class="sec" onclick="edPrevPage()">◀ 上一页</button>
        <button class="sec" onclick="edNextPage()">下一页 ▶</button>
        <button class="okbtn" id="btnEdSave" onclick="saveEditorDirty()">💾 保存本页修改至 user_custom (0)</button>
      </div>
    </div>
    <div class="scroll" style="max-height:400px;margin-top:10px">
      <table>
        <thead><tr><th style="width:24%">键名 (Key)</th><th style="width:22%">英文参考 (en_us)</th><th style="width:38%">简体中文译文（可直接修改）</th><th style="width:16%">来源 / 操作</th></tr></thead>
        <tbody id="edBody"><tr><td colspan="4" style="color:var(--muted)">尚未加载词条。</td></tr></tbody>
      </table>
    </div>
    <div style="margin-top:12px" id="edLog" class="log">提示：所有修改只增量保存在独立翻译库的 packs/user_custom/&lt;namespace&gt;.json（最高优先级），自动校验纯简体中文与占位符，随时可对单条点击「恢复默认」。</div>
  </section>

  <section id="tab-upgrade" class="card hidden">
    <h2>独立翻译库检索与升级</h2>
    <div id="regStats" class="stats" style="margin-bottom:14px"></div>
    <div class="row" style="margin-bottom:12px">
      <button onclick="upgradeCfpa()">同步最新 CFPA 社区纯简中库（扩充 Tier 2）</button>
      <input id="ingestDir" type="text" placeholder="本地已翻译好的 &lt;namespace&gt;.json 目录路径" />
      <select id="ingestTier">
        <option value="user_custom">导入至用户/AI自定义库 (最高优先级)</option>
        <option value="tier1_curated">导入至 Tier 1 精校库</option>
      </select>
      <button class="sec" onclick="ingestCurated()">校验并导入翻译库</button>
    </div>
    <div class="row" style="margin-bottom:10px">
      <input id="modSearch" type="search" placeholder="检索外部翻译库已支持的模组命名空间..." oninput="renderSupportedCatalog()" style="flex:1" />
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>已支持模组命名空间</th><th>层级</th><th>词条数</th><th>来源</th></tr></thead>
        <tbody id="catBody"></tbody>
      </table>
    </div>
  </section>

  <section id="tab-glossary" class="card hidden">
    <h2>当前挂载翻译库的精校术语表与「不可机翻直翻」分流规则</h2>
    <h3 style="font-size:14px;color:var(--warn);margin:8px 0">⚠️ 一词多义分流规则（严禁机翻直翻）</h3>
    <div class="scroll" style="max-height:190px;margin-bottom:14px">
      <table>
        <thead><tr><th>英文多义词</th><th>按语境分流译法</th></tr></thead>
        <tbody id="disambigBody"></tbody>
      </table>
    </div>
    <div class="row" style="margin-bottom:10px">
      <input id="termSearch" type="search" placeholder="搜索 D&amp;D 5E / Minecraft 术语（支持按英文、中文、类别搜索）..." oninput="renderGlossary()" style="flex:1" />
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>英文原词</th><th>标准简体中文</th><th>类别 (复合key)</th><th>状态 / 备注</th></tr></thead>
        <tbody id="gBody"></tbody>
      </table>
    </div>
  </section>
</main>
<script>
let glossaryData = {terms:[], disambiguation_rules:[]};
let catalogList = [];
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
  document.getElementById('btnEdSave').textContent = `💾 保存本页修改至 user_custom (${n})`;
}
async function pickEdRefDir(){
  const d = await api('/api/pick-folder', {title: '选择整合包或 mods 资料夹以读取英文原词'});
  if(d.path){ document.getElementById('edRefDir').value = d.path; edLog('已关联英文源目录: ' + d.path); if(edState.ns) loadEditorPage(0); }
}
async function loadEditorPage(offset){
  const ns = document.getElementById('edNs').value.trim();
  if(!ns) return alert('请先输入或选择一个模组命名空间');
  const query = document.getElementById('edSearch').value.trim();
  const only_custom = document.getElementById('edOnlyCustom').checked;
  const source_folder = document.getElementById('edRefDir').value.trim();
  try {
    const d = await api('/api/editor/load', {namespace: ns, query, only_custom, source_folder, offset, limit: edState.limit});
    edState = {ns, offset: d.offset, limit: d.limit, totalFiltered: d.filtered_count, dirty: {}, rows: d.rows};
    updateSaveBtn();
    const endIdx = Math.min(d.offset + d.rows.length, d.filtered_count);
    document.getElementById('edMeta').textContent = `模组: ${ns} | 总词条 ${d.total_all_keys} | 已自定义覆写 ${d.custom_keys_count} | 当前筛选 ${d.filtered_count}（显示 ${d.filtered_count?d.offset+1:0}–${endIdx}）`;
    const esc = s => String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
    document.getElementById('edBody').innerHTML = d.rows.map((r, i) => `
      <tr id="ed-row-${i}">
        <td style="word-break:break-all;font-family:Consolas,monospace;font-size:12px">${esc(r.key)}</td>
        <td style="color:var(--muted);font-size:12px;word-break:break-word">${esc(r.en || '—')}</td>
        <td><input type="text" value="${esc(r.effective_zh)}" style="width:100%;min-width:180px" data-key="${esc(r.key)}" oninput="onEdInput(this)" /></td>
        <td>
          <span class="pill ${r.source_tier==='user_custom'?'pill-ai':'pill-ok'}">${r.source_tier==='user_custom'?'自定义':(r.source_tier==='tier1_curated'?'Tier 1':(r.source_tier==='tier2_cfpa_verified'?'Tier 2':'仅英文'))}</span>
          ${r.has_custom ? `<button class="sec" style="padding:3px 7px;font-size:11px;margin-left:4px" onclick="resetSingleKey('${esc(r.key)}')">↩️恢复</button>` : ''}
        </td>
      </tr>
    `).join('') || '<tr><td colspan="4" style="color:var(--muted)">没有匹配到词条。</td></tr>';
    edLog(`已加载 ${ns}（共 ${d.filtered_count} 条匹配，本页 ${d.rows.length} 条）。`);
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
  if(!keys.length) return alert('当前页没有尚未保存的修改');
  const source_folder = document.getElementById('edRefDir').value.trim();
  try {
    const d = await api('/api/editor/save', {namespace: edState.ns, updates: edState.dirty, resets: [], source_folder});
    edLog(`💾 保存完成：成功写入 ${d.saved_count} 条至 packs/user_custom/${edState.ns}.json；拦截异常 ${d.rejected.length} 条。` + (d.rejected.length ? ' 明细: ' + JSON.stringify(d.rejected) : ''));
    if(d.rejected.length) alert('部分词条未通过繁简/占位符校验，详见下方日志。');
    await loadEditorPage(edState.offset);
    await loadRegistry();
  } catch(e){ edLog('保存失败: ' + e.message); alert(e.message); }
}
async function resetSingleKey(key){
  try {
    const d = await api('/api/editor/save', {namespace: edState.ns, updates: {}, resets: [key]});
    edLog(`↩️ 已将 ${key} 恢复为底库默认译文。`);
    await loadEditorPage(edState.offset);
    await loadRegistry();
  } catch(e){ edLog('恢复失败: ' + e.message); alert(e.message); }
}
async function runBatchReplace(previewOnly){
  const ns = document.getElementById('edNs').value.trim();
  const find_text = document.getElementById('edFind').value;
  const replace_text = document.getElementById('edRepl').value;
  const source_folder = document.getElementById('edRefDir').value.trim();
  if(!ns || !find_text) return alert('请先指定模组命名空间与查找文本');
  try {
    const d = await api('/api/editor/batch-replace', {namespace: ns, find_text, replace_text, preview_only: previewOnly, source_folder});
    if(previewOnly){
      const sampleText = (d.samples||[]).slice(0,8).map(s => `  ${s.key}: "${s.before}" => "${s.after}"`).join('\\n');
      edLog(`🔍 预览结果：在 ${ns} 中共命中 ${d.matched_count} 条包含「${find_text}」的词条：\\n${sampleText || '（无命中）'}`);
    } else {
      edLog(`✅ 批量替换完成：共命中 ${d.matched_count} 条，成功保存 ${d.saved_count} 条至 packs/user_custom/${ns}.json（拦截 ${(d.rejected||[]).length} 条）。`);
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
  if(!inst) return alert('请先选择整合包目录');
  ftbLog('正在扫描 FTB Quests 架构与各章节缺口...');
  try {
    const d = await api('/api/ftb-scan', {instance: inst});
    document.getElementById('ftbStats').innerHTML = `
      <div class="stat"><div class="label">FTB Quests 架构</div><div class="val" style="font-size:16px">${d.layout==='lang_v21'?'1.21+ 原生多语言 (lang/)':(d.layout==='inline_legacy'?'1.16–1.20 内联 SNBT':'未检测到')}</div></div>
      <div class="stat"><div class="label">章节 / 总词条</div><div class="val">${d.files_total} / ${d.entries_total}</div></div>
      <div class="stat"><div class="label">已有简中 + 句库复用</div><div class="val ok">${d.already_zh} + ${d.tm_reusable} (${d.coverage_pct}%)</div></div>
      <div class="stat"><div class="label">实缺待译词条</div><div class="val warn">${d.missing_entries}</div></div>
    `;
    document.getElementById('ftbBody').innerHTML = (d.chapters||[]).map(c => `
      <tr><td><code>${c.file}</code></td><td>${c.total}</td><td class="ok">${c.already_zh}</td><td class="purp">${c.tm_reusable}</td><td class="${c.missing>0?'warn':'ok'}">${c.missing}</td></tr>
    `).join('') || '<tr><td colspan="5">未发现任务书文件。</td></tr>';
    ftbLog(`扫描完成 (${d.layout})：总计 ${d.entries_total} 条，已有简中 ${d.already_zh}，跨包句库记忆可复用 ${d.tm_reusable}，实缺 ${d.missing_entries} 条。`);
  } catch(e){ ftbLog('错误: ' + e.message); alert(e.message); }
}
async function runFtbExportAi(){
  const inst = document.getElementById('ftbInst').value.trim();
  const chapter = document.getElementById('ftbChapterFilter').value.trim();
  if(!inst) return alert('请先选择整合包目录');
  ftbLog('正在扫描整合包 Mod 物品译名并生成 FTB AI 任务包（含真实 JEI 物品名对齐）...');
  try {
    const d = await api('/api/ftb-export-ai', {instance: inst, chapter});
    document.getElementById('ftbTrDir').value = d.out_dir + '\\\\translated_ftb';
    ftbLog(`🤖 导出完成：${d.out_dir}（${d.files_exported} 章节 / ${d.keys_exported} 条待译；已自动注入 ${d.grounding_items_matched} 条游戏内真实物品中文名 + 双精校词典）。请将 PROMPT_FOR_YOUR_AI_FTB.md 交给你的 AI！`);
  } catch(e){ ftbLog('导出失败: ' + e.message); alert(e.message); }
}
async function runFtbApply(){
  const inst = document.getElementById('ftbInst').value.trim();
  const trDir = document.getElementById('ftbTrDir').value.trim();
  if(!inst) return alert('请先选择整合包目录');
  try {
    const d = await api('/api/ftb-apply', {instance: inst, translated_dir: trDir});
    ftbLog(`✅ 写入完成 (${d.layout})：更新 ${d.patched_files} 文件 / ${d.applied_entries} 条；拦截异常 ${d.rejected_count}；句库记忆累计 ${d.tm_total_entries} 条。` + (d.rollback_script ? ` 回滚脚本: ${d.rollback_script}` : ''));
    await runFtbScan();
  } catch(e){ ftbLog('应用失败: ' + e.message); alert(e.message); }
}
async function loadRegistry(){
  try {
    const d = await api('/api/registry');
    const s = d.summary;
    document.getElementById('libPath').value = s.library_dir || '';
    document.getElementById('regBadge').textContent = `v""" + __version__ + """ · AI自定义(${s.user_custom_namespaces}) + Tier1(${s.tier1_namespaces}) / 总计 ${s.total_unique_namespaces} 模组`;
    document.getElementById('regStats').innerHTML = `
      <div class="stat"><div class="label">用户 / 个人 AI 扩展库</div><div class="val purp">${s.user_custom_namespaces} 模组</div></div>
      <div class="stat"><div class="label">Tier 1 精校库</div><div class="val ok">${s.tier1_namespaces} 模组 (${s.tier1_keys} 词条)</div></div>
      <div class="stat"><div class="label">Tier 2 社区验证库</div><div class="val">${s.tier2_namespaces} 模组</div></div>
      <div class="stat"><div class="label">去重总支持 / 手册</div><div class="val ok">${s.total_unique_namespaces} / ${s.verified_books}</div></div>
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
  log(`自定义库刷新完成：激活 ${d.accepted_namespaces} 个模组（${d.total_keys} 词条），拦截不合格文件 ${d.rejected.length} 个。`);
  if(d.rejected.length) log('拦截明细: ' + JSON.stringify(d.rejected));
  await loadRegistry();
}
function renderSupportedCatalog(){
  const q = (document.getElementById('modSearch').value||'').toLowerCase();
  const rows = catalogList.filter(x => !q || x.namespace.toLowerCase().includes(q) || (x.source||'').toLowerCase().includes(q)).slice(0, 200);
  document.getElementById('catBody').innerHTML = rows.map(r => `
    <tr><td><code>${r.namespace}</code></td><td><span class="pill ${r.tier.includes('AI')?'pill-ai':'pill-ok'}">${r.tier}</span></td><td>${r.keys}</td><td style="color:var(--muted)">${r.source||''}</td></tr>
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
  if(!inst) return alert('请先选择或填写目标资料夹');
  document.getElementById('btnMatch').disabled = true;
  try {
    const d = await api('/api/strict-scan', {instance: inst, mode, recursive});
    document.getElementById('stats').innerHTML = `
      <div class="stat"><div class="label">白名单命中（将补充汉化）</div><div class="val ok">${d.supported_mods_count} 个模组</div></div>
      <div class="stat"><div class="label">将补充缺失词条 / 手册</div><div class="val ok">${d.total_applied_keys} / ${d.total_applied_books}</div></div>
      <div class="stat"><div class="label">已自带完整汉化（自动跳过）</div><div class="val" style="color:var(--accent)">${d.already_localized_mods_count || 0} 个模组</div></div>
      <div class="stat"><div class="label">未收录（可导出给个人 AI）</div><div class="val warn">${d.unsupported_mods_count} 个模组</div></div>
    `;
    document.getElementById('supBody').innerHTML = d.supported_rows.map(r => `
      <tr><td><code>${r.namespace}</code></td><td><span class="pill ${r.tier.includes('AI')?'pill-ai':'pill-ok'}">${r.tier}</span></td><td style="color:var(--muted)">${(r.jars||[]).join(', ')}</td><td>${r.total_en}</td><td class="ok">${r.registry_applied}</td></tr>
    `).join('') || '<tr><td colspan="5">该资料夹中没有需补充的白名单模组。</td></tr>';
    document.getElementById('unsupBody').innerHTML = d.unsupported_rows.map(r => `
      <tr><td><code>${r.namespace}</code></td><td style="color:var(--muted)">${(r.jars||[]).join(', ')}</td><td>${r.total_en}</td><td class="warn">${r.missing}</td><td><span class="pill pill-skip">已跳过</span></td></tr>
    `).join('') || '<tr><td colspan="5" class="ok">全部模组均已自带完整汉化或已在翻译库中！</td></tr>';
    log(`扫描完成：需补充 ${d.supported_mods_count} 个模组，自动跳过已汉化 ${d.already_localized_mods_count} 个，未收录 ${d.unsupported_mods_count} 个。`);
  } catch(e){ log('错误: ' + e.message); alert(e.message); }
  finally { document.getElementById('btnMatch').disabled = false; }
}
async function runStrictPackage(install, outputInTarget){
  const inst = document.getElementById('instPath').value.trim();
  const mode = document.getElementById('modeSel').value;
  const recursive = document.getElementById('recChk').checked;
  if(!inst) return alert('请先选择目标资料夹');
  try {
    const d = await api('/api/strict-package', {instance: inst, mode, recursive, install, output_in_target: !!outputInTarget});
    log(`打包成功：${d.output_zip}（${d.namespaces} 命名空间 / ${d.lang_keys} 词条 / ${d.extra_assets} 手册）` + (d.installed ? `；已安装启用，回滚脚本：${d.installed.rollback_script}` : ''));
  } catch(e){ log('错误: ' + e.message); alert(e.message); }
}
async function exportAiTask(){
  const inst = document.getElementById('instPath').value.trim();
  const mode = document.getElementById('modeSel').value;
  const recursive = document.getElementById('recChk').checked;
  if(!inst) return alert('请先选择目标资料夹');
  try {
    const d = await api('/api/export-ai-task', {instance: inst, mode, recursive});
    log(`🤖 AI 任务包已生成：${d.out_dir}（含 ${d.mods_exported} 个待译模组 / ${d.total_missing_keys} 条缺失词条 + PROMPT_FOR_YOUR_AI.md）。让你的 AI 翻译后把文件放入 ${d.target_user_custom_dir}，再点上方「校验并刷新我的 AI 扩展库」即可！`);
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
  glossaryData = await api('/api/glossary');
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
            u = tiers.get("user_custom", {}).get("namespaces", {})
            t1 = tiers.get("tier1_curated", {}).get("namespaces", {})
            t2 = tiers.get("tier2_cfpa_verified", {}).get("namespaces", {})
            catalog = []
            for ns in sorted(set(u.keys()) | set(t1.keys()) | set(t2.keys())):
                if ns in u:
                    catalog.append({"namespace": ns, "tier": "用户/AI自定义", **u[ns]})
                elif ns in t1:
                    catalog.append({"namespace": ns, "tier": "Tier 1 精校", **t1[ns]})
                else:
                    catalog.append({"namespace": ns, "tier": "Tier 2 社区已验证", **t2[ns]})
            self._send_json({"summary": reg.summary(), "catalog": catalog})
        elif parsed.path == "/api/glossary":
            reg = VerifiedModRegistry()
            g = reg.load_glossaries()
            self._send_json({"meta": g.meta, "disambiguation_rules": g.disambiguation_rules, "terms": g.terms})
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
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                res = reg.match_instance_strict(scan, mode=mode)
                res.pop("matched_lang", None)
                res.pop("matched_books", None)
                return self._send_json(res)

            if parsed.path == "/api/strict-package":
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                output_in_target = bool(payload.get("output_in_target", False))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                res = reg.match_instance_strict(scan, mode=mode)
                safe_name = (scan.modpack_name or os.path.basename(inst) or "SelectedFolder").replace(" ", "_")
                out_zip = (
                    os.path.join(inst, f"{safe_name}-Verified-ZH_CN.zip")
                    if output_in_target
                    else os.path.join(ROOT_DIR, "workspace", "dist", f"{safe_name}-Verified-ZH_CN.zip")
                )
                info = build_resource_pack(
                    out_zip,
                    lang_files=res["matched_lang"],
                    extra_assets=res["matched_books"],
                    mc_version=scan.mc_version or "1.20.1",
                    description=f"已验证模组简体中文汉化包 ({mode})",
                )
                if payload.get("install") and os.path.isfile(os.path.join(inst, "options.txt")):
                    info["installed"] = install_resource_pack_and_enable(inst, out_zip)
                return self._send_json(info)

            if parsed.path == "/api/export-ai-task":
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "all_verified")
                recursive = bool(payload.get("recursive", True))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                safe_name = (scan.modpack_name or os.path.basename(inst) or "SelectedFolder").replace(" ", "_")
                out_dir = os.path.join(ROOT_DIR, "workspace", "ai_tasks", safe_name)
                return self._send_json(reg.export_ai_task_bundle(scan, out_dir, mode=mode))

            if parsed.path == "/api/editor/load":
                ns = payload.get("namespace", "").strip()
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
                ))

            if parsed.path == "/api/editor/save":
                ns = payload.get("namespace", "").strip()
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
                ))

            if parsed.path == "/api/editor/batch-replace":
                ns = payload.get("namespace", "").strip()
                find_text = payload.get("find_text", "")
                replace_text = payload.get("replace_text", "")
                preview_only = bool(payload.get("preview_only", True))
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
                ))

            if parsed.path == "/api/ftb-scan":
                inst = payload.get("instance", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                res = scan_ftb_quests(inst, reg)
                res.pop("missing_by_file", None)
                res.pop("tm_hits_by_file", None)
                return self._send_json(res)

            if parsed.path == "/api/ftb-export-ai":
                inst = payload.get("instance", "").strip()
                chapter = payload.get("chapter", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                safe = (os.path.basename(inst) or "Modpack").replace(" ", "_")
                out_dir = os.path.join(ROOT_DIR, "workspace", "ftb_ai_tasks", safe)
                return self._send_json(export_ftb_ai_task_bundle(inst, out_dir, reg, chapter_filter=chapter))

            if parsed.path == "/api/ftb-apply":
                inst = payload.get("instance", "").strip()
                tr_dir = payload.get("translated_dir", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(apply_ftb_translations(inst, tr_dir, reg, save_to_tm=True))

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
