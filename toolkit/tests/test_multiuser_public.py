"""Phase 2 Multi-User Public Edition tests: accounts (scrypt), isolation, rate/concurrency limits, Zip Bomb, timeout."""

from __future__ import annotations

import io
import json
import os
import sqlite3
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


def _build_multipart(field_name: str, filename: str, payload: bytes, boundary: str = "----MCL10NP2Boundary42") -> tuple[str, bytes]:
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: application/zip\r\n\r\n"
    ).encode("utf-8") + payload + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return f"multipart/form-data; boundary={boundary}", body


def _make_sample_modpack_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as outer:
        jar1 = io.BytesIO()
        with zipfile.ZipFile(jar1, "w") as z:
            z.writestr(
                "assets/ars_nouveau/lang/en_us.json",
                json.dumps({
                    "ars_nouveau.adopter": "Adopted by %s",
                    "ars_nouveau.add_bookmark": "Add Bookmark",
                }),
            )
        outer.writestr("mods/ars_nouveau-test.jar", jar1.getvalue())
    return buf.getvalue()


class _Client:
    def __init__(self, base_url: str, client_ip: str = "", extra_headers: dict | None = None) -> None:
        self.base_url = base_url
        self.cookie = ""
        self.client_ip = client_ip
        self.extra_headers = extra_headers or {}

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
        timeout: float = 20.0,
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
        if self.client_ip:
            # Simulate Cloudflare/Render edge writing the real client IP.
            headers["CF-Connecting-IP"] = self.client_ip
        headers.update(self.extra_headers)
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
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


ENV_KEYS = (
    "MCL10N_ONLINE",
    "MCL10N_MULTIUSER",
    "MCL10N_PASSWORD",
    "MCL10N_DB_PATH",
    "MAX_UPLOAD_MB",
    "MAX_UNPACKED_MB",
    "MAX_JARS_PER_UPLOAD",
    "MAX_SCANS_PER_HOUR",
    "MAX_CONCURRENT_SCANS",
    "SCAN_TIMEOUT_SEC",
    "UPLOAD_TTL_MIN",
    "MAX_REG_PER_IP_HOUR",
)


class TestMultiUserPublicEdition(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_env = {k: os.environ.get(k) for k in ENV_KEYS}
        self._td = tempfile.TemporaryDirectory(prefix="mcl10n-p2-test-")
        self.db_path = os.path.join(self._td.name, "users.sqlite3")
        os.environ["MCL10N_ONLINE"] = "1"
        os.environ["MCL10N_MULTIUSER"] = "1"
        os.environ["MCL10N_PASSWORD"] = "admin-master-pass"
        os.environ["MCL10N_DB_PATH"] = self.db_path
        os.environ["MAX_UPLOAD_MB"] = "64"
        os.environ["MAX_UNPACKED_MB"] = "128"
        os.environ["MAX_JARS_PER_UPLOAD"] = "500"
        os.environ["MAX_SCANS_PER_HOUR"] = "10"
        os.environ["MAX_CONCURRENT_SCANS"] = "2"
        os.environ["SCAN_TIMEOUT_SEC"] = "30"
        os.environ["UPLOAD_TTL_MIN"] = "60"
        os.environ["MAX_REG_PER_IP_HOUR"] = "5"

        web_ui.SANDBOX.cleanup_all()
        web_ui.SESSIONS.clear()
        web_ui.REGISTER_LIMITER.reset()
        web_ui.UPLOAD_LIMITER.reset()
        web_ui.CONCURRENCY.reset()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web_ui.WorkbenchHandler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        web_ui.SANDBOX.cleanup_all()
        web_ui.SESSIONS.clear()
        web_ui.REGISTER_LIMITER.reset()
        web_ui.UPLOAD_LIMITER.reset()
        web_ui.CONCURRENCY.reset()
        for k, v in self._orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._td.cleanup()

    def test_register_login_scrypt_hash_legal_notice_and_admin(self) -> None:
        c = _Client(self.base, client_ip="198.51.100.1")

        # Unauthenticated / returns 401 with register tab + legal/ephemeral disclosures
        st_root, _, raw_root = c.request("GET", "/")
        self.assertEqual(st_root, 401)
        html_text = raw_root.decode("utf-8")
        self.assertIn("loginForm", html_text)
        self.assertIn("tabRegister", html_text)
        self.assertIn("CC BY-NC-SA 4.0", html_text)
        self.assertIn("演示服务重启后账号需重建", html_text)
        self.assertIn("不公开、不训练、不转售", html_text)

        # Unauthenticated API -> 401
        st_api, _, _ = c.request("GET", "/api/registry")
        self.assertEqual(st_api, 401)

        # Validation failures
        st_short, _, _ = c.request("POST", "/api/register", json_body={"username": "alice", "password": "123"})
        self.assertEqual(st_short, 400)
        st_res, _, _ = c.request("POST", "/api/register", json_body={"username": "admin", "password": "password123"})
        self.assertEqual(st_res, 400)

        # Register alice
        st_reg, hdrs, raw_reg = c.request("POST", "/api/register", json_body={"username": "alice_01", "password": "StrongPassword!99"})
        self.assertEqual(st_reg, 201, raw_reg.decode("utf-8", errors="replace"))
        self.assertIn("HttpOnly", hdrs.get("Set-Cookie", ""))
        self.assertIn("SameSite=Lax", hdrs.get("Set-Cookie", ""))
        self.assertEqual(json.loads(raw_reg)["username"], "alice_01")

        # Verify SQLite stores salted scrypt hash (NOT plaintext) and NO email/phone columns
        conn = sqlite3.connect(self.db_path)
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
            self.assertNotIn("email", cols)
            self.assertNotIn("phone", cols)
            row = conn.execute("SELECT user_id, username, password_hash FROM users WHERE username = ?", ("alice_01",)).fetchone()
            self.assertIsNotNone(row)
            self.assertTrue(row[2].startswith("scrypt$16384$8$1$"))
            self.assertNotIn("StrongPassword!99", row[2])
        finally:
            conn.close()

        # Duplicate username rejected
        c_dup = _Client(self.base, client_ip="198.51.100.2")
        st_dup, _, _ = c_dup.request("POST", "/api/register", json_body={"username": "ALICE_01", "password": "AnotherPassword1!"})
        self.assertEqual(st_dup, 400)

        # Authenticated /api/config shows username and limits
        st_cfg, _, raw_cfg = c.request("GET", "/api/config")
        self.assertEqual(st_cfg, 200)
        cfg = json.loads(raw_cfg)
        self.assertTrue(cfg["multiuser_mode"])
        self.assertEqual(cfg["username"], "alice_01")
        self.assertEqual(cfg["max_jars_per_upload"], 500)

        # Logout revokes session
        st_lo, _, _ = c.request("POST", "/api/logout", json_body={})
        self.assertEqual(st_lo, 200)
        st_after, _, _ = c.request("GET", "/api/config")
        self.assertEqual(st_after, 401)

        # Login wrong password -> 401; correct -> 200
        st_bad, _, _ = c.request("POST", "/api/login", json_body={"username": "alice_01", "password": "WrongPassword"})
        self.assertEqual(st_bad, 401)
        st_ok, _, _ = c.request("POST", "/api/login", json_body={"username": "alice_01", "password": "StrongPassword!99"})
        self.assertEqual(st_ok, 200)

        # Admin login via MCL10N_PASSWORD works with username="admin"
        c_adm = _Client(self.base, client_ip="198.51.100.3")
        st_adm_bad, _, _ = c_adm.request("POST", "/api/login", json_body={"username": "admin", "password": "wrong"})
        self.assertEqual(st_adm_bad, 401)
        st_adm_ok, _, raw_adm = c_adm.request("POST", "/api/login", json_body={"username": "admin", "password": "admin-master-pass"})
        self.assertEqual(st_adm_ok, 200)
        self.assertEqual(json.loads(raw_adm)["role"], "admin")

    def test_cross_user_isolation_and_opaque_temp_dir(self) -> None:
        ca = _Client(self.base, client_ip="198.51.100.10")
        cb = _Client(self.base, client_ip="198.51.100.11")
        self.assertEqual(ca.request("POST", "/api/register", json_body={"username": "alice_secret_name", "password": "PasswordA123!"})[0], 201)
        self.assertEqual(cb.request("POST", "/api/register", json_body={"username": "bob_attacker", "password": "PasswordB123!"})[0], 201)

        # User A uploads modpack
        ctype, body = _build_multipart("file", "alice-pack.zip", _make_sample_modpack_zip())
        st_up, _, raw_up = ca.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st_up, 200, raw_up.decode("utf-8", errors="replace"))
        utok = json.loads(raw_up)["upload_token"]

        # Verify temp dir uses opaque user_id and NEVER plaintext username
        sess_a = web_ui.SESSIONS.verify(ca.cookie.split("=", 1)[1])
        entry_a = web_ui.SANDBOX.get_upload(utok, owner_user_id=sess_a.user_id)
        self.assertIsNotNone(entry_a)
        iso_base = os.path.basename(entry_a.iso_dir)
        self.assertTrue(iso_base.startswith("mcl10n-u"))
        self.assertNotIn("alice_secret_name", entry_a.iso_dir)

        # User B attempting to scan, package, or load editor with A's token -> 403
        self.assertEqual(cb.request("POST", "/api/strict-scan", json_body={"upload_token": utok, "mode": "all_verified"})[0], 403)
        self.assertEqual(cb.request("POST", "/api/strict-package", json_body={"upload_token": utok, "mode": "all_verified"})[0], 403)
        self.assertEqual(cb.request("POST", "/api/editor/load", json_body={"namespace": "ars_nouveau", "upload_token": utok})[0], 403)

        # User A packages and gets download_url
        st_pk, _, raw_pk = ca.request("POST", "/api/strict-package", json_body={"upload_token": utok, "mode": "all_verified"})
        self.assertEqual(st_pk, 200)
        dl_url = json.loads(raw_pk)["download_url"]

        # User B trying to steal A's download -> 403, and A's file remains intact!
        self.assertEqual(cb.request("GET", dl_url)[0], 403)
        self.assertTrue(os.path.isdir(entry_a.iso_dir))

        # User A downloads successfully -> 200 + immediate cleanup
        st_dl, _, zbytes = ca.request("GET", dl_url)
        self.assertEqual(st_dl, 200)
        with zipfile.ZipFile(io.BytesIO(zbytes), "r") as zf:
            self.assertIn("assets/ars_nouveau/lang/zh_cn.json", zf.namelist())
        for _ in range(30):
            if not os.path.exists(entry_a.iso_dir):
                break
            time.sleep(0.05)
        self.assertFalse(os.path.exists(entry_a.iso_dir))

    def test_rate_limits_registration_and_uploads(self) -> None:
        # 5 registrations per IP/hour -> 6th returns 429
        for i in range(5):
            c = _Client(self.base, client_ip="203.0.113.55")
            st, _, _ = c.request("POST", "/api/register", json_body={"username": f"ipuser_{i}", "password": "Password123!"})
            self.assertEqual(st, 201)
        c6 = _Client(self.base, client_ip="203.0.113.55")
        st6, hdrs6, _ = c6.request("POST", "/api/register", json_body={"username": "ipuser_6", "password": "Password123!"})
        self.assertEqual(st6, 429)
        self.assertIn("Retry-After", hdrs6)

        # Forged X-Forwarded-For must not reset the bucket: Render appends
        # to the client-supplied value, so it is never trusted.
        for forged in ("198.51.100.200", "198.51.100.201", "203.0.113.1, 198.51.100.202"):
            c_forged = _Client(
                self.base,
                client_ip="203.0.113.55",
                extra_headers={"X-Forwarded-For": forged},
            )
            st_f, _, _ = c_forged.request(
                "POST", "/api/register",
                json_body={"username": "ipuser_forged", "password": "Password123!"},
            )
            self.assertEqual(st_f, 429)

        # Different IP still allowed
        c_other = _Client(self.base, client_ip="203.0.113.99")
        st_o, _, _ = c_other.request("POST", "/api/register", json_body={"username": "other_ip_u", "password": "Password123!"})
        self.assertEqual(st_o, 201)

        # Per-user upload rate limit (MAX_SCANS_PER_HOUR=2)
        os.environ["MAX_SCANS_PER_HOUR"] = "2"
        ctype, body = _build_multipart("file", "small.zip", _make_sample_modpack_zip())
        self.assertEqual(c_other.request("POST", "/api/upload", raw_body=body, content_type=ctype)[0], 200)
        self.assertEqual(c_other.request("POST", "/api/upload", raw_body=body, content_type=ctype)[0], 200)
        st_over, hdrs_over, _ = c_other.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st_over, 429)
        self.assertIn("Retry-After", hdrs_over)

    def test_concurrency_limits_per_user_and_global(self) -> None:
        os.environ["MAX_CONCURRENT_SCANS"] = "2"
        clients = []
        tokens = []
        ctype, body = _build_multipart("file", "c.zip", _make_sample_modpack_zip())
        for i in range(3):
            c = _Client(self.base, client_ip=f"198.51.100.{20 + i}")
            self.assertEqual(c.request("POST", "/api/register", json_body={"username": f"conc_u{i}", "password": "Password123!"})[0], 201)
            st, _, raw = c.request("POST", "/api/upload", raw_body=body, content_type=ctype)
            self.assertEqual(st, 200)
            clients.append(c)
            tokens.append(json.loads(raw)["upload_token"])

        orig_scan = web_ui.scan_target_folder
        entered_lock = threading.Lock()
        entered_count = 0
        two_entered = threading.Event()
        one_entered = threading.Event()
        release_evt = threading.Event()

        def slow_scan(*args, **kwargs):
            nonlocal entered_count
            with entered_lock:
                entered_count += 1
                if entered_count >= 1:
                    one_entered.set()
                if entered_count >= 2:
                    two_entered.set()
            release_evt.wait(timeout=5.0)
            return orig_scan(*args, **kwargs)

        web_ui.scan_target_folder = slow_scan
        try:
            res_box: dict[int, int] = {}

            def _run(idx: int) -> None:
                st, _, _ = clients[idx].request("POST", "/api/strict-scan", json_body={"upload_token": tokens[idx], "mode": "all_verified"})
                res_box[idx] = st

            t0 = threading.Thread(target=_run, args=(0,))
            t0.start()
            self.assertTrue(one_entered.wait(timeout=3.0))

            # Same user (U0) launching a 2nd concurrent scan -> 429
            st_same, _, _ = clients[0].request("POST", "/api/strict-scan", json_body={"upload_token": tokens[0], "mode": "all_verified"})
            self.assertEqual(st_same, 429)

            # User 1 fills the 2nd global slot
            t1 = threading.Thread(target=_run, args=(1,))
            t1.start()
            self.assertTrue(two_entered.wait(timeout=3.0))

            # User 2 exceeds global max 2 -> 429
            st_glob, _, _ = clients[2].request("POST", "/api/strict-scan", json_body={"upload_token": tokens[2], "mode": "all_verified"})
            self.assertEqual(st_glob, 429)

            release_evt.set()
            t0.join(timeout=5.0)
            t1.join(timeout=5.0)
            self.assertEqual(res_box[0], 200)
            self.assertEqual(res_box[1], 200)
        finally:
            release_evt.set()
            web_ui.scan_target_folder = orig_scan

        # After slots released, User 2 succeeds
        st_u2, _, _ = clients[2].request("POST", "/api/strict-scan", json_body={"upload_token": tokens[2], "mode": "all_verified"})
        self.assertEqual(st_u2, 200)

    def test_scan_timeout_504_and_cleanup(self) -> None:
        c = _Client(self.base, client_ip="198.51.100.40")
        self.assertEqual(c.request("POST", "/api/register", json_body={"username": "timeout_u", "password": "Password123!"})[0], 201)
        ctype, body = _build_multipart("file", "t.zip", _make_sample_modpack_zip())
        st_up, _, raw_up = c.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st_up, 200)
        utok = json.loads(raw_up)["upload_token"]
        sess = web_ui.SESSIONS.verify(c.cookie.split("=", 1)[1])
        iso_dir = web_ui.SANDBOX.get_upload(utok, owner_user_id=sess.user_id).iso_dir

        os.environ["SCAN_TIMEOUT_SEC"] = "0.25"
        orig_scan = web_ui.scan_target_folder
        stop_sleep = threading.Event()

        def hanging_scan(*args, **kwargs):
            stop_sleep.wait(timeout=1.5)
            return orig_scan(*args, **kwargs)

        web_ui.scan_target_folder = hanging_scan
        try:
            st_to, _, raw_to = c.request("POST", "/api/strict-scan", json_body={"upload_token": utok, "mode": "all_verified"})
            self.assertEqual(st_to, 504, raw_to.decode("utf-8", errors="replace"))
        finally:
            stop_sleep.set()
            web_ui.scan_target_folder = orig_scan

        # Isolated dir must be cleaned up on timeout
        for _ in range(30):
            if not os.path.exists(iso_dir):
                break
            time.sleep(0.05)
        self.assertFalse(os.path.exists(iso_dir))

    def test_zip_bomb_unpacked_cap_jar_cap_and_zip_slip(self) -> None:
        c = _Client(self.base, client_ip="198.51.100.50")
        self.assertEqual(c.request("POST", "/api/register", json_body={"username": "sec_tester", "password": "Password123!"})[0], 201)

        # 1. Zip Bomb (15 MB zeros compressed with DEFLATE -> ~15 KB, ratio ~1000:1)
        bomb_buf = io.BytesIO()
        with zipfile.ZipFile(bomb_buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.writestr("mods/bomb.bin", b"\x00" * (15 * 1024 * 1024))
        ctype, body = _build_multipart("file", "bomb.zip", bomb_buf.getvalue())
        st_b, _, raw_b = c.request("POST", "/api/upload", raw_body=body, content_type=ctype)
        self.assertEqual(st_b, 413, raw_b.decode("utf-8", errors="replace"))
        self.assertIn("Zip Bomb", raw_b.decode("utf-8", errors="replace"))

        # 2. MAX_UNPACKED_MB exceeded by incompressible random bytes (ratio ~1:1)
        os.environ["MAX_UNPACKED_MB"] = "0.2"  # ~200 KB
        big_buf = io.BytesIO()
        with zipfile.ZipFile(big_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mods/random.bin", os.urandom(350 * 1024))
        ctype2, body2 = _build_multipart("file", "unpacked_over.zip", big_buf.getvalue())
        st_u, _, _ = c.request("POST", "/api/upload", raw_body=body2, content_type=ctype2)
        self.assertEqual(st_u, 413)
        os.environ["MAX_UNPACKED_MB"] = "128"

        # 3. MAX_JARS_PER_UPLOAD exceeded
        os.environ["MAX_JARS_PER_UPLOAD"] = "5"
        jars_buf = io.BytesIO()
        with zipfile.ZipFile(jars_buf, "w") as zf:
            for i in range(6):
                zf.writestr(f"mods/mod_{i}.jar", b"PK\x05\x06" + b"\x00" * 18)
        ctype3, body3 = _build_multipart("file", "too_many_jars.zip", jars_buf.getvalue())
        st_j, _, raw_j = c.request("POST", "/api/upload", raw_body=body3, content_type=ctype3)
        self.assertEqual(st_j, 400, raw_j.decode("utf-8", errors="replace"))

        # 4. Zip Slip rejected
        slip_buf = io.BytesIO()
        with zipfile.ZipFile(slip_buf, "w") as zf:
            zf.writestr("../escape.txt", "evil")
        ctype4, body4 = _build_multipart("file", "slip.zip", slip_buf.getvalue())
        self.assertEqual(c.request("POST", "/api/upload", raw_body=body4, content_type=ctype4)[0], 400)

        # 5. Path injection still blocked in multiuser mode
        self.assertEqual(c.request("POST", "/api/strict-scan", json_body={"instance": "/etc"})[0], 400)
        self.assertEqual(c.request("POST", "/api/patch/import", json_body={"patch_zip": "/etc/passwd"})[0], 403)

    def test_phase1_single_password_compatibility(self) -> None:
        os.environ["MCL10N_MULTIUSER"] = "0"
        os.environ["MCL10N_PASSWORD"] = "p1-only-secret"
        c = _Client(self.base)

        # Register is forbidden in Phase 1 mode
        self.assertEqual(c.request("POST", "/api/register", json_body={"username": "nope", "password": "Password123!"})[0], 403)
        # Single-password login still works
        self.assertEqual(c.request("POST", "/api/login", json_body={"password": "p1-only-secret"})[0], 200)
        st, _, raw = c.request("GET", "/api/config")
        self.assertEqual(st, 200)
        cfg = json.loads(raw)
        self.assertTrue(cfg["online_mode"])
        self.assertFalse(cfg["multiuser_mode"])


if __name__ == "__main__":
    unittest.main()
