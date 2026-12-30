"""A stand-in for GitHub and GitLab on this computer: device flow, refresh, lists in pages and real downloads by Git.
Made from the public documentation of both. It is not GitHub and not GitLab."""

import json
import os
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote

import stand_ins

GIT = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip() + "/git-http-backend"


def git(at, *args):
    who = ["-c", "user.name=Made Up", "-c", "user.email=made@up.example", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(at), *who, *args], check=True, capture_output=True)


def repository(root, name, files, branches=()):
    """A bare repository with a main branch and more branches. branches: {name: files}."""
    work, bare = root / "work" / name, root / "bare" / (name + ".git")
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")

    def put(what):
        for f, text in what.items():
            (work / f).parent.mkdir(parents=True, exist_ok=True)
            (work / f).write_text(text)
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "made up")

    put(files)
    for b, more in dict(branches).items():
        git(work, "checkout", "-q", "-b", b, "main")
        put(more)
        git(work, "checkout", "-q", "main")
    bare.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(bare)], check=True, capture_output=True)
    git(bare, "config", "uploadpack.allowFilter", "true")
    git(bare, "config", "http.receivepack", "false")
    return bare


def trust_in_git(pem, monkeypatch) -> None:
    """Git trusts this certificate for one test. Git for Windows asks Windows about certificates and does not read this file,
    unless it is told to use OpenSSL as on other computers. The program itself is not changed by this."""
    settings = pem.with_suffix(".gitconfig")
    settings.write_text("[http]\n\tsslBackend = openssl\n" if os.name == "nt" else "", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("GIT_SSL_CAINFO", str(pem))


class CodeHost:
    """repos: {name: {"private", "branches", "branch"}}. secret: what a request must carry. answers: what the sign-in says
    next. log: (method, path, Authorization) of every request."""

    def __init__(self, folder, monkeypatch, names=("localhost",)):
        self.root, self.repos, self.log, self.answers = folder, {}, [], []
        self.secret, self.refresh_secret, self.renewals, self.lives = "made-up-access-1", "made-up-renew-1", 0, 28800
        self.fault: dict = {}  # path beginning: (status, headers, body)
        self.scopes, self.user, self.installed = "", "example-company", True
        cert, pem = stand_ins.certificate(folder, names)
        (folder / "trust.pem").write_text(pem)
        monkeypatch.setenv("SSL_CERT_FILE", str(folder / "trust.pem"))
        trust_in_git(folder / "trust.pem", monkeypatch)
        host = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                host.serve(self, b"")

            def do_POST(self):
                if self.headers.get("Transfer-Encoding") == "chunked":
                    body = b""
                    while n := int(self.rfile.readline().strip() or b"0", 16):
                        body += self.rfile.read(n)
                        self.rfile.readline()
                    self.rfile.readline()
                else:
                    body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                host.serve(self, body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        line = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        line.load_cert_chain(cert)
        self.httpd.socket = line.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.name = f"localhost:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def add(self, name, files, branches=(), private=True):
        repository(self.root, name, files, branches)
        self.repos[name] = {"private": private, "branch": "main", "branches": ["main", *dict(branches)]}

    # ---------------------------------------------------------------- answers
    def serve(self, h, body):
        path, _, query = h.path.partition("?")
        auth = h.headers.get("Authorization", "")
        self.log.append((h.command, h.path, auth))
        q = {k: v[0] for k, v in parse_qs(query).items()}
        form = {k: v[0] for k, v in parse_qs(body.decode("latin-1")).items()} if b"=" in body[:200] else {}
        for start, (status, headers, text) in self.fault.items():
            if path.startswith(start):
                return self.send(h, status, text, headers)
        if path.endswith("/info/refs") and ".git/" not in path:  # GitLab sends the short address on
            name = path.removesuffix("/info/refs")
            return self.send(h, 301, {}, {"Location": f"https://{self.name}{name}.git/info/refs?{query}"})
        if ".git/" in path:
            return self.git(h, path, query, body, auth)
        if path in ("/login/device/code", "/oauth/authorize_device"):
            page = f"https://{self.name}/evil"  # the program must show the page it knows, not this one
            return self.send(
                h,
                200,
                {
                    "device_code": "made-up-device",
                    "user_code": "WXYZ-1234",
                    "verification_uri": page,
                    "expires_in": 900,
                    "interval": 5,
                },
            )
        if path in ("/login/oauth/access_token", "/oauth/token"):
            return self.token(h, path, form)
        if auth != f"Bearer {self.secret}":
            return self.send(h, 401, {"message": "Bad credentials"})
        api = path.removeprefix("/api/v3").removeprefix("/api/v4")
        self.send(h, *self.api(api, q, path.startswith("/api/v4")))

    def token(self, h, path, form):
        bad = 400 if path == "/oauth/token" else 200
        if form.get("grant_type") == "refresh_token":
            time.sleep(0.05)  # long enough for a second thread to come in
            if form.get("refresh_token") != self.refresh_secret:
                return self.send(h, bad, {"error": "invalid_grant" if bad == 400 else "bad_refresh_token"})
            self.renewals += 1
            self.secret, self.refresh_secret = f"made-up-access-r{self.renewals}", f"made-up-renew-r{self.renewals}"
        else:
            said = self.answers.pop(0) if self.answers else "authorization_pending"
            if said != "yes":
                return self.send(h, bad, {"error": said, "error_description": "words of the server"})
        self.send(
            h,
            200,
            {
                "access_token": self.secret,
                "refresh_token": self.refresh_secret,
                "expires_in": self.lives,
                "token_type": "bearer",
            },
        )

    def api(self, path, q, gitlab):
        def one(n):
            r = self.repos[n]
            if gitlab:
                seen = "private" if r["private"] else "public"
                return {"path_with_namespace": n, "visibility": seen, "default_branch": r["branch"]} | {
                    "last_activity_at": "2026-12-01T10:00:00Z"
                }
            return {
                "full_name": n,
                "private": r["private"],
                "default_branch": r["branch"],
                "pushed_at": "2026-12-01T10:00:00Z",
            }

        def page(items):
            size, no = int(q.get("per_page", 20)), int(q.get("page", 1))
            return items[(no - 1) * size : no * size]

        scopes = {"X-OAuth-Scopes": self.scopes} if self.scopes and not gitlab else {}
        if path == "/user":
            return 200, {"username" if gitlab else "login": self.user}, scopes
        if path == "/personal_access_tokens/self":
            return (200, {"scopes": self.scopes.split(","), "expires_at": "2030-01-01"}) if self.scopes else (401, {})
        if path in ("/user/repos", "/projects"):
            return 200, page([one(n) for n in self.repos])
        if path == "/user/installations":
            return 200, {"installations": page([{"id": 7}] if self.installed else [])}
        if path == "/user/installations/7/repositories":
            return 200, {"repositories": page([one(n) for n in self.repos])}
        rest = path.removeprefix("/projects/" if gitlab else "/repos/")
        for n, r in self.repos.items():
            at = rest.removeprefix(n.replace("/", "%2F") if gitlab else n)
            if at == rest:
                continue
            at = at.removeprefix("/repository")
            if not at:
                return 200, one(n)
            if at == "/branches":
                return 200, page([{"name": b} for b in r["branches"]])
            if unquote(at.removeprefix("/branches/")) in r["branches"]:
                return 200, {"name": unquote(at.removeprefix("/branches/"))}
        return 404, {"message": "Not Found"}

    def send(self, h, status, body, headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h.send_response(status)
        for k, v in (headers or {}).items():
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)

    def git(self, h, path, query, body, auth):
        import base64

        name = path.split(".git/")[0].lstrip("/")
        given = base64.b64decode(auth.removeprefix("Basic ")).decode() if auth.startswith("Basic ") else ""
        if name not in self.repos or (self.repos[name]["private"] and given.partition(":")[2] != self.secret):
            return self.send(h, 401, {}, {"WWW-Authenticate": 'Basic realm="made up"'})
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": str(self.root / "bare"),
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "REQUEST_METHOD": h.command,
            "CONTENT_TYPE": h.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "REMOTE_ADDR": "127.0.0.1",
            "GIT_PROTOCOL": h.headers.get("Git-Protocol", ""),
        }
        if h.headers.get("Content-Encoding"):
            env["HTTP_CONTENT_ENCODING"] = h.headers["Content-Encoding"]
        out = subprocess.run([GIT], input=body, capture_output=True, env=env).stdout
        head, _, data = out.partition(b"\r\n\r\n")
        headers = dict(x.split(": ", 1) for x in head.decode().split("\r\n") if ": " in x)
        self.send(h, int(headers.pop("Status", "200").split()[0]), data, headers)
