"""HTTP listeners for the patch list, UniSDK, FilePicker, and HTTPS.

Routes and response bodies match the handlers that used to live in ros_server.py.
ros_server is imported from request methods and server starters, not at import time.
"""
import json
import os
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from core.paths import PORTRAITS_DIR, REAL_DIR, SERVER_ROOT

# portraits/ and real/ sit beside ros_server.py, not beside this module.
_GATEWAY_DIR = os.fspath(SERVER_ROOT)


def _gateway():
    """Lobby runtime that owns account helpers and listen settings."""
    import sys

    for name in ("lobby.runtime", "network.udp.gateway", "ros_server"):
        mod = sys.modules.get(name)
        if mod is not None and hasattr(mod, "HOST_IP"):
            return mod
    import lobby.runtime as runtime

    return runtime


# Hosts still alive at NetEase: requests are passed through to the real server (resolved via 8.8.8.8).
PASSTHROUGH_HOSTS = {
    "whoami.nie.easebar.com", "who.nie.easebar.com",
}
_real_ip_cache = {}

# The host-patched APK (decompile/tools/patch_hosts.py, hosts_map.example.json) swaps the TLD
# of NetEase hosts with a same-length one. Map them back for forging rules and passthrough.
_TLD_SWAP = (("easebar.lan", "easebar.com"), ("netease.lan", "netease.com"),
             ("rulesofsurvivalgame.lan", "rulesofsurvivalgame.com"))


def _store_product_list():
    """Billing catalog for query_product. Prices come from the same pay table as Top-up grants."""
    from modules.payments.payment_repository import sdk_products

    return sdk_products()


def _query_product_payload():
    products = _store_product_list()
    return {
        "code": 200,
        "res_code": 200,
        "status": 0,
        "msg": "ok",
        "product_list": products,
        "products": products,
    }


def _send_json(handler, payload):
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def canonical_host(host):
    host = (host or "").split(":")[0].lower()
    # public build (vokdev.com): "<label>e.vokdev.com" = "<label>.easebar.com", "<label>n.vokdev.com" = "<label>.netease.com"
    if host.endswith(".vokdev.com"):
        lab = host[: -len(".vokdev.com")]
        if lab == "wwwrulesofsurviv":
            return "www.rulesofsurvivalgame.com"
        if len(lab) > 1 and lab[-1] == "e" and "." in host[:-1]:
            return lab[:-1] + ".easebar.com"
        if len(lab) > 1 and lab[-1] == "n":
            return lab[:-1] + ".netease.com"
        return host
    for patched, real in _TLD_SWAP:
        if host.endswith(patched):
            return host[: -len(patched)] + real
    return host


def resolve_real(host):
    """Resolve host via public DNS (our own DNS server would answer with the PC IP)."""
    if host in _real_ip_cache:
        return _real_ip_cache[host]
    import socket as s, struct, random
    q = struct.pack(">HHHHHH", random.randint(0, 65535), 0x0100, 1, 0, 0, 0)
    q += b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\x00" + struct.pack(">HH", 1, 1)
    sock = s.socket(s.AF_INET, s.SOCK_DGRAM); sock.settimeout(3)
    sock.sendto(q, ("8.8.8.8", 53)); resp = sock.recv(4096); sock.close()
    # take the last A record in the answer section
    ip = None
    i = len(resp) - 1
    for off in range(12, len(resp) - 10):
        if resp[off:off + 4] == b"\x00\x01\x00\x01" and resp[off + 8:off + 10] == b"\x00\x04":
            ip = ".".join(str(b) for b in resp[off + 10:off + 14])
    _real_ip_cache[host] = ip
    return ip


def passthrough(handler, body=None):
    import http.client, socket as s
    host = canonical_host(handler.headers.get("Host"))
    ip = resolve_real(host)
    https = isinstance(handler.connection, ssl.SSLSocket)
    if https:
        conn = http.client.HTTPSConnection(host, 443, timeout=15, context=ssl._create_unverified_context())
        raw = s.create_connection((ip, 443), timeout=15)
        conn.sock = conn._context.wrap_socket(raw, server_hostname=host)
    else:
        conn = http.client.HTTPConnection(ip, 80, timeout=15)
    headers = {k: v for k, v in handler.headers.items() if k.lower() not in ("connection", "accept-encoding", "host")}
    headers["Host"] = host
    conn.request(handler.command, handler.path, body=body, headers=headers)
    r = conn.getresponse()
    data = r.read()
    print(f"  -> PASSTHROUGH {host} ({ip}) {r.status} {data[:300]!r}")
    handler.send_response(r.status)
    for k, v in r.getheaders():
        if k.lower() not in ("transfer-encoding", "connection", "content-length"):
            handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


class RoSHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Clean console logging of every incoming request from the game
        print(f"[HTTP {self.command}] Host: {self.headers.get('Host')} | Path: {self.path}")

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _reply_json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        # Headers and body in one write: the game's asyncore client reads them in one go.
        self._headers_buffer.append(b"\r\n")
        self.wfile.write(b"".join(self._headers_buffer) + body)
        self._headers_buffer = []

    def _avatar_upload(self, body=b""):
        """21.03 avatar upload (LOBBY_FINDINGS 2026-11-19). FilePicker POST .../file/new/ (any image in a
        multipart or raw body) is saved as portraits/<id>.png|.jpg and answered {"url": ".../file/<id>"};
        TanTanService/setPortrait|delPortrait answer {"Ret": 0, "Data": {"PORTRAIT": id}}. The client then
        sends Athlete.setPortrait(id), which stores it (set_account_portrait). True when handled."""
        import re as _re, urllib.parse as _up
        gw = _gateway()
        profile_screens = gw.profile_screens
        athlete_requests = gw.athlete_requests
        account_link = gw.account_link
        get_meet = gw.get_meet
        meet_info_for = gw.meet_info_for
        save_account = gw.save_account
        _meet_key = gw._meet_key
        p = self.path.lower()
        if "/file/new" in p:
            print(f"[FILEPICKER UPLOAD] Host={self.headers.get('Host')} Path={self.path} "
                  f"CT={self.headers.get('Content-Type')} len={len(body)} head={body[:120]!r}")
            img, ext = None, ".png"
            for magic, e, end in ((b"\x89PNG\r\n\x1a\n", ".png", b"IEND\xaeB`\x82"), (b"\xff\xd8\xff", ".jpg", b"\xff\xd9")):
                i = body.find(magic)
                if i >= 0:
                    j = body.rfind(end)
                    img, ext = body[i:j + len(end)] if j > i else body[i:], e
                    break
            if not img:
                self._reply_json({"code": 400, "msg": "no image"})
                return True
            fid = "rosup" + os.urandom(8).hex()
            pdir = os.fspath(PORTRAITS_DIR)
            os.makedirs(pdir, exist_ok=True)
            with open(os.path.join(pdir, fid + ext), "wb") as f:
                f.write(img)
            print(f"[FILEPICKER UPLOAD] saved {fid}{ext} ({len(img)} B)")
            self._reply_json({"url": f"http://g89ros.fp.ps.easebar.com/file/{fid}", "file_id": fid, "code": 0})
            return True
        if "/tantanservice/" in p:
            # meethttp posts a JSON body ({"GID": ..., "SIGNATURE": ...}); older probes used a form.
            q = {k: v[0] for k, v in _up.parse_qs(_up.urlsplit(self.path).query).items()}
            if body:
                try:
                    j = json.loads(body.decode("utf-8", "replace"))
                    q.update(j if isinstance(j, dict) else {})
                except ValueError:
                    q.update({k: v[0] for k, v in _up.parse_qs(body.decode("utf-8", "replace")).items()})
            action = _up.urlsplit(self.path).path.rstrip("/").rsplit("/", 1)[-1].lower()
            print(f"[TANTAN] {self.command} {action} body={body[:200]!r}")
            if action in ("setportrait", "delportrait"):
                fid = ""
                if action == "setportrait":
                    for k, v in q.items():
                        if k.lower() in ("portrait", "fileid", "file_id", "fid", "url") and v:
                            fid = _re.sub(r".*/file/", "", str(v)).split("?")[0]
                self._reply_json({"Ret": 0, "Data": {"PORTRAIT": fid}})
            elif action == "requestmyinfo":
                data = meet_info_for(q.get("GID") or self.headers.get("X-Gid"))
                print(f"[TANTAN] requestMyInfo gid={data['GID']} nickname={data['NICKNAME']!r} "
                      f"portrait={data['PORTRAIT']!r} frame={data['IDENTIFYTAGINFO']}")
                self._reply_json({"Ret": 0, "Data": data})
            elif action in profile_screens.MEET_EDIT_FIELDS:
                meet = profile_screens.meet_apply_edit(get_meet(), action, q,
                                                       now=athlete_requests.game_now())
                save_account(_meet_key(), meet)
                self._reply_json({"Ret": 0, "Data": meet_info_for(account_link.current_gid())})
            else:                                        # Seek list, likes, location: nothing to show yet
                self._reply_json({"Ret": 0, "Data": {}})
            return True
        return False

    def do_GET(self):
        gw = _gateway()
        account_link = gw.account_link
        avatar_image = gw.avatar_image
        server_registry = gw.server_registry
        LOCAL_SERVER_IP = gw.LOCAL_SERVER_IP
        GATE_TCP_PORT = gw.GATE_TCP_PORT
        ua = self.headers.get("User-Agent", "")
        print(f"[GET] https?={isinstance(self.connection, ssl.SSLSocket)} Host={self.headers.get('Host')} Path={self.path} UA={ua[:80]}")
        account_link.note_device(self.path, ua)  # model, OS, version, time zone for the next login
        if self._avatar_upload():
            return
        path_lower = self.path.lower()
        host_only = canonical_host(self.headers.get("Host"))
        if host_only.endswith("mpsdk.easebar.com") and path_lower.startswith("/api/games/config"):
            fpath = os.path.join(os.fspath(REAL_DIR), "games_config.json")
            with open(fpath, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if "game_config" in cfg and "account_type" in cfg["game_config"]:
                if "guest" in cfg["game_config"]["account_type"]:
                    cfg["game_config"]["account_type"]["guest"]["enable"] = True
            body = json.dumps(cfg).encode()
            print(f"[FORGE games/config] -> {len(body)} bytes")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        # Cached-guest re-validation: NetEase answers 2003 "User does not exist", which the
        # client shows as "Slow connection". Forge the same user record as /users/login/.
        if host_only.endswith("mpsdk.easebar.com") and path_lower.startswith("/api/games/user/info"):
            import time as _t
            uid = account_link.device_uid(self.path)
            body = json.dumps({
                "code": 0, "alert_type": 0, "msg": "ok",
                "user": {"id": uid, "token": "localguesttoken0001", "username": "GuestLocal",
                         "nickname": "GuestLocal", "login_channel": "guest", "login_type": 7,
                         "is_guest": True, "is_bind": False, "avatar": "", "pc_ext_info": "",
                         "create_time": int(_t.time())},
            }).encode()
            print(f"[FORGE user/info] -> {body[:160]!r}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        # FilePicker download (client filePicker.download_file, host g89ros.fp.ps.easebar.com):
        # /file/<id>?fop=... -> portraits/<id>.png|.jpg, else portraits/default.png. The lobby avatar
        # has no built-in image in this build, so every portrait comes from here (see portrait_file_id).
        if path_lower.startswith("/file/"):
            fid = os.path.basename(self.path[len("/file/"):].split("?")[0])
            ctype, body, served = avatar_image(fid)
            print(f"[FILEPICKER] {fid!r} -> {served} ({len(body)} B)")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if host_only.endswith("mpsdk.easebar.com"):
            body = json.dumps({"code": 0, "alert_type": 0, "msg": "ok"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if host_only in PASSTHROUGH_HOSTS:
            print(f"  headers: {dict(self.headers)}")
            return passthrough(self)

        # 0. Static files captured from the real update server (real/ folder)
        if "query_product" in path_lower:
            _send_json(self, _query_product_payload())
            return

        static_map = {
            "/pl/h45na_hc": ("h45na_hc", "application/octet-stream"),
            "/pl/npk_version_na_android.plist": ("npk_version_na_android.patched.plist", "text/plain"),
            # ROS2 mode DLC list (Recruit Guide tile -> UIR2FlowActivity.reqDLCSize -> Plist.from_url);
            # the JSON patch reply below raised PatcherException and left the panel half-open.
            "/pl/npk_version_na_ros2_inner_android.plist": ("npk_version_na_ros2_inner_android.plist", "text/plain"),
            "/server_list_ad.txt": (os.environ.get("SERVER_LIST_FILE", "server_list_ad.local.txt"), "text/plain"),
            "/notice_pc_hw.txt": ("notice_pc_hw.txt", "text/plain"),
        }
        if self.path.split("?")[0] == "/server_list_ad.txt":
            body = server_registry.server_list_text()   # RoS_Server's Game servers list; None = static file
            if body is not None:
                print(f"  -> Serving server list from RoS_Server ({len(body)} bytes)")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
        route = static_map.get(self.path.split("?")[0])
        if route:
            fpath = os.path.join(os.fspath(REAL_DIR), route[0])
            with open(fpath, "rb") as f:
                body = f.read()
            print(f"  -> Serving real/{route[0]} ({len(body)} bytes)")
            self.send_response(200)
            self.send_header("Content-Type", route[1])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # 1. Catch Patch List / Version Check Requests
        if "patch" in path_lower or "version" in path_lower or "update" in path_lower:
            print(f"  -> Serving Patch Manifest (Up-to-date) for {self.path}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            # Standard NeoX / NetEase patcher up-to-date response structure
            patch_response = {
                "code": 200,
                "status": 0,
                "need_update": False,
                "latest_version": "1.610637.617289",
                "engine_version": "1.610637",
                "res_version": "617289",
                "patch_list": [],
                "filelist": []
            }
            self.wfile.write(json.dumps(patch_response).encode("utf-8"))
            return

        # 2. Catch Server List Requests (Loaded right after patch check finishes)
        if "server" in path_lower or "list" in path_lower:
            print(f"  -> Serving Server List pointing to {LOCAL_SERVER_IP}:{GATE_TCP_PORT}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            server_list = {
                "code": 200,
                "servers": [
                    {
                        "id": 1,
                        "name": "Local Emulator Server",
                        "ip": LOCAL_SERVER_IP,
                        "port": GATE_TCP_PORT,
                        "status": 1,       # 1 = Online / Green
                        "recommend": 1
                    }
                ]
            }
            self.wfile.write(json.dumps(server_list).encode("utf-8"))
            return

        # 3. Default Catch-All (UniSDK / Announcements / Notices)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"code": 200, "status": 1, "msg": "OK"}).encode("utf-8"))

    def do_POST(self):
        gw = _gateway()
        account_link = gw.account_link
        content_len = int(self.headers.get('Content-Length', 0))
        post_body = self.rfile.read(content_len)
        host = canonical_host(self.headers.get("Host"))
        account_link.note_device(self.path, self.headers.get("User-Agent", ""))
        if self._avatar_upload(post_body):
            return

        # Forge login success: NetEase's live server returns 1003 "service stopped" (guest)
        # or 2003 "User does not exist" (auto-login sdk_token re-validation).
        if host.endswith("mpsdk.easebar.com"):
            import time as _t
            uid = account_link.device_uid(self.path)
            forged = {
                "code": 0, "alert_type": 0, "msg": "ok",
                "user": {
                    "id": uid, "token": "localguesttoken0001",
                    "username": "GuestLocal", "nickname": "GuestLocal",
                    "login_channel": "guest", "login_type": 7, "is_guest": True,
                    "is_bind": False, "avatar": "", "pc_ext_info": "",
                    "create_time": int(_t.time()),
                },
                "config": {},
            }
            if "/api/devices/init" in self.path.lower():
                # mpay DeviceRequest parses response["device"]["id"]; without it the SDK shows "Slow connection".
                forged["device"] = {"id": f"{uid}-local-device"}
            body = json.dumps(forged).encode()
            print(f"[FORGE mpsdk-post] uid={uid} {self.path} -> {body[:200]!r}")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if "query_product" in self.path.lower():
            _send_json(self, _query_product_payload())
            return

        if host in PASSTHROUGH_HOSTS:
            print(f"[POST passthrough] {self.headers.get('Host')}{self.path} body={post_body[:300]!r}")
            return passthrough(self, post_body)
        print(f"[HTTP POST] Host: {self.headers.get('Host')} | Path: {self.path} | Body: {post_body[:200]}")

        # UniSDK Token / Login Verification. product_list is the pay table, not a handwritten
        # price list (the old "60" pack id is not in pay_goods.json; 9.99 is h45na.68).
        auth_response = {
            "code": 200,
            "status": 1,
            "uid": "100001",
            "token": "local_token_123456",
            "username": "LocalPlayer",
            "msg": "ok",
            "data": {},
            "product_list": _store_product_list(),
        }
        body = json.dumps(auth_response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_http_server():
    gw = _gateway()
    HOST_IP = gw.HOST_IP
    HTTP_PORT = gw.HTTP_PORT
    httpd = ThreadingHTTPServer((HOST_IP, HTTP_PORT), RoSHTTPHandler)
    print(f"[*] HTTP Patch/UniSDK Listener started on {HOST_IP}:{HTTP_PORT}")
    httpd.serve_forever()


class Stub8080Handler(BaseHTTPRequestHandler):
    """Minimal OK stub so UniSDK JNI stops blocking on PC:8080 ConnectException."""

    def log_message(self, fmt, *args):
        print(f"[HTTP:8080] {self.address_string()} {fmt % args}")

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"code":0,"status":"ok"}')

    def do_POST(self):
        self.do_GET()


def start_stub_8080():
    if os.environ.get("STUB_8080", "on") != "on":
        return
    gw = _gateway()
    HOST_IP = gw.HOST_IP
    httpd = ThreadingHTTPServer((HOST_IP, 8080), Stub8080Handler)
    print(f"[*] UniSDK stub HTTP on {HOST_IP}:8080 (STUB_8080=off to disable)")
    httpd.serve_forever()


class LoggingTLSServer(ThreadingHTTPServer):
    """HTTPS server that logs handshake failures (e.g. client rejected our cert)."""
    ssl_ctx = None

    def process_request_thread(self, request, client_address):
        # TLS handshake in the worker thread (not the accept loop): one stalled client
        # must not block every other HTTPS connection.
        try:
            request.settimeout(10)
            # The client's Seek/My Page service (meetconfigs.MEET_URL, built from msHttpAP) is
            # "http://<ip>:443": plain HTTP on this port. A TLS ClientHello starts with 0x16;
            # anything else is served as plain HTTP by the same handler.
            import socket as _socket
            first = request.recv(1, _socket.MSG_PEEK)
            if first and first != b"\x16":
                request.settimeout(None)
                return super().process_request_thread(request, client_address)
            request = self.ssl_ctx.wrap_socket(request, server_side=True)
            request.settimeout(None)
        except Exception as e:
            print(f"[HTTPS] {client_address[0]} handshake error: {type(e).__name__}: {e}")
            try:
                self.shutdown_request(request)
            except Exception:
                pass
            return
        super().process_request_thread(request, client_address)

    def handle_error(self, request, client_address):
        import sys
        err = sys.exc_info()[1]
        print(f"[HTTPS] {client_address[0]} error: {type(err).__name__}: {err}")

    PLAIN_CLOSE_WAIT = 3.0

    def shutdown_request(self, request):
        """Plain HTTP (My Page / TanTanService): let the client hang up first. The game's asyncore
        client (helpers/SimpleHttpClient._HTTPConnection) closes by itself once Content-Length bytes
        are in, but if the server closes first it runs handle_close on whatever has arrived: the
        reply was cut after 33 of 344 body bytes, httplib failed, the callback got None and the page
        showed "Seek is unavailable." with a blank name, avatar and frame."""
        if not isinstance(request, ssl.SSLSocket):
            try:
                request.settimeout(self.PLAIN_CLOSE_WAIT)
                while request.recv(4096):
                    pass
            except OSError:
                pass
        super().shutdown_request(request)


def start_https_server():
    gw = _gateway()
    HOST_IP = gw.HOST_IP
    HTTPS_PORT = gw.HTTPS_PORT
    CERT_DIR = gw.CERT_DIR
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(CERT_DIR, "server_chain.crt"), os.path.join(CERT_DIR, "server.key"))

    def sni_cb(sslobj, server_name, _ctx):
        print(f"[HTTPS] TLS ClientHello SNI={server_name}")
    ctx.sni_callback = sni_cb

    httpd = LoggingTLSServer((HOST_IP, HTTPS_PORT), RoSHTTPHandler, bind_and_activate=True)
    httpd.ssl_ctx = ctx   # per-connection wrap happens in LoggingTLSServer.process_request_thread
    print(f"[*] HTTPS Listener started on {HOST_IP}:{HTTPS_PORT}")
    httpd.serve_forever()



__all__ = [
    "LoggingTLSServer",
    "RoSHTTPHandler",
    "Stub8080Handler",
    "canonical_host",
    "passthrough",
    "resolve_real",
    "start_http_server",
    "start_https_server",
    "start_stub_8080",
]
