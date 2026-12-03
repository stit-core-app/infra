#!/usr/bin/env python3
# Тест команды агента (scripts/agent.py) для make validate. Копия установки — Makefile, скрипты и .env
# на образцовом env — во временной папке; подставной API на 127.0.0.1 держит правила бэкенда: Host
# localhost, вход JSON без Origin, изменяющий запрос с cookie сессии — только с Origin адреса
# установки, refresh одноразовый. Агент зовёт make api, как в README; человек входит через
# псевдотерминал. Живой бэкенд, docker и сеть не нужны.
#
# Код: 0 — всё верно; 1 — проверка упала (что — в stdout); 3 — проверить нечем (причина — в stdout).
import http.server
import json
import os
import select
import shutil
import signal
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time

try:
    import pty
except ImportError:
    pty = None

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FILES = ("Makefile", "scripts/local.sh", "scripts/preflight-env.sh", "scripts/agent.py")
EMAIL = "user@example.com"
# Знаки, которые ломают JSON и шелл, если их не экранировать.
PASSWORD = 'pa$$ "w\\ord" пароль'


class Failed(Exception):
    pass


def check(ok, text):
    if not ok:
        raise Failed(text)


class Stub:
    def __init__(self):
        self.lock = threading.Lock()
        self.access = self.refresh = None
        self.n = 0
        self.log = []
        self.refresh_delay = 0.0
        # Ответ выхода с ошибкой: 401 — вход уже закрыт, 500 — сбой приложения; None — обычный выход.
        self.logout_status = None
        self.port = 0
        self.projects = ""
        self.scheme = "http"

    def issue(self):
        self.n += 1
        self.access, self.refresh = "acc-%d" % self.n, "ref-%d" % self.n
        return [("Set-Cookie", "%s=%s; Path=/; HttpOnly; Secure; SameSite=Strict" % pair)
                for pair in (("access_token", self.access), ("refresh_token", self.refresh))]

    def calls(self, path):
        with self.lock:
            return [e for e in self.log if e["path"] == path]


def handler(stub):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            self.serve()

        do_POST = do_PUT = do_PATCH = do_DELETE = do_GET

        def reply(self, status, body=None, headers=()):
            data = b"" if body is None else json.dumps(body).encode("utf-8")
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            if body is not None:
                self.send_header("Content-Type", "application/problem+json" if status >= 400 else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def problem(self, status, code):
            self.reply(status, {"title": "stub", "status": status, "code": code, "detail": "подставной ответ"})

        def serve(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            cookies = {}
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name:
                    cookies[name] = value
            origin = self.headers.get("Origin")
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
            try:
                body = json.loads(raw.decode("utf-8")) if raw else None
            except ValueError:
                body = None
            entry = {"method": self.command, "path": self.path, "host": self.headers.get("Host"), "origin": origin,
                     "cookies": sorted(cookies), "type": ctype, "refresh_cookie": cookies.get("refresh_token")}
            if self.path == "/api/auth/login" and isinstance(body, dict):
                entry["login"] = {"email": body.get("email"), "agent": body.get("agent"),
                                  "password_ok": body.get("password") == PASSWORD}
            else:
                entry["body"] = body
            own = "%s://localhost:%d" % (stub.scheme, stub.port)
            with stub.lock:
                stub.log.append(entry)
            if entry["host"] != "localhost:%d" % stub.port:
                return self.problem(404, "NOT_FOUND")
            if self.command != "GET" and {"access_token", "refresh_token"} & set(cookies) and origin != own:
                return self.problem(403, "ORIGIN_NOT_ALLOWED")
            if self.path == "/api/auth/login":
                if origin not in (None, own) or (origin is None and ctype != "application/json"):
                    return self.problem(403, "ORIGIN_NOT_ALLOWED")
                if entry.get("login", {}).get("email") != EMAIL or not entry["login"]["password_ok"]:
                    return self.problem(401, "AUTH_INVALID_CREDENTIALS")
                with stub.lock:
                    headers = stub.issue()
                return self.reply(200, {"data": {"id": "u1", "email": EMAIL}}, headers)
            if self.path == "/api/auth/refresh":
                time.sleep(stub.refresh_delay)
                with stub.lock:
                    ok = stub.refresh is not None and cookies.get("refresh_token") == stub.refresh
                    headers = stub.issue() if ok else ()
                if not ok:
                    return self.problem(401, "AUTH_REFRESH_REUSED")
                return self.reply(204, None, headers)
            if self.path == "/api/auth/logout":
                if stub.logout_status:
                    return self.problem(stub.logout_status, "STUB_LOGOUT")
                with stub.lock:
                    if cookies.get("refresh_token") == stub.refresh:
                        stub.access = stub.refresh = None
                return self.reply(204)
            with stub.lock:
                ok = stub.access is not None and cookies.get("access_token") == stub.access
            if not ok:
                return self.problem(401, "AUTH_ACCESS_EXPIRED")
            if self.command == "GET" and self.path == "/api/projects":
                return self.reply(200, {"data": [], "total": 0, "page": 1, "size": 20})
            if self.command == "POST" and self.path == "/api/projects":
                if not isinstance(body, dict) or not str(body.get("strategy", "")).startswith(stub.projects + "/"):
                    return self.problem(422, "PROJECT_STRATEGY_NOT_FOUND")
                return self.reply(200, {"data": dict(body, id="p1")})
            if self.command == "POST" and self.path == "/api/projects/p1/load":
                return self.reply(200, {"data": {"maps": [{"map": "flow", "outcome": "loaded", "findings": []}]}})
            if self.command == "GET" and self.path.startswith("/api/projects/p1/maps"):
                return self.reply(200, {"data": [{"map": "flow"}], "total": 1, "page": 1, "size": 20})
            return self.problem(404, "NOT_FOUND")

    return Handler


# Переменные make снаружи (MAKEFLAGS make validate) и одноимённые M, P, BODY в копию не идут.
def clean_env():
    return {k: v for k, v in os.environ.items()
            if not k.startswith(("MAKE", "MFLAGS", "GNUMAKEFLAGS", "AGENT_")) and k not in ("M", "P", "BODY")}


def install(base, name, projects, port):
    root = os.path.join(base, name)
    os.makedirs(os.path.join(root, "scripts"))
    for rel in FILES:
        shutil.copy2(os.path.join(REPO, rel), os.path.join(root, rel))
    sample = subprocess.run(["bash", os.path.join(REPO, "scripts", "local.sh"), "sample-env"], check=True,
                            stdout=subprocess.PIPE).stdout.decode("utf-8")
    lines = []
    for line in sample.splitlines():
        if line.startswith("LOCAL_PORT="):
            line = "LOCAL_PORT=%d" % port
        elif line.startswith("LOCAL_PROJECTS_DIR="):
            line = "LOCAL_PROJECTS_DIR='%s'" % projects
        lines.append(line)
    fd = os.open(os.path.join(root, ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return root


def make(root, *args, cwd=None, env=None):
    p = subprocess.run(["make", "-s", "--no-print-directory"] + list(args), cwd=cwd or root, env=env or clean_env(),
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


# make agent-login в псевдотерминале: ответ на вопрос логина — по умолчанию, пароль — после его вопроса.
def login_tty(root, password=PASSWORD, timeout=20, env=None):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(root)
            os.execvpe("make", ["make", "-s", "--no-print-directory", "agent-login"], env or clean_env())
        finally:
            os._exit(127)
    script = [(("[%s]: " % EMAIL).encode("utf-8"), b"\n"), ("Пароль: ".encode("utf-8"), password.encode("utf-8") + b"\n")]
    out, seen, deadline = b"", 0, time.time() + timeout
    try:
        while True:
            if time.time() > deadline:
                os.kill(pid, signal.SIGKILL)
                raise Failed("make agent-login не закончил за %d с: %r" % (timeout, out[-300:]))
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                chunk = b""
            if not chunk:
                break
            out += chunk
            if script and script[0][0] in out[seen:]:
                seen = len(out)
                os.write(fd, script.pop(0)[1])
    finally:
        os.close(fd)
    status = os.waitpid(pid, 0)[1]
    return (os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1), out.decode("utf-8", "replace")


def session_of(root):
    path = os.path.join(root, ".agent-session")
    st = os.lstat(path)
    check(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o600,
          ".agent-session — не обычный файл с правами 600: %o" % st.st_mode)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    check(PASSWORD not in text and "pa$$" not in text, "в .agent-session записан пароль")
    return json.loads(text)


def scenario(stub, base):
    own = "http://localhost:%d" % stub.port
    projects = os.path.join(base, "projects")
    os.makedirs(projects)
    stub.projects = projects
    root = install(base, "install", projects, stub.port)
    session = os.path.join(root, ".agent-session")
    n = 0

    rc, out, err = make(root, "api", "P=/api/projects")
    check(rc != 0 and "make agent-login" in err and not stub.log, "make api без входа: код %d, %s" % (rc, err.strip()))
    rc, out, err = make(root, "agent-login")
    check(rc != 0 and "терминал" in err and not stub.log, "make agent-login без терминала: код %d, %s" % (rc, err.strip()))
    n += 2

    code, text = login_tty(root, password="не тот пароль")
    check(code != 0 and "AUTH_INVALID_CREDENTIALS" in text and not os.path.exists(session),
          "вход с неверным паролем: код %d, %s" % (code, text.strip()[-200:]))
    code, text = login_tty(root)
    check(code == 0, "make agent-login: код %d, %s" % (code, text.strip()[-300:]))
    check(PASSWORD not in text, "пароль виден в терминале при вводе")
    login = stub.calls("/api/auth/login")[-1]
    check(login["login"] == {"email": EMAIL, "agent": True, "password_ok": True}, "тело входа: %r" % login["login"])
    check(login["origin"] is None and login["type"] == "application/json" and login["cookies"] == [],
          "вход: Origin %r, тип %r, cookie %r" % (login["origin"], login["type"], login["cookies"]))
    check(login["host"] == "localhost:%d" % stub.port, "Host входа: %r" % login["host"])
    check(session_of(root) == {"access_token": stub.access, "refresh_token": stub.refresh},
          "в .agent-session не вход из ответа")
    n += 3

    rc, out, err = make(root, "api", "P=/api/projects")
    check(rc == 0 and json.loads(out)["total"] == 0, "GET /api/projects: код %d, %s %s" % (rc, out, err))
    last = stub.log[-1]
    check(last["cookies"] == ["access_token"] and last["origin"] is None,
          "GET: cookie %r, Origin %r" % (last["cookies"], last["origin"]))
    rc, out, err = make(root, "-C", root, "api", "P=/api/projects", cwd=base)
    check(rc == 0 and json.loads(out)["total"] == 0, "make -C <установка> api из другой папки: код %d, %s %s" % (rc, out, err))
    body = json.dumps({"org": "acme", "name": "Acme $x $(shell echo y) `z`", "strategy": projects + "/acme"})
    rc, out, err = make(root, "api", "M=POST", "P=/api/projects", "BODY=" + body)
    check(rc == 0 and json.loads(out)["data"]["id"] == "p1", "POST /api/projects: код %d, %s %s" % (rc, out, err))
    last = stub.log[-1]
    check(last["body"] == json.loads(body), "тело запроса дошло не как есть: %r" % last["body"])
    check(last["origin"] == own and last["type"] == "application/json" and last["cookies"] == ["access_token"],
          "POST: Origin %r, тип %r, cookie %r" % (last["origin"], last["type"], last["cookies"]))
    rc, out, err = make(root, "api", "M=POST", "P=/api/projects/p1/load")
    check(rc == 0 and json.loads(out)["data"]["maps"][0]["outcome"] == "loaded", "загрузка карт: код %d, %s %s" % (rc, out, err))
    rc, out, err = make(root, "api", "P=/api/projects/p1/maps?page=1&size=20")
    check(rc == 0 and json.loads(out)["total"] == 1, "перечень карт: код %d, %s %s" % (rc, out, err))
    rc, out, err = make(root, "api", "M=POST", "P=/api/projects",
                        "BODY=" + json.dumps({"org": "acme", "name": "Acme", "strategy": "/elsewhere"}))
    check(rc != 0 and "HTTP 422 PROJECT_STRATEGY_NOT_FOUND" in err and json.loads(out)["code"] == "PROJECT_STRATEGY_NOT_FOUND",
          "ответ 422: код %d, %s %s" % (rc, out, err))
    n += 5

    before = len(stub.log)
    for args, text in ((["M=POST", "P=/api/auth/logout"], "make agent-logout"), (["P=/health"], "/api/"),
                       (["P=/api/projects", "BODY={}"], "GET"), (["M=POST", "P=/api/projects", "BODY={oops"], "JSON"),
                       (["M=TRACE", "P=/api/projects"], "метод"), (["P=/api/../health"], "«..»")):
        rc, out, err = make(root, "api", *args)
        check(rc != 0 and text in err, "make api %s: код %d, %s" % (" ".join(args), rc, err.strip()))
        n += 1
    check(len(stub.log) == before, "отказ make api дошёл до API")

    # Истёкший access и два запроса разом: обновление одно, оба запроса проходят.
    with stub.lock:
        stub.access = "expired"
    stub.refresh_delay = 0.5
    procs = [subprocess.Popen(["make", "-s", "--no-print-directory", "api", "P=/api/projects/p1/maps"], cwd=root,
                              env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for _ in range(2)]
    results = [p.communicate(timeout=60) + (p.returncode,) for p in procs]
    stub.refresh_delay = 0.0
    check(all(r[2] == 0 for r in results), "запросы при истёкшем входе: %r" % [(r[2], r[1].decode("utf-8", "replace")) for r in results])
    refreshes = stub.calls("/api/auth/refresh")
    check(len(refreshes) == 1, "обновлений входа %d, а нужно одно" % len(refreshes))
    check(refreshes[0]["origin"] == own and refreshes[0]["cookies"] == ["refresh_token"],
          "обновление: Origin %r, cookie %r" % (refreshes[0]["origin"], refreshes[0]["cookies"]))
    check(session_of(root) == {"access_token": stub.access, "refresh_token": stub.refresh},
          "в .agent-session не вход обновления")
    lock = os.stat(os.path.join(root, ".agent-session.lock"))
    check(stat.S_IMODE(lock.st_mode) == 0o600, "права .agent-session.lock — %o" % stat.S_IMODE(lock.st_mode))
    n += 3

    # Вход закрыт на сервере (новый пароль, выход): файл входа уходит, агенту — подсказка.
    with stub.lock:
        stub.access = stub.refresh = None
    rc, out, err = make(root, "api", "P=/api/projects")
    check(rc != 0 and "make agent-login" in err and not os.path.exists(session),
          "закрытый вход: код %d, файл %s, %s" % (rc, os.path.exists(session), err.strip()))
    n += 1

    code, text = login_tty(root)
    check(code == 0, "вход после закрытого: код %d, %s" % (code, text.strip()[-300:]))
    first = session_of(root)
    code, text = login_tty(root)
    check(code == 0, "повторный вход: код %d, %s" % (code, text.strip()[-300:]))
    outs = stub.calls("/api/auth/logout")
    check(len(outs) == 1 and outs[0]["refresh_cookie"] == first["refresh_token"] and outs[0]["origin"] == own,
          "повторный вход не закрыл прежний вход агента: %r" % outs)
    current = session_of(root)["refresh_token"]
    rc, out, err = make(root, "agent-logout")
    outs = stub.calls("/api/auth/logout")
    check(rc == 0 and not os.path.exists(session) and len(outs) == 2 and outs[1]["refresh_cookie"] == current
          and outs[1]["origin"] == own and stub.refresh is None, "make agent-logout: код %d, %s" % (rc, err.strip()))
    n += 4

    # Сбой приложения при выходе файл входа оставляет; ответ 401 — вход уже закрыт: файл уходит, код 0.
    code, text = login_tty(root)
    check(code == 0, "вход перед выходом с ошибкой: код %d, %s" % (code, text.strip()[-300:]))
    stub.logout_status = 500
    rc, out, err = make(root, "agent-logout")
    check(rc != 0 and "HTTP 500" in err and os.path.exists(session),
          "выход при ответе 500: код %d, файл %s, %s" % (rc, os.path.exists(session), err.strip()))
    stub.logout_status = 401
    rc, out, err = make(root, "agent-logout")
    stub.logout_status = None
    check(rc == 0 and "уже закрыт" in out and not os.path.exists(session),
          "выход при ответе 401: код %d, файл %s, %s %s" % (rc, os.path.exists(session), out.strip(), err.strip()))
    n += 2

    os.mkdir(session)
    before = len(stub.log)
    rc, out, err = make(root, "api", "P=/api/projects")
    check(rc != 0 and "не обычный файл" in err and len(stub.log) == before,
          ".agent-session — папка: код %d, %s" % (rc, err.strip()))
    n += 1

    inner = install(projects, "inside", projects, stub.port)
    before = len(stub.log)
    rc, out, err = make(inner, "agent-login")
    check(rc != 0 and "видит приложение" in err and len(stub.log) == before,
          "вход в установке внутри папки проектов: код %d, %s" % (rc, err.strip()))
    n += 1
    return n


# Временный CA и сертификат localhost подставного HTTPS: ca — доверенный (SSL_CERT_FILE команды), other — чужой.
def tls_files(base):
    d = os.path.join(base, "tls")
    os.makedirs(d)

    def openssl(*args):
        subprocess.run(["openssl"] + list(args), cwd=d, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for ca in ("ca", "other"):
        openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", ca + ".key", "-out", ca + ".pem", "-days", "1",
                "-subj", "/CN=agent-test " + ca, "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "srv.key", "-out", "srv.csr", "-subj", "/CN=localhost")
    with open(os.path.join(d, "ext"), "w", encoding="utf-8") as f:
        f.write("subjectAltName=DNS:localhost\nextendedKeyUsage=serverAuth\n")
    openssl("x509", "-req", "-in", "srv.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial", "-out", "srv.pem",
            "-days", "1", "-extfile", "ext")
    return d


# Сервер: папка хаба без .env, адрес кабинета — APP_URL в .env.local; подставной API — по HTTPS.
def server_scenario(base):
    tls = tls_files(base)
    stub = Stub()
    stub.scheme = "https"
    stub.projects = "/srv/projects"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(stub))
    server.daemon_threads = True
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(os.path.join(tls, "srv.pem"), os.path.join(tls, "srv.key"))
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.handle_error = lambda *args: None
    stub.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    own = "https://localhost:%d" % stub.port
    n = 0
    try:
        hub = os.path.join(base, "hub")
        os.makedirs(os.path.join(hub, "scripts"))
        for rel in FILES:
            shutil.copy2(os.path.join(REPO, rel), os.path.join(hub, rel))
        with open(os.path.join(hub, ".env.local"), "w", encoding="utf-8") as f:
            f.write("SSH_HOST=203.0.113.10\nAPP_URL=%s\nAPP_LOGIN=%s\n" % (own, EMAIL))
        trusted = dict(clean_env(), SSL_CERT_FILE=os.path.join(tls, "ca.pem"))
        foreign = dict(clean_env(), SSL_CERT_FILE=os.path.join(tls, "other.pem"))

        code, text = login_tty(hub, env=foreign)
        check(code != 0 and "сертификат" in text and not stub.calls("/api/auth/login")
              and not os.path.exists(os.path.join(hub, ".agent-session")),
              "вход в сервер с чужим сертификатом: код %d, %s" % (code, text.strip()[-200:]))
        code, text = login_tty(hub, env=trusted)
        check(code == 0, "make agent-login в сервер: код %d, %s" % (code, text.strip()[-300:]))
        login = stub.calls("/api/auth/login")[-1]
        check(login["login"] == {"email": EMAIL, "agent": True, "password_ok": True} and login["origin"] is None
              and login["host"] == "localhost:%d" % stub.port, "вход в сервер: %r" % login)
        check(session_of(hub) == {"access_token": stub.access, "refresh_token": stub.refresh},
              "в .agent-session хаба не вход из ответа")
        n += 3

        body = json.dumps({"org": "acme", "name": "Acme", "strategy": stub.projects + "/acme"})
        rc, out, err = make(hub, "api", "M=POST", "P=/api/projects", "BODY=" + body, env=trusted)
        last = stub.log[-1]
        check(rc == 0 and last["origin"] == own and last["host"] == "localhost:%d" % stub.port
              and last["cookies"] == ["access_token"], "POST в сервер: код %d, %r %s" % (rc, last, err.strip()))
        rc, out, err = make(hub, "api", "P=/api/projects", env=foreign)
        check(rc != 0 and "сертификат" in err, "запрос с чужим сертификатом: код %d, %s" % (rc, err.strip()))
        rc, out, err = make(hub, "agent-logout", env=trusted)
        check(rc == 0 and not os.path.exists(os.path.join(hub, ".agent-session")) and stub.access is None,
              "выход из сервера: код %d, %s %s" % (rc, out, err))
        n += 3

        for url, text in (("http://localhost:%d" % stub.port, "https://"), (own + "/cabinet", "без пути"), ("", "APP_URL")):
            with open(os.path.join(hub, ".env.local"), "w", encoding="utf-8") as f:
                f.write("APP_URL=%s\n" % url if url else "SSH_HOST=203.0.113.10\n")
            before = len(stub.log)
            rc, out, err = make(hub, "api", "P=/api/projects", env=trusted)
            check(rc != 0 and text in err and len(stub.log) == before, "APP_URL=%r: код %d, %s" % (url, rc, err.strip()))
            n += 1
        # Порт 443 в Origin не пишется; make rebuild с адресом сервера — отказ.
        with open(os.path.join(hub, ".env.local"), "w", encoding="utf-8") as f:
            f.write("APP_URL=https://app.example.com:443\n")
        probe = ("import importlib.util; s = importlib.util.spec_from_file_location('agent', %r); m = "
                 "importlib.util.module_from_spec(s); s.loader.exec_module(m); i = m.Install(); "
                 "print(i.origin, i.host, i.port)" % os.path.join(hub, "scripts", "agent.py"))
        p = subprocess.run([sys.executable, "-I", "-c", probe], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        check(p.stdout.decode("utf-8").split() == ["https://app.example.com", "app.example.com", "443"],
              "адрес с портом 443: %s" % p.stdout.decode("utf-8", "replace").strip())
        p = subprocess.run([sys.executable, "-I", os.path.join(hub, "scripts", "agent.py"), "rebuild-plan"],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        check(p.returncode == 2 and "локальной установки" in p.stderr.decode("utf-8", "replace"),
              "rebuild-plan с адресом сервера: код %d" % p.returncode)
        n += 2
        with open(os.path.join(hub, ".env"), "w", encoding="utf-8") as f:
            f.write("ENV=prod\n")
        rc, out, err = make(hub, "api", "P=/api/projects", env=trusted)
        check(rc != 0 and "с рабочей станции" in err, "вход агента на сервере с .env: код %d, %s" % (rc, err.strip()))
        n += 1
    finally:
        server.shutdown()
        server.server_close()
    return n


def main():
    if pty is None:
        print("нет модуля pty: тест — для Linux и macOS")
        return 3
    for tool in ("make", "bash"):
        if shutil.which(tool) is None:
            print("%s не установлен" % tool)
            return 3
    stub = Stub()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(stub))
    server.daemon_threads = True
    stub.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = tempfile.mkdtemp(prefix="agent-test.")
    try:
        n = scenario(stub, base)
        if shutil.which("openssl"):
            n += server_scenario(base)
    except (Failed, subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as e:
        # Одной строкой: make validate показывает последнюю.
        text = str(e) if isinstance(e, Failed) else "%s: %s" % (e.__class__.__name__, e)
        print(" ".join(text.split()))
        return 1
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(base, ignore_errors=True)
    print("проверок: %d — вход в терминале, запросы make api, обновление входа, выход; сервер — по HTTPS%s"
          % (n, "" if shutil.which("openssl") else " не проверен: нет openssl"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
