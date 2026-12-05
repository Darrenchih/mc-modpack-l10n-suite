"""Zero-dependency local Web Workbench v3.5.0 — Engineered Desktop-Grade UI + Bilingual zh_cn / zh_tw."""

from __future__ import annotations

import json
import os
import sys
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
            raw = _load_workbench_html()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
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

            if parsed.path == "/api/pick-file":
                chosen = _open_native_file_dialog(payload.get("title", "选择补丁文件"))
                return self._send_json({"path": chosen})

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
                inst = (payload.get("instance") or "").strip()
                mode = payload.get("mode", "all_verified")
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=True)
                reg = VerifiedModRegistry()
                return self._send_json(run_modpack_qa_lint(scan, reg, mode=mode, target_locale=loc))

            if parsed.path == "/api/extras-scan":
                inst = (payload.get("instance") or "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                res = scan_modpack_extras(inst, target_locale=loc)
                # Keep JSON lightweight for web UI
                res["kubejs_lang"].pop("missing_by_ns", None)
                res["kubejs_scripts"].pop("by_file", None)
                res["fancymenu"].pop("missing_by_file", None)
                return self._send_json(res)

            if parsed.path == "/api/extras-export-ai":
                inst = (payload.get("instance") or "").strip()
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                reg = VerifiedModRegistry()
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
                inst = payload.get("instance", "").strip()
                mode = payload.get("mode", "tier1_only")
                recursive = bool(payload.get("recursive", True))
                loc = normalize_locale(payload.get("target_locale", "zh_cn"))
                if not os.path.isdir(inst):
                    return self._send_json({"error": f"目录不存在: {inst}"}, 400)
                scan = scan_target_folder(inst, recursive=recursive)
                reg = VerifiedModRegistry()
                tmpl_match = bool(payload.get("template_match", False))
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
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
                tmpl_match = bool(payload.get("template_match", False))
                res = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=tmpl_match)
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
    print(f"MCL10N Workbench v{__version__} listening at {url} (library: {resolve_default_library_dir()})")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
