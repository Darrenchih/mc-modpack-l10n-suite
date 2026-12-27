"""Zero-dependency Web Workbench server — supports Local Desktop, Private Single-Password Demo, and Multi-User Public Modes."""

from __future__ import annotations

import hmac
import html as html_lib
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
import webbrowser
import zipfile
from dataclasses import dataclass, field
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import PurePosixPath
from urllib.parse import parse_qs, quote, urlparse

from . import __version__
from .auth_store import (
    ConcurrencyGuard,
    SessionManager,
    SessionRecord,
    SlidingWindowRateLimiter,
    UserAccountStore,
)
from .ftbquests import (
    apply_ftb_translations,
    convert_ftb_cn_to_tw,
    export_ftb_ai_task_bundle,
    scan_ftb_quests,
)
from .glossary_sync import sync_remote_glossary
from .hotfix import (
    check_hotfix_feed,
    export_hotfix_patch,
    import_hotfix_patch,
    inspect_hotfix_patch,
    install_hotfix_from_feed,
)
from .launchers import LAUNCHER_GUIDES, ONE_CLICK_JOBS, detect_installed_launchers, one_click_localize_instance
from .packager import build_resource_pack, install_resource_pack_and_enable
from .qa_linter import run_modpack_qa_lint
from .registry import VerifiedModRegistry, normalize_locale, resolve_default_library_dir, save_toolkit_library_path
from .scanner import scan_target_folder
from .scripts_ext import (
    apply_extras_translations,
    convert_kubejs_cn_to_tw,
    export_extras_ai_bundle,
    scan_modpack_extras,
)

if getattr(sys, "frozen", False):
    PKG_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "mcl10n")
    ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    PKG_DIR = os.path.dirname(os.path.abspath(__file__))
    ROOT_DIR = os.path.dirname(PKG_DIR)
CACHE_DIR = os.path.join(ROOT_DIR, "cache")
WORKBENCH_HTML_PATH = os.path.join(PKG_DIR, "workbench.html")

SESSION_COOKIE_NAME = "mcl10n_session"
SESSION_TTL_SEC = 12 * 3600
MAX_ZIP_ENTRIES = 25_000
ZIP_BOMB_RATIO_THRESHOLD = 100.0
ZIP_BOMB_MIN_ENTRY_BYTES = 10 * 1024 * 1024  # 10 MB

# Endpoints strictly disabled in online mode (write to shared library, local GUI dialogs, or SSRF).
ONLINE_DISABLED_ENDPOINTS: dict[str, str] = {
    "/api/pick-folder": "线上模式已停用服务器本地资料夹选择，请改用「上传整合包 .zip」",
    "/api/pick-file": "线上模式已停用服务器本地文件选择",
    "/api/use-library": "线上模式已停用切换共用翻译库路径",
    "/api/refresh-library": "线上模式已停用写入共用翻译库索引",
    "/api/editor/save": "线上模式已停用写入共用翻译库（词条编辑器为只读预览）",
    "/api/ingest-curated": "线上模式已停用向共用翻译库导入词条",
    "/api/upgrade-cfpa": "线上模式已停用同步更新共用 CFPA 翻译库",
    "/api/patch/export": "线上模式已停用导出共用热修补丁",
    "/api/patch/inspect": "线上模式已停用本地补丁路径检查",
    "/api/patch/import": "线上模式已停用向共用翻译库导入补丁",
    "/api/patch/feed-check": "线上模式已停用远端 URL 订阅源访问",
    "/api/patch/feed-install": "线上模式已停用远端补丁下载与写入",
    "/api/glossary/sync": "线上模式已停用从外部 URL 同步术语表",
    "/api/ftb-cn2tw": "线上模式已停用就地修改整合包文件",
    "/api/ftb-apply": "线上模式已停用向本地整合包写入 FTB 任务书",
    "/api/extras-kubejs-cn2tw": "线上模式已停用就地修改 KubeJS 文件",
    "/api/extras-apply": "线上模式已停用向本地整合包写入扩展译文",
    "/api/launchers/detect": "线上模式禁止扫描服务器本机目录，请参照启动器教程上传 .zip",
    "/api/launchers/one-click": "线上模式禁止直接写入服务器本机目录，请生成并下载 .zip 后放入启动器",
    "/api/launchers/one-click/start": "线上模式禁止直接写入服务器本机目录，请生成并下载 .zip 后放入启动器",
    "/api/launchers/one-click/status": "线上模式禁止查询服务器本机安装任务",
}

FORBIDDEN_ONLINE_PATH_FIELDS = (
    "instance",
    "library_dir",
    "bundle_dir",
    "patch_zip",
    "source_folder",
    "from_dir",
    "translated_dir",
)


def _env_bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val > 0 else default
    except ValueError:
        return default


def get_auth_password() -> str:
    return os.environ.get("MCL10N_PASSWORD", "")


def is_multiuser_mode() -> bool:
    return _env_bool("MCL10N_MULTIUSER")


def is_online_mode() -> bool:
    return _env_bool("MCL10N_ONLINE") or is_multiuser_mode() or bool(get_auth_password())


def is_auth_required() -> bool:
    return is_multiuser_mode() or bool(get_auth_password())


def get_max_upload_mb() -> float:
    return _env_float("MAX_UPLOAD_MB", 512.0)


def get_max_upload_bytes() -> int:
    return int(get_max_upload_mb() * 1024 * 1024)


def get_max_unpacked_mb() -> float:
    return _env_float("MAX_UNPACKED_MB", 1024.0)


def get_max_unpacked_bytes() -> int:
    return int(get_max_unpacked_mb() * 1024 * 1024)


def get_max_jars_per_upload() -> int:
    return _env_int("MAX_JARS_PER_UPLOAD", 500)


def get_max_scans_per_hour() -> int:
    return _env_int("MAX_SCANS_PER_HOUR", 10)


def get_max_concurrent_scans() -> int:
    return _env_int("MAX_CONCURRENT_SCANS", 2)


def get_scan_timeout_sec() -> float:
    return _env_float("SCAN_TIMEOUT_SEC", 120.0)


def get_upload_ttl_min() -> float:
    return _env_float("UPLOAD_TTL_MIN", 60.0)


def get_upload_ttl_seconds() -> float:
    return get_upload_ttl_min() * 60.0


def get_max_reg_per_ip_hour() -> int:
    return _env_int("MAX_REG_PER_IP_HOUR", 5)


def _render_auth_html() -> bytes:
    """Render login (Phase 1) or login+register (Phase 2 multi-user) page with legal & limit disclosures."""
    multi = is_multiuser_mode()
    has_admin = bool(get_auth_password())
    max_up = f"{get_max_upload_mb():g}"
    max_unp = f"{get_max_unpacked_mb():g}"
    max_jars = str(get_max_jars_per_upload())
    max_scans = str(get_max_scans_per_hour())
    max_conc = str(get_max_concurrent_scans())
    timeout_s = f"{get_scan_timeout_sec():g}"
    ttl_m = f"{get_upload_ttl_min():g}"
    title = "MCL10N Studio — 公开演示登录与注册" if multi else "MCL10N Studio — 私有演示登录"
    subtitle = "公开多用户演示工作台 · 仅需账号名与密码" if multi else "私有演示工作台 · 请输入访问密码"

    tabs_html = ""
    if multi:
        tabs_html = """
    <div class="tabs" role="tablist" aria-label="账号操作切换">
      <button type="button" class="tab active" id="tabLogin" role="tab" aria-selected="true">登录账号</button>
      <button type="button" class="tab" id="tabRegister" role="tab" aria-selected="false">注册新账号</button>
    </div>"""

    if multi:
        admin_hint = (
            '<p class="hint">管理员可使用保留账号名 <code translate="no">admin</code> 与服务器 <code translate="no">MCL10N_PASSWORD</code> 登录。</p>'
            if has_admin
            else ""
        )
        form_fields = f"""
    <div class="field">
      <label for="uname">账号名 / Username</label>
      <input id="uname" name="username" type="text" autocomplete="username" spellcheck="false" minlength="3" maxlength="32"
             pattern="[A-Za-z0-9_.-]{{3,32}}" placeholder="例如：player_01…" required autofocus />
    </div>
    <div class="field">
      <label for="pw">密码 / Password</label>
      <input id="pw" name="password" type="password" autocomplete="current-password" minlength="1" maxlength="128"
             placeholder="注册需至少 8 位字符…" required />
    </div>
    <div class="field hidden" id="confirmWrap">
      <label for="pw2">确认密码 / Confirm Password</label>
      <input id="pw2" name="confirm_password" type="password" autocomplete="new-password" maxlength="128"
             placeholder="再次输入密码…" />
    </div>
    {admin_hint}"""
        ephemeral_li = "<li><strong>演示账号临时性：</strong>演示服务重启后账号需重建，请勿依赖本演示站长期保存账号或文件。</li>"
    else:
        form_fields = """
    <div class="field">
      <label for="pw">访问密码 / Access Password</label>
      <input id="pw" name="password" type="password" autocomplete="current-password" placeholder="请输入访问密码…" required autofocus />
    </div>"""
        ephemeral_li = ""

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
<meta name="color-scheme" content="light dark" />
<meta name="theme-color" content="#090B0F" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet" />
<title>{html_lib.escape(title)}</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg-canvas: light-dark(#F7F8FA, #090B0F);
    --bg-surface: light-dark(#FFFFFF, #131720);
    --bg-control: light-dark(#EEF1F6, #1A202C);
    --border: light-dark(#E2E6EE, #232A38);
    --border-strong: light-dark(#CBD3E0, #323C4F);
    --fg: light-dark(#0F172A, #F3F6FA);
    --fg-secondary: light-dark(#475569, #A0ACBE);
    --fg-muted: light-dark(#5A677A, #7C899E);
    --accent: light-dark(#15803D, #22C55E);
    --accent-hover: light-dark(#166534, #16A34A);
    --accent-fg: light-dark(#FFFFFF, #052E16);
    --accent-tint: light-dark(rgba(21,128,61,0.10), rgba(34,197,94,0.13));
    --accent-border: light-dark(rgba(21,128,61,0.32), rgba(34,197,94,0.36));
    --danger: light-dark(#BE123C, #F43F5E);
    --danger-bg: light-dark(rgba(190,18,60,0.09), rgba(244,63,94,0.14));
    --danger-border: light-dark(rgba(190,18,60,0.28), rgba(244,63,94,0.38));
    --focus-ring: light-dark(#15803D, #4ADE80);
    --mono: "JetBrains Mono", "Cascadia Code", Consolas, ui-monospace, monospace;
    --sans: "IBM Plex Sans", "PingFang TC", "Microsoft JhengHei", "Microsoft YaHei", system-ui, sans-serif;
  }}
  *, *::before, *::after {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    min-height: 100dvh;
    display: grid;
    place-items: center;
    font-family: var(--sans);
    background: var(--bg-canvas);
    color: var(--fg);
    padding: 24px 16px;
    -webkit-font-smoothing: antialiased;
  }}
  :focus-visible {{
    outline: 2px solid var(--focus-ring);
    outline-offset: 2px;
  }}
  .shell {{
    width: min(460px, 100%);
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .card {{
    background: var(--bg-surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 24px;
    display: flex;
    flex-direction: column;
    gap: 15px;
  }}
  .head {{ display: flex; align-items: center; gap: 12px; }}
  .mark {{
    width: 36px;
    height: 36px;
    border-radius: 8px;
    background: var(--accent-tint);
    border: 1px solid var(--accent-border);
    color: var(--accent);
    display: grid;
    place-items: center;
    flex-shrink: 0;
  }}
  h1 {{
    margin: 0;
    font-family: var(--mono);
    font-size: 17px;
    font-weight: 700;
    letter-spacing: -0.02em;
    text-wrap: balance;
  }}
  p {{ margin: 0; font-size: 12.5px; color: var(--fg-muted); line-height: 1.5; }}
  .tabs {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 3px;
    padding: 3px;
    background: var(--bg-canvas);
    border: 1px solid var(--border);
    border-radius: 8px;
  }}
  .tab {{
    min-height: 34px;
    border: 1px solid transparent;
    border-radius: 6px;
    background: transparent;
    color: var(--fg-muted);
    font: inherit;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    touch-action: manipulation;
    transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
  }}
  .tab:hover {{ color: var(--fg); }}
  .tab.active {{
    background: var(--bg-control);
    color: var(--accent);
    border-color: var(--accent-border);
    font-weight: 600;
  }}
  .field {{ display: flex; flex-direction: column; gap: 5px; }}
  .hidden {{ display: none !important; }}
  label {{ font-size: 12px; color: var(--fg-secondary); font-weight: 600; }}
  input[type="text"], input[type="password"] {{
    width: 100%;
    min-height: 38px;
    padding: 0 11px;
    border-radius: 6px;
    border: 1px solid var(--border-strong);
    background-color: var(--bg-canvas);
    color: var(--fg);
    font: inherit;
    font-size: 13.5px;
    transition: border-color 140ms ease;
  }}
  input::placeholder {{ color: var(--fg-muted); }}
  input:hover {{ border-color: var(--fg-muted); }}
  input:focus-visible {{
    border-color: var(--focus-ring);
    outline: 2px solid var(--focus-ring);
    outline-offset: 0;
  }}
  .hint {{ font-size: 12px; color: var(--fg-muted); }}
  code {{
    font-family: var(--mono);
    font-size: 11.5px;
    color: var(--fg-secondary);
    background: var(--bg-canvas);
    border: 1px solid var(--border);
    border-radius: 4px;
    padding: 1px 5px;
  }}
  .submit-btn {{
    width: 100%;
    min-height: 40px;
    border: 1px solid var(--accent);
    border-radius: 6px;
    background: var(--accent);
    color: var(--accent-fg);
    font: inherit;
    font-size: 13.5px;
    font-weight: 700;
    cursor: pointer;
    touch-action: manipulation;
    transition: background-color 140ms ease, opacity 140ms ease;
  }}
  .submit-btn:hover:not(:disabled) {{ background: var(--accent-hover); }}
  .submit-btn:disabled {{ opacity: 0.55; cursor: not-allowed; }}
  .err {{
    display: none;
    padding: 10px 12px;
    border-radius: 6px;
    background: var(--danger-bg);
    border: 1px solid var(--danger-border);
    color: var(--danger);
    font-size: 12.5px;
    line-height: 1.45;
  }}
  .err.show {{ display: block; }}
  .notice {{
    background: var(--bg-surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .notice-title {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    color: var(--fg-secondary);
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }}
  .notice ul {{
    margin: 0;
    padding-left: 16px;
    display: flex;
    flex-direction: column;
    gap: 5px;
    font-size: 12px;
    color: var(--fg-muted);
    line-height: 1.5;
  }}
  .notice strong {{ color: var(--fg-secondary); font-weight: 600; }}
  .limits {{
    font-family: var(--mono);
    font-size: 11px;
    font-variant-numeric: tabular-nums;
    color: var(--fg-muted);
    background: var(--bg-canvas);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 7px 10px;
    line-height: 1.55;
  }}
  @media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{ transition-duration: 0.01ms !important; }}
  }}
</style>
</head>
<body>
  <main class="shell">
    <form class="card" id="loginForm">
      <div class="head">
        <div class="mark" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M12 2 3 7v10l9 5 9-5V7l-9-5z"/><path d="M3 7l9 5 9-5"/><path d="M12 22V12"/>
          </svg>
        </div>
        <div>
          <h1 translate="no">MCL10N&nbsp;Studio</h1>
          <p>{html_lib.escape(subtitle)}</p>
        </div>
      </div>
      {tabs_html}
      {form_fields}
      <div class="err" id="errBox" role="alert" aria-live="polite"></div>
      <button type="submit" class="submit-btn" id="btnSubmit">登录工作台</button>
    </form>

    <section class="notice" aria-label="开源授权、隐私与配额说明">
      <div class="notice-title">非商业声明 · 隐私与使用配额</div>
      <ul>
        <li><strong>非商业公开演示：</strong>本站无广告、无追踪、无付费功能，不收集邮箱、真实姓名或手机号。</li>
        <li><strong>翻译库授权：</strong>Tier&nbsp;2 社区译文源自 CFPA，授权协议为 <strong>CC BY-NC-SA 4.0</strong>，仅供非商业用途使用。</li>
        <li><strong>上传数据承诺：</strong>您上传的整合包 .zip 仅用于本次扫描与资源包生成，<strong>不公开、不训练、不转售</strong>；文件按账号独立隔离，下载完成或超过 {ttl_m}&nbsp;分钟自动删除。</li>
        {ephemeral_li}
      </ul>
      <div class="limits">配额上限：单档 ≤ {max_up}&nbsp;MB · 解压 ≤ {max_unp}&nbsp;MB · ≤ {max_jars}&nbsp;个 .jar · 每小时 ≤ {max_scans}&nbsp;次上传 · 单用户 1 / 全站 {max_conc}&nbsp;并发 · 单次超时 {timeout_s}s</div>
    </section>
  </main>
<script>
const IS_MULTI = {"true" if multi else "false"};
let authMode = 'login';
const form = document.getElementById('loginForm');
const uname = document.getElementById('uname');
const pw = document.getElementById('pw');
const pw2 = document.getElementById('pw2');
const confirmWrap = document.getElementById('confirmWrap');
const errBox = document.getElementById('errBox');
const btn = document.getElementById('btnSubmit');

function switchMode(mode) {{
  authMode = mode === 'register' ? 'register' : 'login';
  errBox.classList.remove('show');
  const isReg = authMode === 'register';
  document.getElementById('tabLogin').classList.toggle('active', !isReg);
  document.getElementById('tabLogin').setAttribute('aria-selected', String(!isReg));
  document.getElementById('tabRegister').classList.toggle('active', isReg);
  document.getElementById('tabRegister').setAttribute('aria-selected', String(isReg));
  confirmWrap.classList.toggle('hidden', !isReg);
  pw.autocomplete = isReg ? 'new-password' : 'current-password';
  pw.minLength = isReg ? 8 : 1;
  btn.textContent = isReg ? '注册并进入工作台' : '登录工作台';
}}

if (IS_MULTI) {{
  document.getElementById('tabLogin').addEventListener('click', () => switchMode('login'));
  document.getElementById('tabRegister').addEventListener('click', () => switchMode('register'));
}}

form.addEventListener('submit', async (e) => {{
  e.preventDefault();
  errBox.classList.remove('show');
  if (IS_MULTI && authMode === 'register' && pw.value !== pw2.value) {{
    errBox.textContent = '两次输入的密码不一致';
    errBox.classList.add('show');
    pw2.focus();
    return;
  }}
  btn.disabled = true;
  const prevTxt = btn.textContent;
  btn.textContent = (IS_MULTI && authMode === 'register') ? '注册中…' : '登录中…';
  try {{
    const endpoint = (IS_MULTI && authMode === 'register') ? '/api/register' : '/api/login';
    const body = IS_MULTI ? {{username: uname.value.trim(), password: pw.value}} : {{password: pw.value}};
    const res = await fetch(endpoint, {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(body)
    }});
    const data = await res.json().catch(() => ({{}}));
    if (!res.ok) {{
      errBox.textContent = data.error || ('操作失败 (' + res.status + ')');
      errBox.classList.add('show');
      pw.select();
      return;
    }}
    window.location.href = '/';
  }} catch (err) {{
    errBox.textContent = err.message || '网络错误';
    errBox.classList.add('show');
  }} finally {{
    btn.disabled = false;
    btn.textContent = prevTxt;
  }}
}});
</script>
</body>
</html>
"""
    return page.encode("utf-8")


@dataclass
class UploadEntry:
    upload_token: str
    iso_dir: str
    extract_dir: str
    filename: str
    size_bytes: int
    created_at: float
    expires_at: float
    owner_session: str = ""
    owner_user_id: str = ""
    download_tokens: set[str] = field(default_factory=set)


@dataclass
class DownloadEntry:
    download_token: str
    upload_token: str
    iso_dir: str
    file_path: str
    download_name: str
    expires_at: float
    owner_session: str = ""
    owner_user_id: str = ""


def _owner_matches(entry_uid: str, entry_sess: str, req_uid: str, req_sess: str) -> bool:
    if entry_uid and entry_uid != "admin":
        if req_uid:
            return hmac.compare_digest(entry_uid, req_uid)
        # Backward-compat helper when callers only supply session token
        if entry_sess and req_sess:
            return hmac.compare_digest(entry_sess, req_sess)
        return False
    if entry_sess:
        return bool(req_sess) and hmac.compare_digest(entry_sess, req_sess)
    return True


class UploadSandboxManager:
    """Manages per-upload isolated temporary directories with user ownership, TTL & post-download cleanup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._uploads: dict[str, UploadEntry] = {}
        self._downloads: dict[str, DownloadEntry] = {}

    def register_upload(
        self,
        iso_dir: str,
        extract_dir: str,
        filename: str,
        size_bytes: int,
        owner_session: str = "",
        owner_user_id: str = "",
        ttl_seconds: float | None = None,
    ) -> UploadEntry:
        ttl = get_upload_ttl_seconds() if ttl_seconds is None else ttl_seconds
        now = time.time()
        tok = secrets.token_urlsafe(24)
        entry = UploadEntry(
            upload_token=tok,
            iso_dir=iso_dir,
            extract_dir=extract_dir,
            filename=filename,
            size_bytes=size_bytes,
            created_at=now,
            expires_at=now + ttl,
            owner_session=owner_session,
            owner_user_id=owner_user_id,
        )
        with self._lock:
            self._uploads[tok] = entry
        return entry

    def check_upload_access(
        self,
        token: str,
        *,
        owner_session: str = "",
        owner_user_id: str = "",
    ) -> tuple[str, UploadEntry | None]:
        if not token:
            return "not_found", None
        now = time.time()
        with self._lock:
            entry = self._uploads.get(token)
            if not entry:
                return "not_found", None
            if entry.expires_at < now:
                self._remove_upload_locked(token)
                return "not_found", None
            if not _owner_matches(entry.owner_user_id, entry.owner_session, owner_user_id, owner_session):
                return "forbidden", None
            return "ok", entry

    def get_upload(self, token: str, owner_session: str = "", owner_user_id: str = "") -> UploadEntry | None:
        status, entry = self.check_upload_access(token, owner_session=owner_session, owner_user_id=owner_user_id)
        return entry if status == "ok" else None

    def register_download(
        self,
        upload_entry: UploadEntry,
        file_path: str,
        download_name: str,
    ) -> DownloadEntry:
        abs_iso = os.path.realpath(upload_entry.iso_dir)
        abs_file = os.path.realpath(file_path)
        if not (abs_file == abs_iso or abs_file.startswith(abs_iso + os.sep)):
            raise ValueError("Refused to register download outside isolated upload directory")
        dtok = secrets.token_urlsafe(24)
        dentry = DownloadEntry(
            download_token=dtok,
            upload_token=upload_entry.upload_token,
            iso_dir=upload_entry.iso_dir,
            file_path=abs_file,
            download_name=download_name,
            expires_at=upload_entry.expires_at,
            owner_session=upload_entry.owner_session,
            owner_user_id=upload_entry.owner_user_id,
        )
        with self._lock:
            self._downloads[dtok] = dentry
            if upload_entry.upload_token in self._uploads:
                self._uploads[upload_entry.upload_token].download_tokens.add(dtok)
        return dentry

    def check_download_access(
        self,
        token: str,
        *,
        owner_session: str = "",
        owner_user_id: str = "",
    ) -> tuple[str, DownloadEntry | None]:
        if not token:
            return "not_found", None
        now = time.time()
        with self._lock:
            dentry = self._downloads.get(token)
            if not dentry:
                return "not_found", None
            if dentry.expires_at < now:
                self._remove_upload_locked(dentry.upload_token)
                self._downloads.pop(token, None)
                return "not_found", None
            if not _owner_matches(dentry.owner_user_id, dentry.owner_session, owner_user_id, owner_session):
                return "forbidden", None
            return "ok", dentry

    def get_download(self, token: str, owner_session: str = "", owner_user_id: str = "") -> DownloadEntry | None:
        status, dentry = self.check_download_access(token, owner_session=owner_session, owner_user_id=owner_user_id)
        return dentry if status == "ok" else None

    def cleanup_upload(self, upload_token: str) -> None:
        """Immediately remove an upload entry, its download tokens, and its isolated directory."""
        iso_dir = ""
        with self._lock:
            u = self._uploads.pop(upload_token, None)
            if u:
                iso_dir = u.iso_dir
                for dt in list(u.download_tokens):
                    self._downloads.pop(dt, None)
        if iso_dir:
            shutil.rmtree(iso_dir, ignore_errors=True)

    def cleanup_after_download(self, download_token: str) -> None:
        """Delete the isolated directory and all associated tokens once downloaded."""
        iso_dir = ""
        with self._lock:
            dentry = self._downloads.pop(download_token, None)
            if dentry:
                iso_dir = dentry.iso_dir
                self._remove_upload_locked(dentry.upload_token, delete_disk=False)
        if iso_dir:
            shutil.rmtree(iso_dir, ignore_errors=True)

    def sweep_expired(self, now: float | None = None) -> int:
        cur = time.time() if now is None else now
        dirs_to_delete: list[str] = []
        with self._lock:
            expired_uploads = [tok for tok, u in self._uploads.items() if u.expires_at <= cur]
            for tok in expired_uploads:
                u = self._uploads.pop(tok, None)
                if u:
                    for dt in list(u.download_tokens):
                        self._downloads.pop(dt, None)
                    dirs_to_delete.append(u.iso_dir)
            expired_downloads = [dt for dt, d in self._downloads.items() if d.expires_at <= cur]
            for dt in expired_downloads:
                d = self._downloads.pop(dt, None)
                if d and d.iso_dir not in dirs_to_delete:
                    dirs_to_delete.append(d.iso_dir)
        for dpath in dirs_to_delete:
            shutil.rmtree(dpath, ignore_errors=True)
        return len(dirs_to_delete)

    def cleanup_all(self) -> None:
        dirs_to_delete: list[str] = []
        with self._lock:
            for u in self._uploads.values():
                dirs_to_delete.append(u.iso_dir)
            for d in self._downloads.values():
                if d.iso_dir not in dirs_to_delete:
                    dirs_to_delete.append(d.iso_dir)
            self._uploads.clear()
            self._downloads.clear()
        for dpath in dirs_to_delete:
            shutil.rmtree(dpath, ignore_errors=True)

    def _remove_upload_locked(self, upload_token: str, *, delete_disk: bool = True) -> None:
        u = self._uploads.pop(upload_token, None)
        if not u:
            return
        for dt in list(u.download_tokens):
            self._downloads.pop(dt, None)
        if delete_disk:
            shutil.rmtree(u.iso_dir, ignore_errors=True)


USERS = UserAccountStore()
SESSIONS = SessionManager(ttl_seconds=SESSION_TTL_SEC)
REGISTER_LIMITER = SlidingWindowRateLimiter()
LOGIN_LIMITER = SlidingWindowRateLimiter()
UPLOAD_LIMITER = SlidingWindowRateLimiter()
CONCURRENCY = ConcurrencyGuard()
SANDBOX = UploadSandboxManager()


def _start_sweeper_thread(stop_event: threading.Event, interval_sec: float = 30.0) -> threading.Thread:
    def _loop() -> None:
        while not stop_event.wait(interval_sec):
            try:
                SANDBOX.sweep_expired()
            except Exception:
                pass

    th = threading.Thread(target=_loop, name="mcl10n-ttl-sweeper", daemon=True)
    th.start()
    return th


def _parse_boundary(content_type: str) -> bytes | None:
    if "multipart/form-data" not in content_type.lower():
        return None
    m = re.search(r'boundary=(?:"([^"]+)"|([^;\s]+))', content_type, flags=re.IGNORECASE)
    if not m:
        return None
    val = (m.group(1) or m.group(2) or "").strip()
    return val.encode("ascii", errors="ignore") if val else None


def _parse_content_disposition(header_val: str) -> tuple[str, str]:
    name_m = re.search(r'\bname="([^"]*)"', header_val)
    fn_m = re.search(r'\bfilename="([^"]*)"', header_val)
    if not fn_m:
        fn_m = re.search(r"\bfilename\*=UTF-8''([^;\s]+)", header_val, flags=re.IGNORECASE)
    return (name_m.group(1) if name_m else ""), (fn_m.group(1) if fn_m else "")


class UploadError(Exception):
    def __init__(self, message: str, status: int = 400, headers: list[tuple[str, str]] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.headers = headers or []


def _stream_multipart_zip(
    rfile,
    content_length: int,
    boundary: bytes,
    dest_zip_path: str,
    max_bytes: int,
) -> tuple[str, int]:
    """Stream multipart/form-data field `file` (.zip) directly to disk with strict size enforcement."""
    if content_length > max_bytes + 65_536:
        raise UploadError(f"上传文件超过大小上限 ({get_max_upload_mb():g} MB)", status=413)

    delim = b"--" + boundary
    end_marker = b"\r\n" + delim
    remaining = content_length
    buf = b""
    chunk_size = 65_536

    def _read_more() -> bool:
        nonlocal remaining, buf
        if remaining <= 0:
            return False
        to_read = min(chunk_size, remaining)
        data = rfile.read(to_read)
        if not data:
            remaining = 0
            return False
        remaining -= len(data)
        buf += data
        return True

    while delim not in buf:
        if len(buf) > 131_072:
            raise UploadError("无效的 multipart/form-data 请求体", status=400)
        if not _read_more():
            raise UploadError("未找到 multipart 边界", status=400)

    idx = buf.index(delim)
    buf = buf[idx + len(delim):]

    while True:
        while len(buf) < 4 and _read_more():
            pass
        if buf.startswith(b"--"):
            raise UploadError("未找到名为 file 的上传字段", status=400)
        if buf.startswith(b"\r\n"):
            buf = buf[2:]
        elif buf.startswith(b"\n"):
            buf = buf[1:]

        while b"\r\n\r\n" not in buf:
            if len(buf) > 65_536:
                raise UploadError("Multipart 头部过长", status=400)
            if not _read_more():
                raise UploadError("Multipart 头部不完整", status=400)

        h_end = buf.index(b"\r\n\r\n")
        raw_headers = buf[:h_end].decode("utf-8", errors="replace")
        buf = buf[h_end + 4:]

        disp = ""
        for line in raw_headers.split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                disp = line.split(":", 1)[1].strip()
                break
        field_name, filename = _parse_content_disposition(disp)

        if field_name == "file":
            base_name = os.path.basename(filename.replace("\\", "/")).strip()
            if not base_name or not base_name.lower().endswith(".zip"):
                raise UploadError("只接受 .zip 格式的整合包压缩文件", status=400)

            written = 0
            with open(dest_zip_path, "wb") as out_f:
                while True:
                    pos = buf.find(end_marker)
                    if pos != -1:
                        tail = buf[:pos]
                        written += len(tail)
                        if written > max_bytes:
                            raise UploadError(f"上传文件超过大小上限 ({get_max_upload_mb():g} MB)", status=413)
                        if tail:
                            out_f.write(tail)
                        return base_name, written

                    safe_len = len(buf) - len(end_marker)
                    if safe_len > 0:
                        written += safe_len
                        if written > max_bytes:
                            raise UploadError(f"上传文件超过大小上限 ({get_max_upload_mb():g} MB)", status=413)
                        out_f.write(buf[:safe_len])
                        buf = buf[safe_len:]

                    if not _read_more():
                        raise UploadError("上传流意外中断，未检测到结束边界", status=400)

        while True:
            pos = buf.find(end_marker)
            if pos != -1:
                buf = buf[pos + len(end_marker):]
                break
            keep = min(len(buf), len(end_marker))
            buf = buf[-keep:] if keep else b""
            if not _read_more():
                raise UploadError("未找到名为 file 的上传字段", status=400)


def safe_extract_zip(
    zip_path: str,
    extract_dir: str,
    max_unpacked_bytes: int | None = None,
    max_jars: int | None = None,
) -> None:
    """Validate and extract a zip strictly inside extract_dir, blocking Zip Slip, symlinks, jar overflow, and zip bombs."""
    os.makedirs(extract_dir, exist_ok=True)
    real_root = os.path.realpath(extract_dir)
    cap_bytes = get_max_unpacked_bytes() if max_unpacked_bytes is None else max_unpacked_bytes
    jar_cap = get_max_jars_per_upload() if max_jars is None else max_jars

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile:
        raise UploadError("无效或损坏的 .zip 压缩包", status=400)

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise UploadError(f"压缩包内文件数量过多（超过 {MAX_ZIP_ENTRIES} 个上限）", status=400)

        total_uncompressed = 0
        jar_count = 0
        validated: list[tuple[zipfile.ZipInfo, str]] = []
        for info in infos:
            raw_name = info.filename
            norm = raw_name.replace("\\", "/")

            # Reject symlinks (Unix mode bits stored in upper 16 bits of external_attr)
            unix_mode = info.external_attr >> 16
            if unix_mode and stat.S_ISLNK(unix_mode):
                raise UploadError(f"压缩包包含被禁止的符号链接条目: {raw_name}", status=400)

            # Reject absolute paths, Windows drive letters, null bytes, and parent traversal
            if "\x00" in norm or norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
                raise UploadError(f"压缩包包含非法绝对路径条目: {raw_name}", status=400)
            parts = [p for p in PurePosixPath(norm).parts if p not in ("", ".")]
            if any(p == ".." for p in parts):
                raise UploadError(f"压缩包包含非法路径穿越条目 (Zip Slip): {raw_name}", status=400)

            if not parts:
                continue

            target_path = os.path.realpath(os.path.join(real_root, *parts))
            if target_path != real_root and not target_path.startswith(real_root + os.sep):
                raise UploadError(f"压缩包条目越界目录: {raw_name}", status=400)

            if not info.is_dir() and norm.lower().endswith(".jar"):
                jar_count += 1
                if jar_count > jar_cap:
                    raise UploadError(f"压缩包内 .jar 文件数量超过上限（最多 {jar_cap} 个）", status=400)

            entry_size = max(0, info.file_size)
            comp_size = max(0, info.compress_size)
            if entry_size >= ZIP_BOMB_MIN_ENTRY_BYTES:
                if comp_size == 0 or (entry_size / comp_size) > ZIP_BOMB_RATIO_THRESHOLD:
                    raise UploadError("检测到异常压缩比（疑似 Zip Bomb），已中止解压并清理", status=413)

            total_uncompressed += entry_size
            if total_uncompressed > cap_bytes:
                raise UploadError(
                    f"压缩包解压后总体积超过安全上限 ({get_max_unpacked_mb():g} MB，疑似压缩炸弹)",
                    status=413,
                )

            validated.append((info, target_path))

        # Perform streaming extraction ONLY after every single entry passed header validation
        extracted_bytes = 0
        for info, target_path in validated:
            if info.is_dir():
                os.makedirs(target_path, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            entry_written = 0
            comp_size = max(0, info.compress_size)
            with zf.open(info, "r") as src, open(target_path, "wb") as dst:
                while True:
                    chunk = src.read(65_536)
                    if not chunk:
                        break
                    clen = len(chunk)
                    extracted_bytes += clen
                    entry_written += clen
                    if extracted_bytes > cap_bytes:
                        raise UploadError(
                            f"压缩包实际解压体积超过安全上限 ({get_max_unpacked_mb():g} MB)",
                            status=413,
                        )
                    if entry_written >= ZIP_BOMB_MIN_ENTRY_BYTES:
                        if comp_size == 0 or (entry_written / comp_size) > ZIP_BOMB_RATIO_THRESHOLD:
                            raise UploadError("检测到异常解压膨胀比（疑似 Zip Bomb），已中止并清理", status=413)
                    dst.write(chunk)


def _zip_directory(src_dir: str, out_zip: str) -> None:
    os.makedirs(os.path.dirname(out_zip), exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(src_dir):
            for fname in sorted(files):
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, src_dir).replace("\\", "/")
                zf.write(full, rel)


def _load_workbench_html() -> bytes:
    with open(WORKBENCH_HTML_PATH, "r", encoding="utf-8") as f:
        html = f.read().replace("__APP_VERSION__", __version__)
    return html.encode("utf-8")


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


def _open_native_file_dialog(title: str = "选择补丁文件") -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        fp = filedialog.askopenfilename(title=title, filetypes=[("MCL10N Hotfix Patch", "*.zip"), ("All files", "*.*")])
        root.destroy()
        return fp or ""
    except Exception:
        return ""


class WorkbenchHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _client_ip(self) -> str:
        peer = self.client_address[0] if self.client_address else "unknown"
        # Never trust X-Forwarded-For: Render's edge appends to whatever the
        # client sent instead of clearing it, so its leftmost value is
        # client-forgeable and would bypass per-IP rate limits.
        # In online mode the service sits behind Cloudflare (Render's edge),
        # which overwrites CF-Connecting-IP / True-Client-IP with the real
        # client address and rejects client-supplied CF-Connecting-IP.
        # Only honour those headers when the direct peer is a private or
        # loopback proxy address, so a directly exposed instance cannot be
        # spoofed by a public client sending the headers itself.
        if is_online_mode():
            try:
                peer_ip = ipaddress.ip_address(peer)
            except ValueError:
                peer_ip = None
            if peer_ip is not None and (peer_ip.is_private or peer_ip.is_loopback):
                for header in ("CF-Connecting-IP", "True-Client-IP"):
                    value = self.headers.get(header, "").strip()
                    if not value:
                        continue
                    try:
                        return str(ipaddress.ip_address(value))
                    except ValueError:
                        continue
        return peer

    def _build_session_cookie(self, token: str) -> str:
        cookie = f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/"
        if self.headers.get("X-Forwarded-Proto", "").lower() == "https":
            cookie += "; Secure"
        return cookie

    def _send_json(self, obj: dict, status: int = 200, extra_headers: list[tuple[str, str]] | None = None) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if self.close_connection:
            self.send_header("Connection", "close")
        for hk, hv in (extra_headers or []):
            self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()
        if self.close_connection:
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(0.15)
                deadline = time.monotonic() + 0.15
                drained = 0
                while time.monotonic() < deadline and drained < 524_288:
                    chunk = self.connection.recv(8192)
                    if not chunk:
                        break
                    drained += len(chunk)
            except OSError:
                pass

    def _send_html(self, raw: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length > 10 * 1024 * 1024:
            raise UploadError("JSON 请求体过大", status=413)
        body = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(body.decode("utf-8"))

    def _get_session_token(self) -> str:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return ""
        jar = SimpleCookie()
        try:
            jar.load(raw_cookie)
        except Exception:
            return ""
        morsel = jar.get(SESSION_COOKIE_NAME)
        return morsel.value if morsel else ""

    def _current_session(self) -> SessionRecord | None:
        if not is_auth_required():
            return SessionRecord(token="", user_id="local", username="local", role="local", expires_at=float("inf"))
        return SESSIONS.verify(self._get_session_token())

    def _drain_small_body(self, limit: int = 65_536) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            return
        if 0 < length <= limit:
            try:
                self.rfile.read(length)
            except Exception:
                pass

    def _require_auth(self, *, html_login: bool = False) -> SessionRecord | None:
        sess = self._current_session()
        if sess is not None:
            return sess
        self._drain_small_body()
        self.close_connection = True
        if html_login:
            self._send_html(_render_auth_html(), status=HTTPStatus.UNAUTHORIZED)
        else:
            self._send_json({"error": "未登录或会话已过期，请先登录"}, status=HTTPStatus.UNAUTHORIZED)
        return None

    def _check_online_path_fields(self, payload: dict) -> str | None:
        for key in FORBIDDEN_ONLINE_PATH_FIELDS:
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return key
            if val is not None and not isinstance(val, str) and bool(val):
                return key
        return None

    def _resolve_online_upload(self, payload: dict, sess: SessionRecord) -> UploadEntry:
        tok = str(payload.get("upload_token") or "").strip()
        if not tok:
            raise UploadError("线上模式请先上传整合包 .zip（缺少 upload_token）", status=400)
        access, entry = SANDBOX.check_upload_access(
            tok,
            owner_session=sess.token,
            owner_user_id=sess.user_id,
        )
        if access == "forbidden":
            raise UploadError("无权访问其他用户上传的整合包会话", status=HTTPStatus.FORBIDDEN)
        if access != "ok" or not entry or not os.path.isdir(entry.extract_dir):
            raise UploadError("上传的整合包已过期或已清理，请重新上传 .zip", status=400)
        return entry

    def _run_online_task(self, user_id: str, upload_entry: UploadEntry | None, fn):
        """Enforce per-user (1) + global concurrency limits and hard scan/package timeout (504)."""
        ok, msg = CONCURRENCY.try_acquire(
            user_id,
            max_global=get_max_concurrent_scans(),
            max_per_user=1,
        )
        if not ok:
            raise UploadError(msg, status=HTTPStatus.TOO_MANY_REQUESTS, headers=[("Retry-After", "5")])

        release_lock = threading.Lock()
        released = False
        timed_out = False

        def _release_once() -> None:
            nonlocal released
            with release_lock:
                if not released:
                    released = True
                    CONCURRENCY.release(user_id)

        done_evt = threading.Event()
        box: dict[str, object] = {}

        def _worker() -> None:
            try:
                box["result"] = fn()
            except BaseException as err:
                box["error"] = err
            finally:
                _release_once()
                done_evt.set()
                if timed_out and upload_entry is not None:
                    shutil.rmtree(upload_entry.iso_dir, ignore_errors=True)

        th = threading.Thread(target=_worker, name="mcl10n-online-task", daemon=True)
        th.start()

        timeout = get_scan_timeout_sec()
        if not done_evt.wait(timeout=timeout):
            timed_out = True
            _release_once()
            if upload_entry is not None:
                SANDBOX.cleanup_upload(upload_entry.upload_token)
            raise UploadError(
                f"任务执行超过 {timeout:g} 秒上限，已中止并清理临时隔离目录",
                status=HTTPStatus.GATEWAY_TIMEOUT,
            )

        if "error" in box:
            err = box["error"]
            if isinstance(err, UploadError):
                raise err
            raise RuntimeError(str(err))
        return box.get("result")

    def _local_request_ok(self) -> bool:
        """Local mode: reject DNS-rebinding / cross-site requests (issue #8)."""
        if is_online_mode():
            return True
        host = (self.headers.get("Host") or "").strip().lower()
        hostname = host.rsplit(":", 1)[0].strip("[]") if host else ""
        if hostname not in ("127.0.0.1", "localhost", "::1"):
            self._send_json({"error": "forbidden host"}, status=HTTPStatus.FORBIDDEN)
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin:
            ohost = (urlparse(origin).hostname or "").lower()
            if ohost not in ("127.0.0.1", "localhost", "::1"):
                self._send_json({"error": "forbidden origin"}, status=HTTPStatus.FORBIDDEN)
                return False
        return True

    def do_GET(self) -> None:
        if not self._local_request_ok():
            return
        parsed = urlparse(self.path)

        # Public health check (no auth, no extra metadata)
        if parsed.path == "/health":
            return self._send_json({"status": "ok"}, status=HTTPStatus.OK)

        if parsed.path in ("/", "/index.html"):
            if self._require_auth(html_login=True) is None:
                return
            return self._send_html(_load_workbench_html(), status=HTTPStatus.OK)

        sess = self._require_auth(html_login=False)
        if sess is None:
            return

        if parsed.path == "/api/config":
            online = is_online_mode()
            multi = is_multiuser_mode()
            return self._send_json({
                "online_mode": online,
                "multiuser_mode": multi,
                "auth_enabled": is_auth_required(),
                "username": sess.username if is_auth_required() else "",
                "role": sess.role if is_auth_required() else "local",
                "max_upload_mb": get_max_upload_mb(),
                "max_unpacked_mb": get_max_unpacked_mb(),
                "max_jars_per_upload": get_max_jars_per_upload(),
                "max_scans_per_hour": get_max_scans_per_hour(),
                "max_concurrent_scans": get_max_concurrent_scans(),
                "scan_timeout_sec": get_scan_timeout_sec(),
                "upload_ttl_min": get_upload_ttl_min(),
                "disabled_endpoints": sorted(ONLINE_DISABLED_ENDPOINTS.keys()) if online else [],
            })

        if parsed.path.startswith("/api/download/"):
            dtok = parsed.path[len("/api/download/"):].strip("/")
            access, dentry = SANDBOX.check_download_access(
                dtok,
                owner_session=sess.token,
                owner_user_id=sess.user_id,
            )
            if access == "forbidden":
                return self._send_json({"error": "无权下载其他用户的打包文件"}, status=HTTPStatus.FORBIDDEN)
            if access != "ok" or not dentry or not os.path.isfile(dentry.file_path):
                return self._send_json({"error": "下载链接无效、已过期或已自动清理"}, status=404)
            try:
                fsize = os.path.getsize(dentry.file_path)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(fsize))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                safe_ascii = re.sub(r'[^A-Za-z0-9._-]+', '_', dentry.download_name) or "pack.zip"
                self.send_header(
                    "Content-Disposition",
                    f"attachment; filename=\"{safe_ascii}\"; filename*=UTF-8''{quote(dentry.download_name)}",
                )
                self.end_headers()
                with open(dentry.file_path, "rb") as fp:
                    while True:
                        chunk = fp.read(65_536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            finally:
                SANDBOX.cleanup_after_download(dtok)
            return

        if parsed.path == "/api/launchers/guides":
            return self._send_json({"guides": LAUNCHER_GUIDES})

        if parsed.path == "/api/launchers/detect":
            if is_online_mode():
                return self._send_json({"error": ONLINE_DISABLED_ENDPOINTS["/api/launchers/detect"]}, status=HTTPStatus.FORBIDDEN)
            return self._send_json(detect_installed_launchers())

        if parsed.path == "/api/launchers/one-click/status":
            if is_online_mode():
                return self._send_json({"error": ONLINE_DISABLED_ENDPOINTS["/api/launchers/one-click/status"]}, status=HTTPStatus.FORBIDDEN)
            qs = parse_qs(parsed.query)
            jid = (qs.get("id") or [""])[0].strip()
            job = ONE_CLICK_JOBS.get(jid)
            if not job:
                return self._send_json({"error": "任务不存在或已过期"}, status=404)
            return self._send_json(job)

        if parsed.path == "/api/registry":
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
            summary = reg.summary()
            if is_online_mode():
                summary["library_dir"] = "只读挂载（演示模式隐藏服务器路径）"
            return self._send_json({"summary": summary, "catalog": catalog})

        if parsed.path == "/api/glossary":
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
            return self._send_json({"meta": g.meta, "locale": loc, "disambiguation_rules": rules, "terms": terms})

        return self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        if not self._local_request_ok():
            return
        parsed = urlparse(self.path)
        online = is_online_mode()
        multi = is_multiuser_mode()

        # Authentication endpoints (exempt from auth guard)
        if parsed.path == "/api/register":
            if not multi:
                self._drain_small_body()
                return self._send_json({"error": "当前模式未开放自助注册"}, status=HTTPStatus.FORBIDDEN)
            try:
                payload = self._read_json()
            except Exception:
                return self._send_json({"error": "无效的 JSON 请求"}, status=400)

            ip = self._client_ip()
            ok, retry_after = REGISTER_LIMITER.check_and_record(ip, get_max_reg_per_ip_hour(), 3600.0)
            if not ok:
                return self._send_json(
                    {"error": f"同一 IP 注册过于频繁（每小时最多 {get_max_reg_per_ip_hour()} 次），请约 {retry_after} 秒后再试"},
                    status=HTTPStatus.TOO_MANY_REQUESTS,
                    extra_headers=[("Retry-After", str(retry_after))],
                )
            try:
                user = USERS.register(str(payload.get("username") or ""), str(payload.get("password") or ""))
            except ValueError as ve:
                return self._send_json({"error": str(ve)}, status=HTTPStatus.BAD_REQUEST)

            rec = SESSIONS.create(user_id=user.user_id, username=user.username, role=user.role)
            cookie = self._build_session_cookie(rec.token)
            return self._send_json(
                {"ok": True, "username": user.username, "role": user.role},
                status=HTTPStatus.CREATED,
                extra_headers=[("Set-Cookie", cookie)],
            )

        if parsed.path == "/api/login":
            ok, retry_after = LOGIN_LIMITER.check_and_record(self._client_ip(), 20, 3600.0)
            if not ok:
                return self._send_json({"error": "登录尝试过于频繁，请稍后再试"}, status=HTTPStatus.TOO_MANY_REQUESTS, extra_headers=[("Retry-After", str(retry_after))])
            try:
                payload = self._read_json()
            except Exception:
                return self._send_json({"error": "无效的 JSON 请求"}, status=400)

            expected = get_auth_password()
            if not is_auth_required():
                return self._send_json({"ok": True, "auth_enabled": False})

            if not multi:
                submitted = str(payload.get("password") or "")
                if not hmac.compare_digest(submitted, expected):
                    return self._send_json({"error": "访问密码错误"}, status=HTTPStatus.UNAUTHORIZED)
                rec = SESSIONS.create(user_id="admin", username="admin", role="admin")
                cookie = self._build_session_cookie(rec.token)
                return self._send_json({"ok": True, "username": "admin", "role": "admin"}, status=HTTPStatus.OK, extra_headers=[("Set-Cookie", cookie)])

            uname = str(payload.get("username") or "").strip()
            submitted = str(payload.get("password") or "")
            if uname.lower() in ("", "admin") and expected:
                if hmac.compare_digest(submitted, expected):
                    rec = SESSIONS.create(user_id="admin", username="admin", role="admin")
                    cookie = self._build_session_cookie(rec.token)
                    return self._send_json({"ok": True, "username": "admin", "role": "admin"}, status=HTTPStatus.OK, extra_headers=[("Set-Cookie", cookie)])
                return self._send_json({"error": "管理员密码错误"}, status=HTTPStatus.UNAUTHORIZED)

            user = USERS.authenticate(uname, submitted)
            if not user:
                return self._send_json({"error": "账号名或密码错误"}, status=HTTPStatus.UNAUTHORIZED)
            rec = SESSIONS.create(user_id=user.user_id, username=user.username, role=user.role)
            cookie = self._build_session_cookie(rec.token)
            return self._send_json(
                {"ok": True, "username": user.username, "role": user.role},
                status=HTTPStatus.OK,
                extra_headers=[("Set-Cookie", cookie)],
            )

        if parsed.path == "/api/logout":
            SESSIONS.revoke(self._get_session_token())
            clear_cookie = f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
            return self._send_json({"ok": True}, status=HTTPStatus.OK, extra_headers=[("Set-Cookie", clear_cookie)])

        # Enforce session authentication on all other /api/* endpoints
        sess = self._require_auth(html_login=False)
        if sess is None:
            return

        # Multipart upload endpoint (must run before _read_json)
        if parsed.path == "/api/upload":
            return self._handle_upload(sess)

        # Block endpoints disabled in online mode (403)
        if online and parsed.path in ONLINE_DISABLED_ENDPOINTS:
            self._drain_small_body()
            return self._send_json({"error": ONLINE_DISABLED_ENDPOINTS[parsed.path]}, status=HTTPStatus.FORBIDDEN)

        try:
            payload = self._read_json()

            # Block arbitrary server path fields in online mode (400)
            if online:
                bad_field = self._check_online_path_fields(payload)
                if bad_field:
                    return self._send_json(
                        {"error": f"线上模式禁止传入服务器路径字段 `{bad_field}`，请先通过上传 .zip 获取隔离会话"},
                        status=HTTPStatus.BAD_REQUEST,
                    )

            if parsed.path == "/api/pick-folder":
                chosen = _open_native_folder_dialog(payload.get("title", "选择资料夹"))
                return self._send_json({"path": chosen})

            if parsed.path == "/api/pick-file":
                chosen = _open_native_file_dialog(payload.get("title", "选择补丁文件"))
                return self._send_json({"path": chosen})

            if parsed.path == "/api/launchers/one-click":
                inst = (payload.get("instance") or "").strip()
                if not inst:
                    return self._send_json({"error": "请指定启动器整合包目录"}, 400)
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                mode = payload.get("mode", "all_verified")
                install_mode = str(payload.get("install_mode") or "inplace").strip()
                lname = str(payload.get("launcher_name") or "").strip()
                return self._send_json(one_click_localize_instance(
                    inst,
                    target_locale=loc,
                    mode=mode,
                    install_mode=install_mode,
                    launcher_name=lname,
                ))

            if parsed.path == "/api/launchers/one-click/start":
                inst = (payload.get("instance") or "").strip()
                if not inst:
                    return self._send_json({"error": "请指定启动器整合包目录"}, 400)
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                mode = payload.get("mode", "all_verified")
                install_mode = str(payload.get("install_mode") or "inplace").strip()
                lname = str(payload.get("launcher_name") or "").strip()
                jid = ONE_CLICK_JOBS.start(
                    inst,
                    target_locale=loc,
                    mode=mode,
                    install_mode=install_mode,
                    launcher_name=lname,
                )
                return self._send_json({"job_id": jid, "status": "running"})

            if parsed.path == "/api/patch/export":
                reg = VerifiedModRegistry()
                patch_name = (payload.get("patch_name") or "Community Hotfix Patch").strip()
                author = (payload.get("author") or "").strip()
                desc = (payload.get("description") or "").strip()
                ns_raw = (payload.get("namespaces") or "").strip()
                ns_list = [x.strip() for x in ns_raw.split(",") if x.strip()] if ns_raw else None
                safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in patch_name)[:48] or "hotfix"
                out_zip = os.path.join(ROOT_DIR, "workspace", "patches", f"{safe}.mcl10n-patch.zip")
                return self._send_json(export_hotfix_patch(
                    reg,
                    out_zip,
                    patch_name=patch_name,
                    author=author,
                    description=desc,
                    namespaces=ns_list,
                    include_tier1_if_named=bool(payload.get("include_tier1", False)),
                ))

            if parsed.path == "/api/patch/inspect":
                pz = (payload.get("patch_zip") or "").strip()
                return self._send_json(inspect_hotfix_patch(pz))

            if parsed.path == "/api/patch/import":
                pz = (payload.get("patch_zip") or "").strip()
                reg = VerifiedModRegistry()
                return self._send_json(import_hotfix_patch(
                    reg,
                    pz,
                    overwrite_existing=bool(payload.get("overwrite", True)),
                ))

            if parsed.path == "/api/patch/feed-check":
                feed_url = (payload.get("feed_url") or "").strip()
                if not feed_url:
                    return self._send_json({"error": "请填写云端热修订阅源 URL 或本地 hotfix_feed.json 路径"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(check_hotfix_feed(feed_url, reg))

            if parsed.path == "/api/patch/feed-install":
                entry = payload.get("entry")
                if not isinstance(entry, dict):
                    return self._send_json({"error": "无效的补丁订阅条目"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(install_hotfix_from_feed(reg, entry, os.path.join(CACHE_DIR, "hotfix_downloads")))

            if parsed.path == "/api/glossary/sync":
                src = (payload.get("source") or "").strip()
                alias = (payload.get("alias") or "").strip()
                if not src:
                    return self._send_json({"error": "请填写远端术语表 URL 或本地 JSON 路径"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(sync_remote_glossary(reg, src, alias=alias))

            if parsed.path == "/api/qa-lint":
                mode = payload.get("mode", "all_verified")
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_qa():
                        scan = scan_target_folder(up.extract_dir, recursive=True)
                        reg = VerifiedModRegistry()
                        return run_modpack_qa_lint(scan, reg, mode=mode, target_locale=loc)
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_qa))
                inst = (payload.get("instance") or "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=True)
                reg = VerifiedModRegistry()
                return self._send_json(run_modpack_qa_lint(scan, reg, mode=mode, target_locale=loc))

            if parsed.path == "/api/extras-scan":
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_ext():
                        res = scan_modpack_extras(up.extract_dir, target_locale=loc)
                        res["kubejs_lang"].pop("missing_by_ns", None)
                        res["kubejs_scripts"].pop("by_file", None)
                        res["fancymenu"].pop("missing_by_file", None)
                        return res
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_ext))
                inst = (payload.get("instance") or "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                res = scan_modpack_extras(inst, target_locale=loc)
                res["kubejs_lang"].pop("missing_by_ns", None)
                res["kubejs_scripts"].pop("by_file", None)
                res["fancymenu"].pop("missing_by_file", None)
                return self._send_json(res)

            if parsed.path == "/api/extras-export-ai":
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                reg = VerifiedModRegistry()
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_ext_ai():
                        base_name = os.path.splitext(up.filename)[0] or "Modpack"
                        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name)
                        out_dir = os.path.join(up.iso_dir, "out_extras_ai")
                        res = export_extras_ai_bundle(up.extract_dir, out_dir, reg, target_locale=loc)
                        dl_name = f"{safe}-Extras-AI-{loc.upper()}.zip"
                        dl_zip = os.path.join(up.iso_dir, "out", dl_name)
                        _zip_directory(out_dir, dl_zip)
                        dl = SANDBOX.register_download(up, dl_zip, dl_name)
                        return {
                            "total_items_exported": res.get("total_items_exported", 0),
                            "target_locale": loc,
                            "download_token": dl.download_token,
                            "download_url": f"/api/download/{dl.download_token}",
                            "filename": dl.download_name,
                            "out_dir": dl.download_name,
                        }
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_ext_ai))
                inst = (payload.get("instance") or "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                safe = (os.path.basename(inst) or "Modpack").replace(" ", "_")
                out_dir = os.path.join(ROOT_DIR, "workspace", "extras_ai_tasks", f"{safe}_{loc}")
                return self._send_json(export_extras_ai_bundle(inst, out_dir, reg, target_locale=loc))

            if parsed.path == "/api/extras-kubejs-cn2tw":
                inst = (payload.get("instance") or "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
                return self._send_json(convert_kubejs_cn_to_tw(inst, reg))

            if parsed.path == "/api/extras-apply":
                inst = (payload.get("instance") or "").strip()
                bundle_dir = (payload.get("bundle_dir") or "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst) or not os.path.isdir(bundle_dir):
                    return self._send_json({"error": "整合包目录或译文目录不存在"}, 400)
                return self._send_json(apply_extras_translations(inst, bundle_dir, target_locale=loc))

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
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                tmpl_match = bool(payload.get("template_match", False))
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_scan():
                        scan = scan_target_folder(up.extract_dir, recursive=recursive)
                        reg = VerifiedModRegistry()
                        res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
                        res.pop("matched_lang", None)
                        res.pop("matched_books", None)
                        return res
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_scan))
                inst = payload.get("instance", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
                res.pop("matched_lang", None)
                res.pop("matched_books", None)
                return self._send_json(res)

            if parsed.path == "/api/strict-package":
                if online and payload.get("install"):
                    return self._send_json({"error": "线上模式已停用直接安装至本机整合包 (install)，请生成并下载 .zip"}, status=HTTPStatus.FORBIDDEN)
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                output_in_target = bool(payload.get("output_in_target", False))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                tmpl_match = bool(payload.get("template_match", False))
                desc = (
                    f"已驗證模組繁體中文（台灣正體）漢化包 ({mode})"
                    if loc == "zh_tw"
                    else f"已验证模组简体中文汉化包 ({mode})"
                )
                suffix = loc.upper()
                reg = VerifiedModRegistry()

                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_pkg():
                        scan = scan_target_folder(up.extract_dir, recursive=recursive)
                        res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
                        base_name = os.path.splitext(up.filename)[0] or scan.modpack_name or "Modpack"
                        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name)
                        dl_name = f"{safe_name}-Verified-{suffix}.zip"
                        out_zip = os.path.join(up.iso_dir, "out", dl_name)
                        info = build_resource_pack(
                            out_zip,
                            lang_files=res["matched_lang"],
                            extra_assets=res["matched_books"],
                            mc_version=scan.mc_version or "1.20.1",
                            description=desc,
                            target_locale=loc,
                        )
                        dl = SANDBOX.register_download(up, out_zip, dl_name)
                        return {
                            "namespaces": info["namespaces"],
                            "lang_keys": info["lang_keys"],
                            "extra_assets": info.get("extra_assets", 0),
                            "size_bytes": info["size_bytes"],
                            "target_locale": info["target_locale"],
                            "download_token": dl.download_token,
                            "download_url": f"/api/download/{dl.download_token}",
                            "filename": dl.download_name,
                            "output_zip": dl.download_name,
                        }
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_pkg))

                inst = payload.get("instance", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
                safe_name = (scan.modpack_name or os.path.basename(inst) or "SelectedFolder").replace(" ", "_")
                out_zip = (
                    os.path.join(inst, f"{safe_name}-Verified-{suffix}.zip")
                    if output_in_target
                    else os.path.join(ROOT_DIR, "workspace", "dist", f"{safe_name}-Verified-{suffix}.zip")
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
                mode = payload.get("mode", "all_verified")
                recursive = bool(payload.get("recursive", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                reg = VerifiedModRegistry()
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_ai():
                        scan = scan_target_folder(up.extract_dir, recursive=recursive)
                        base_name = os.path.splitext(up.filename)[0] or "Modpack"
                        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name)
                        out_dir = os.path.join(up.iso_dir, "out_ai_task")
                        res = reg.export_ai_task_bundle(scan, out_dir, mode=mode, target_locale=loc)
                        dl_name = f"{safe_name}-AI-Task-{loc.upper()}.zip"
                        dl_zip = os.path.join(up.iso_dir, "out", dl_name)
                        _zip_directory(out_dir, dl_zip)
                        dl = SANDBOX.register_download(up, dl_zip, dl_name)
                        return {
                            "target_locale": res["target_locale"],
                            "mods_exported": res["mods_exported"],
                            "total_missing_keys": res["total_missing_keys"],
                            "download_token": dl.download_token,
                            "download_url": f"/api/download/{dl.download_token}",
                            "filename": dl.download_name,
                            "out_dir": dl.download_name,
                        }
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_ai))
                inst = payload.get("instance", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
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
                if online:
                    utok = str(payload.get("upload_token") or "").strip()
                    if utok:
                        access, up = SANDBOX.check_upload_access(
                            utok,
                            owner_session=sess.token,
                            owner_user_id=sess.user_id,
                        )
                        if access == "forbidden":
                            return self._send_json({"error": "无权访问其他用户上传的整合包会话"}, status=HTTPStatus.FORBIDDEN)
                        if up and os.path.isdir(up.extract_dir):
                            sc = scan_target_folder(up.extract_dir, recursive=True)
                            en_ref = dict(sc.mod_en.get(ns, {}))
                            if ns in sc.rp_en:
                                en_ref.update(sc.rp_en[ns])
                else:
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
                preview_only = bool(payload.get("preview_only", True))
                if online and not preview_only:
                    return self._send_json({"error": "线上模式禁止写入共用翻译库（仅支持只读预览）"}, status=HTTPStatus.FORBIDDEN)
                ns = payload.get("namespace", "").strip()
                find_text = payload.get("find_text", "")
                replace_text = payload.get("replace_text", "")
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not ns or not find_text:
                    return self._send_json({"error": "请指定命名空间与查找文本"}, 400)
                reg = VerifiedModRegistry()
                en_ref = {}
                if not online:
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
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_ftb():
                        reg = VerifiedModRegistry()
                        res = scan_ftb_quests(up.extract_dir, reg, target_locale=loc)
                        res.pop("missing_by_file", None)
                        res.pop("tm_hits_by_file", None)
                        res["quests_dir"] = "上传隔离目录" if res.get("quests_dir") else ""
                        return res
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_ftb))
                inst = payload.get("instance", "").strip()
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
                chapter = payload.get("chapter", "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                reg = VerifiedModRegistry()
                if online:
                    up = self._resolve_online_upload(payload, sess)
                    def _do_ftb_ai():
                        base_name = os.path.splitext(up.filename)[0] or "Modpack"
                        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name)
                        out_dir = os.path.join(up.iso_dir, "out_ftb_ai")
                        res = export_ftb_ai_task_bundle(up.extract_dir, out_dir, reg, chapter_filter=chapter, target_locale=loc)
                        dl_name = f"{safe}-FTB-AI-{loc.upper()}.zip"
                        dl_zip = os.path.join(up.iso_dir, "out", dl_name)
                        _zip_directory(out_dir, dl_zip)
                        dl = SANDBOX.register_download(up, dl_zip, dl_name)
                        return {
                            "target_locale": res["target_locale"],
                            "files_exported": res["files_exported"],
                            "keys_exported": res["keys_exported"],
                            "grounding_items_matched": res["grounding_items_matched"],
                            "download_token": dl.download_token,
                            "download_url": f"/api/download/{dl.download_token}",
                            "filename": dl.download_name,
                            "out_dir": dl.download_name,
                        }
                    return self._send_json(self._run_online_task(sess.user_id, up, _do_ftb_ai))
                inst = payload.get("instance", "").strip()
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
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

            return self._send_json({"error": "Unknown API endpoint"}, 404)
        except UploadError as ue:
            return self._send_json({"error": str(ue)}, status=ue.status, extra_headers=ue.headers)
        except Exception as e:
            return self._send_json({"error": str(e)}, status=500)

    def _handle_upload(self, sess: SessionRecord) -> None:
        # Per-user hourly upload rate limit (online mode)
        if is_online_mode():
            rate_key = sess.user_id if (sess.user_id and sess.user_id != "admin") else (sess.token or sess.user_id)
            ok, retry_after = UPLOAD_LIMITER.check_and_record(rate_key, get_max_scans_per_hour(), 3600.0)
            if not ok:
                self._drain_small_body()
                self.close_connection = True
                return self._send_json(
                    {"error": f"本小时上传次数已达上限（每小时最多 {get_max_scans_per_hour()} 次），请约 {retry_after} 秒后再试"},
                    status=HTTPStatus.TOO_MANY_REQUESTS,
                    extra_headers=[("Retry-After", str(retry_after))],
                )

        ctype = self.headers.get("Content-Type", "")
        boundary = _parse_boundary(ctype)
        if not boundary:
            self._drain_small_body()
            return self._send_json({"error": "Content-Type 必须为 multipart/form-data 且包含 boundary"}, status=400)

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._send_json({"error": "无效的 Content-Length"}, status=400)
        if content_length <= 0:
            return self._send_json({"error": "上传内容不能为空"}, status=400)

        max_bytes = get_max_upload_bytes()
        if content_length > max_bytes + 65_536:
            self.close_connection = True
            return self._send_json(
                {"error": f"上传文件超过大小上限 ({get_max_upload_mb():g} MB)"},
                status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )

        # Opaque user ID prefix in temp directory name (NEVER plaintext username)
        uid_tag = re.sub(r"[^A-Za-z0-9]", "", sess.user_id)[:12] or "anon"
        iso_dir = tempfile.mkdtemp(prefix=f"mcl10n-u{uid_tag}-")
        zip_path = os.path.join(iso_dir, "_upload.zip")
        extract_dir = os.path.join(iso_dir, "extracted")
        try:
            filename, size_bytes = _stream_multipart_zip(self.rfile, content_length, boundary, zip_path, max_bytes)
            safe_extract_zip(zip_path, extract_dir, get_max_unpacked_bytes(), get_max_jars_per_upload())
            try:
                os.remove(zip_path)
            except OSError:
                pass

            if is_online_mode():
                scan = self._run_online_task(sess.user_id, None, lambda: scan_target_folder(extract_dir, recursive=True))
            else:
                scan = scan_target_folder(extract_dir, recursive=True)

            entry = SANDBOX.register_upload(
                iso_dir=iso_dir,
                extract_dir=extract_dir,
                filename=filename,
                size_bytes=size_bytes,
                owner_session=sess.token,
                owner_user_id=sess.user_id,
            )
            return self._send_json({
                "upload_token": entry.upload_token,
                "filename": entry.filename,
                "size_bytes": entry.size_bytes,
                "jar_count": scan.jar_count,
                "expires_in_min": get_upload_ttl_min(),
            })
        except UploadError as ue:
            shutil.rmtree(iso_dir, ignore_errors=True)
            if ue.status in (413, 429, 504):
                self.close_connection = True
            return self._send_json({"error": str(ue)}, status=ue.status, extra_headers=ue.headers)
        except Exception as e:
            shutil.rmtree(iso_dir, ignore_errors=True)
            return self._send_json({"error": f"上传处理失败: {e}"}, status=400)


def run_server(
    host: str | None = None,
    port: int | None = None,
    *,
    open_browser: bool = True,
) -> None:
    online = is_online_mode()
    multi = is_multiuser_mode()
    bind_host = host or os.environ.get("HOST", "").strip() or ("0.0.0.0" if online else "127.0.0.1")
    if port is None:
        port_env = os.environ.get("PORT", "").strip()
        bind_port = int(port_env) if port_env else 8765
    else:
        bind_port = int(port)

    server = ThreadingHTTPServer((bind_host, bind_port), WorkbenchHandler)
    stop_event = threading.Event()
    _start_sweeper_thread(stop_event)

    mode_tag = "MULTIUSER" if multi else ("ONLINE-DEMO" if online else "LOCAL")
    auth_tag = "AUTH-MULTI" if multi else ("AUTH-ON" if get_auth_password() else "AUTH-OFF")
    url = f"http://{bind_host}:{bind_port}/"
    print(
        f"MCL10N Workbench v{__version__} [{mode_tag} / {auth_tag}] listening at {url} "
        f"(library: {resolve_default_library_dir()}, max_upload: {get_max_upload_mb():g}MB, "
        f"max_unpacked: {get_max_unpacked_mb():g}MB, max_jars: {get_max_jars_per_upload()}, "
        f"rate: {get_max_scans_per_hour()}/h, max_concurrent: {get_max_concurrent_scans()}, "
        f"timeout: {get_scan_timeout_sec():g}s, ttl: {get_upload_ttl_min():g}m)",
        flush=True,
    )
    if open_browser and not online:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        stop_event.set()
        SANDBOX.cleanup_all()
        server.server_close()
