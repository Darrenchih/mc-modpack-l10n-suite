"""Integration & security tests for Phase 1 Private Online Demo mode and Local Mode regression."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from mcl10n import web_ui


def _build_multipart(field_name: str, filename: str, payload: bytes, boundary: str = "----MCL10NTestBoundary9876") -> tuple[str, bytes]:
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: application/zip\r\n\r\n"
    ).encode("utf-8") + payload + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return f"multipart/form-data; boundary={boundary}", body


def _make_sample_modpack_zip() -> bytes:
    """Create a small in-memory modpack zip containing 3 mock .jar mods (2 verified in library + 1 unlisted)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as outer:
        jar1 = io.BytesIO()
        with zipfile.ZipFile(jar1, "w") as z:
            z.writestr(
                "assets/accessories/lang/en_us.json",
                json.dumps({
                    "accessories.advanced_options.toggle.disabled.tooltip": "Show extra options",
                    "accessories.advanced_options.toggle.enabled.tooltip": "Hide extra options",
                }),
            )
        outer.writestr("mods/accessories-test.jar", jar1.getvalue())

        jar2 = io.BytesIO()
        with zipfile.ZipFile(jar2, "w") as z:
            z.writestr(
                "assets/ars_nouveau/lang/en_us.json",
                json.dumps({
                    "ars_nouveau.adopter": "Adopted by %s",
                    "ars_nouveau.add_bookmark": "Add Bookmark",
                }),
            )
        outer.writestr("mods/ars_nouveau-test.jar", jar2.getvalue())

        jar3 = io.BytesIO()
        with zipfile.ZipFile(jar3, "w") as z:
            z.writestr("assets/unlisted_demo_mod/lang/en_us.json", json.dumps({"item.unlisted_demo_mod.orb": "Demo Orb"}))
        outer.writestr("mods/unlisted_demo_mod.jar", jar3.getvalue())
    return buf.getvalue()


class _HTTPClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.cookie = ""

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
    ) -> tuple[int, dict, bytes]:
        headers: dict[str, str] = {}
        data: bytes | None = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif raw_body is not None:
            data = raw_body
            if content_type:
                headers["Content-Type"] = content_type
        if self.cookie:
            headers["Cookie"] = self.cookie
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                sc = resp.headers.get("Set-Cookie", "")
                if sc:
                    self.cookie = sc.split(";", 1)[0]
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            hdrs = dict(e.headers.items())
            code = e.code
            e.close()
            return code, hdrs, body


class TestOnlineDemoAndSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_env = {
            k: os.environ.get(k)
            for k in ("MCL10N_PASSWORD", "MCL10N_ONLINE", "MAX_UPLOAD_MB", "UPLOAD_TTL_MIN", "LIBRARY_DIR")
        }
        web_ui.SANDBOX.cleanup_all()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web_ui.WorkbenchHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        web_ui.SANDBOX.cleanup_all()
        for k, v in self._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _enable_online(self, password: str = "test123", max_mb: str = "512", ttl_min: str = "60") -> None:
        os.environ["MCL10N_ONLINE"] = "1"
        os.environ["MCL10N_PASSWORD"] = password
        os.environ["MAX_UPLOAD_MB"] = max_mb
        os.environ["UPLOAD_TTL_MIN"] = ttl_min

    def test_health_no_auth_and_strict_401_guard(self) -> None:
        self._enable_online("secret-demo-pw")
        c = _HTTPClient(self.base)

        # /health must always return 200 {"status": "ok"} without auth
        st, _, raw = c.request("GET", "/health")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw), {"status": "ok"})

        # Unauthenticated / and /api/* must return 401
        st_root, _, raw_root = c.request("GET", "/")
        self.assertEqual(st_root, 401)
        self.assertIn(b"loginForm", raw_root)
        self.assertNotIn(b"cat-shell", raw_root)

        for method, path, body in [
            ("GET", "/api/registry", None),
            ("GET", "/api/config", None),
            ("POST", "/api/strict-scan", {"upload_token": "x"}),
            ("POST", "/api/upload", None),
        ]:
            st_api, _, _ = c.request(method, path, json_body=body)
            self.assertEqual(st_api, 401, f"Expected 401 for {method} {path}")

        # Wrong password -> 401
        st_bad, _, _ = c.request("POST", "/api/login", json_body={"password": "wrong"})
        self.assertEqual(st_bad, 401)

        # Correct password -> 200 + HttpOnly; SameSite=Lax cookie
        st_ok, hdrs, _ = c.request("POST", "/api/login", json_body={"password": "secret-demo-pw"})
        self.assertEqual(st_ok, 200)
        set_cookie = hdrs.get("Set-Cookie", "")
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Lax", set_cookie)

        # Now / and /api/config succeed
        st_home, _, raw_home = c.request("GET", "/")
        self.assertEqual(st_home, 200)
        self.assertIn(b"MCL10N", raw_home)

        st_cfg, _, raw_cfg = c.request("GET", "/api/config")
        self.assertEqual(st_cfg, 200)
        cfg = json.loads(raw_cfg)
        self.assertTrue(cfg["online_mode"])
        self.assertTrue(cfg["auth_enabled"])

    def test_online_upload_scan_package_download_and_cleanup(self) -> None:
        self._enable_online("test123")
        c = _HTTPClient(self.base)
        st, _, _ = c.request("POST", "/api/login", json_body={"password": "test123"})
        self.assertEqual(st, 200)

        # Upload sample modpack zip
        ctype, body = _build_multipart("file", "demo-pack.zip", _make_sample_modpack_zip())
        st_up, _, raw_up = c.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st_up, 200, raw_up.decode("utf-8", errors="replace"))
        up = json.loads(raw_up)
        self.assertEqual(up["jar_count"], 3)
        utok = up["upload_token"]

        entry = web_ui.SANDBOX.get_upload(utok, owner_session=c.cookie.split("=", 1)[1])
        self.assertIsNotNone(entry)
        iso_dir = entry.iso_dir
        self.assertTrue(os.path.isdir(iso_dir))

        # Scan uploaded modpack
        st_sc, _, raw_sc = c.request(
            "POST",
            "/api/strict-scan",
            json_body={"upload_token": utok, "mode": "all_verified", "target_locale": "zh_cn"},
        )
        self.assertEqual(st_sc, 200, raw_sc.decode("utf-8", errors="replace"))
        sc = json.loads(raw_sc)
        self.assertGreaterEqual(sc["supported_mods_count"], 2)
        self.assertGreater(sc["total_applied_keys"], 0)

        # Package verified zip
        st_pk, _, raw_pk = c.request(
            "POST",
            "/api/strict-package",
            json_body={"upload_token": utok, "mode": "all_verified", "target_locale": "zh_cn"},
        )
        self.assertEqual(st_pk, 200, raw_pk.decode("utf-8", errors="replace"))
        pk = json.loads(raw_pk)
        self.assertGreaterEqual(pk["namespaces"], 2)
        self.assertTrue(pk["download_url"].startswith("/api/download/"))

        # Download generated zip and verify contents
        st_dl, hdrs_dl, zip_bytes = c.request("GET", pk["download_url"])
        self.assertEqual(st_dl, 200)
        self.assertIn("application/zip", hdrs_dl.get("Content-Type", ""))
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("pack.mcmeta", names)
            self.assertIn("assets/ars_nouveau/lang/zh_cn.json", names)
            ars_zh = json.loads(zf.read("assets/ars_nouveau/lang/zh_cn.json").decode("utf-8"))
            self.assertIn("ars_nouveau.adopter", ars_zh)

        # Isolated directory must be deleted immediately after download completes
        for _ in range(30):
            if not os.path.exists(iso_dir):
                break
            time.sleep(0.05)
        self.assertFalse(os.path.exists(iso_dir))
        st_dl2, _, _ = c.request("GET", pk["download_url"])
        self.assertEqual(st_dl2, 404)

    def test_online_path_blocking_and_disabled_endpoints(self) -> None:
        self._enable_online("test123")
        c = _HTTPClient(self.base)
        c.request("POST", "/api/login", json_body={"password": "test123"})

        # Arbitrary server paths must be rejected (400) without reading/returning files
        for path, payload in [
            ("/api/strict-scan", {"instance": "/etc"}),
            ("/api/strict-scan", {"instance": "../../"}),
            ("/api/strict-package", {"instance": "/etc/passwd"}),
            ("/api/editor/load", {"namespace": "ars_nouveau", "source_folder": "/etc"}),
            ("/api/qa-lint", {"instance": "/etc"}),
            ("/api/ftb-scan", {"instance": "/etc"}),
        ]:
            st, _, raw = c.request("POST", path, json_body=payload)
            self.assertEqual(st, 400, f"Expected 400 for {path} {payload}, got {st}: {raw!r}")
            self.assertNotIn(b"root:x:0:0", raw)

        # Disabled endpoints must return 403
        for path, payload in [
            ("/api/patch/import", {"patch_zip": "/etc/passwd"}),
            ("/api/use-library", {"library_dir": "/tmp"}),
            ("/api/pick-folder", {}),
            ("/api/pick-file", {}),
            ("/api/editor/save", {"namespace": "ars_nouveau", "updates": {"a": "b"}}),
            ("/api/editor/batch-replace", {"namespace": "ars_nouveau", "find_text": "a", "replace_text": "b", "preview_only": False}),
            ("/api/refresh-library", {}),
            ("/api/ingest-curated", {"from_dir": "/tmp"}),
            ("/api/upgrade-cfpa", {}),
            ("/api/patch/feed-install", {"entry": {}}),
            ("/api/glossary/sync", {"source": "http://169.254.169.254/latest/meta-data"}),
            ("/api/strict-package", {"upload_token": "any", "install": True}),
            ("/api/launchers/one-click", {"instance": "/tmp"}),
        ]:
            st, _, raw = c.request("POST", path, json_body=payload)
            self.assertEqual(st, 403, f"Expected 403 for {path}, got {st}: {raw!r}")
            self.assertNotIn(b"root:x:0:0", raw)

        # GET /api/launchers/detect blocked (403) while /api/launchers/guides stays read-only (200)
        self.assertEqual(c.request("GET", "/api/launchers/detect")[0], 403)
        st_g, _, raw_g = c.request("GET", "/api/launchers/guides")
        self.assertEqual(st_g, 200)
        self.assertGreaterEqual(len(json.loads(raw_g).get("guides", [])), 10)

        # Read-only endpoints remain available
        st_ed, _, raw_ed = c.request("POST", "/api/editor/load", json_body={"namespace": "ars_nouveau", "limit": 5})
        self.assertEqual(st_ed, 200)
        self.assertGreater(len(json.loads(raw_ed)["rows"]), 0)

    def test_malicious_uploads_zip_slip_symlink_nonzip_oversize_and_ttl_sweep(self) -> None:
        self._enable_online("test123", max_mb="1")
        c = _HTTPClient(self.base)
        c.request("POST", "/api/login", json_body={"password": "test123"})

        # 1. Zip Slip (../evil.txt) must be rejected and NOT written anywhere
        slip_buf = io.BytesIO()
        with zipfile.ZipFile(slip_buf, "w") as z:
            z.writestr("../evil.txt", "pwned")
        ctype, body = _build_multipart("file", "evil.zip", slip_buf.getvalue())
        st, _, raw = c.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st, 400, raw.decode("utf-8", errors="replace"))
        self.assertFalse(os.path.exists(os.path.join(tempfile.gettempdir(), "evil.txt")))

        # 2. Symlink entry inside zip must be rejected
        sym_buf = io.BytesIO()
        with zipfile.ZipFile(sym_buf, "w") as z:
            zi = zipfile.ZipInfo("mods/link.jar")
            zi.create_system = 3
            zi.external_attr = (0o120777 << 16)
            z.writestr(zi, "/etc/passwd")
        ctype2, body2 = _build_multipart("file", "sym.zip", sym_buf.getvalue())
        st2, _, _ = c.request("POST", "/api/upload", raw_body=body2, content_type=ctype2)
        self.assertEqual(st2, 400)

        # 3. Non-.zip file must return 400
        ctype3, body3 = _build_multipart("file", "notes.txt", b"hello world")
        st3, _, _ = c.request("POST", "/api/upload", raw_body=body3, content_type=ctype3)
        self.assertEqual(st3, 400)

        # 4. Oversized upload (> MAX_UPLOAD_MB) must return 413
        os.environ["MAX_UPLOAD_MB"] = "0.01"  # ~10 KB
        big_payload = b"A" * 120_000
        ctype4, body4 = _build_multipart("file", "too_big.zip", big_payload)
        st4, _, _ = c.request("POST", "/api/upload", raw_body=body4, content_type=ctype4)
        self.assertEqual(st4, 413)

        # 5. TTL sweeper removes expired upload directories cleanly
        os.environ["MAX_UPLOAD_MB"] = "10"
        ctype5, body5 = _build_multipart("file", "ttl-test.zip", _make_sample_modpack_zip())
        st5, _, raw5 = c.request("POST", "/api/upload", raw_body=body5, content_type=ctype5)
        self.assertEqual(st5, 200)
        utok = json.loads(raw5)["upload_token"]
        entry = web_ui.SANDBOX.get_upload(utok, owner_session=c.cookie.split("=", 1)[1])
        iso_dir = entry.iso_dir
        self.assertTrue(os.path.isdir(iso_dir))
        cleaned = web_ui.SANDBOX.sweep_expired(now=time.time() + 7200)
        self.assertGreaterEqual(cleaned, 1)
        self.assertFalse(os.path.exists(iso_dir))

    def test_local_mode_regression_no_password(self) -> None:
        os.environ.pop("MCL10N_PASSWORD", None)
        os.environ.pop("MCL10N_ONLINE", None)
        c = _HTTPClient(self.base)

        st_root, _, raw_root = c.request("GET", "/")
        self.assertEqual(st_root, 200)
        self.assertIn(b"MCL10N", raw_root)

        st_cfg, _, raw_cfg = c.request("GET", "/api/config")
        self.assertEqual(st_cfg, 200)
        self.assertFalse(json.loads(raw_cfg)["online_mode"])

        with tempfile.TemporaryDirectory() as td:
            mods = os.path.join(td, "mods")
            os.makedirs(mods)
            with zipfile.ZipFile(os.path.join(mods, "ars_nouveau.jar"), "w") as z:
                z.writestr("assets/ars_nouveau/lang/en_us.json", json.dumps({"ars_nouveau.adopter": "Adopted by %s"}))
            st_sc, _, raw_sc = c.request("POST", "/api/strict-scan", json_body={"instance": td, "mode": "all_verified"})
            self.assertEqual(st_sc, 200)
            self.assertEqual(json.loads(raw_sc)["supported_mods_count"], 1)

            st_pk, _, raw_pk = c.request("POST", "/api/strict-package", json_body={"instance": td, "mode": "all_verified", "output_in_target": True})
            self.assertEqual(st_pk, 200)
            out_zip = json.loads(raw_pk)["output_zip"]
            self.assertTrue(os.path.isfile(out_zip))


if __name__ == "__main__":
    unittest.main()
