#!/usr/bin/env python3
# Тест make update, make rebuild и make uninstall (scripts/local.sh) и папки данных app-data у make up и
# make doctor для make validate. Копия установки —
# Makefile, скрипты, файлы модели и .env на образцовом env — во временной папке, для make update — клоном
# git временного репо. Вместо docker — подставная команда: пишет в журнал аргументы и SEED_ADMIN_*, держит
# в файле состояния базы Postgres (имя → номер базы и отметка) и отвечает на запросы psql по их тексту.
# Подставной API на 127.0.0.1 — вход человека JSON без Origin, подключение проекта и загрузка карт с
# cookie и Origin адреса установки. Человек отвечает в псевдотерминале. Живой Docker и сеть не нужны.
#
# Код: 0 — всё верно; 1 — проверка упала (что — в stdout); 3 — проверить нечем (причина — в stdout).
import http.server
import json
import os
import select
import shlex
import shutil
import signal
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
SCRIPTS = ("Makefile", "scripts/local.sh", "scripts/preflight-env.sh", "scripts/agent.py")
LOGIN = "owner@example.com"
PASSWORD = 'pa$$ "w\\ord" пароль'
DB = "stit"
OLD = DB + "_before_rebuild"
SESSION = ".agent-session"
PROJECT = "verbs-test"
IMAGES = "ghcr.io/stit-core-app/backend:v0.1.0 ghcr.io/stit-core-app/frontend:v0.1.0 postgres:17.9-alpine"

FAKE_DOCKER = r'''import json, os, re, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as f:
    seed = {k: v for k, v in os.environ.items() if k.startswith("SEED_ADMIN_")}
    f.write(json.dumps({"args": args, "seed": seed}) + "\n")
env = os.environ.get
if args[:1] == ["info"]:
    if "--format" in args:
        print("[name=seccomp,profile=builtin name=cgroupns]")
    sys.exit(0)
if args[:1] == ["version"]:
    print("28.3.0")
    sys.exit(0)
if args[:3] == ["compose", "version", "--short"]:
    print("2.30.3")
    sys.exit(0)
if args[:2] == ["image", "rm"]:
    sys.exit(1 if args[2] in (env("FAKE_IMAGE_BUSY") or "").split() else 0)
if "config" in args and "--images" in args:
    print("\n".join((env("FAKE_IMAGES") or "").split()))
    sys.exit(0)
if "psql" in args:
    if env("FAKE_DB") == "down":
        sys.stderr.write("service postgres is not running\n")
        sys.exit(1)
    with open(env("FAKE_STATE"), encoding="utf-8") as f:
        s = json.load(f)
    rest = args[args.index("psql"):]
    if "/docker-entrypoint-initdb.d/00-init.sql" in rest:
        sys.exit(0)
    sql, base = rest[rest.index("-c") + 1], rest[rest.index("-d") + 1]
    out, m = None, re.search(r'alter database "([^"]+)" rename to "([^"]+)"', sql)
    if m:
        s["dbs"][m.group(2)] = s["dbs"].pop(m.group(1))
    elif re.search(r'create database "([^"]+)"', sql):
        s["n"] += 1
        s["dbs"][re.search(r'create database "([^"]+)"', sql).group(1)] = {"id": s["n"], "mark": ""}
    elif re.search(r'drop database (if exists )?"([^"]+)"', sql):
        s["dbs"].pop(re.search(r'drop database (if exists )?"([^"]+)"', sql).group(2), None)
    elif re.search(r"comment on database \"([^\"]+)\" is '([^']*)'", sql):
        m = re.search(r"comment on database \"([^\"]+)\" is '([^']*)'", sql)
        s["dbs"][m.group(1)]["mark"] = m.group(2)
    elif re.search(r"from pg_database where datname = '([^']+)'", sql):
        out = "1" if re.search(r"from pg_database where datname = '([^']+)'", sql).group(1) in s["dbs"] else ""
    elif "shobj_description" in sql:
        out = s["dbs"].get(base, {}).get("mark", "")
    elif "json_agg" in sql:
        if env("FAKE_PROJECTS_ERR"):
            sys.stderr.write('ERROR:  relation "projects" does not exist\n')
            sys.exit(1)
        out = env("FAKE_PROJECTS") or "[]"
    elif "written_revision" in sql:
        out = env("FAKE_UNWRITTEN") or ""
    elif "from users" in sql:
        out = env("FAKE_LOGIN") or ""
    with open(env("FAKE_STATE"), "w", encoding="utf-8") as f:
        json.dump(s, f)
    if out:
        print(out)
    sys.exit(0)
if "backend-seed-admin" in args:
    sys.exit(int(env("FAKE_SEED_RC") or "0"))
if "up" in args:
    sys.exit(int(env("FAKE_UP_RC") or "0"))
sys.exit(0)
'''


class Failed(Exception):
    pass


def check(ok, text):
    if not ok:
        raise Failed(text)


class Stub:
    def __init__(self):
        self.lock = threading.Lock()
        self.log = []
        self.port = 0
        self.fail_load = False
        self.n = 0


def handler(stub):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                body = json.loads(raw.decode("utf-8")) if raw else None
            except ValueError:
                body = None
            cookies = dict(p.strip().partition("=")[::2] for p in (self.headers.get("Cookie") or "").split(";") if p.strip())
            own = "http://localhost:%d" % stub.port
            origin = self.headers.get("Origin")
            entry = {"path": self.path, "origin": origin, "cookies": sorted(cookies), "host": self.headers.get("Host")}
            if self.path == "/api/auth/login" and isinstance(body, dict):
                entry["login"] = {"email": body.get("email"), "agent": body.get("agent", "нет"),
                                  "password_ok": body.get("password") == PASSWORD}
            else:
                entry["body"] = body
            with stub.lock:
                stub.log.append(entry)
            if entry["host"] != "localhost:%d" % stub.port:
                return self.reply(404, {"code": "NOT_FOUND"})
            if self.path == "/api/auth/login":
                if origin is not None or entry["login"]["email"] != LOGIN or not entry["login"]["password_ok"]:
                    return self.reply(401, {"code": "AUTH_INVALID_CREDENTIALS"})
                with stub.lock:
                    stub.n += 1
                    n = stub.n
                return self.reply(200, {"data": {"email": LOGIN}}, [
                    ("Set-Cookie", "access_token=acc-%d; Path=/; HttpOnly; Secure; SameSite=Strict" % n),
                    ("Set-Cookie", "refresh_token=ref-%d; Path=/; HttpOnly; Secure; SameSite=Strict" % n)])
            if origin != own or not cookies:
                return self.reply(403, {"code": "ORIGIN_NOT_ALLOWED"})
            if self.path == "/api/auth/logout":
                return self.reply(204)
            if cookies.get("access_token") != "acc-%d" % stub.n:
                return self.reply(401, {"code": "UNAUTHORIZED"})
            if self.path == "/api/projects" and isinstance(body, dict) and sorted(body) == ["name", "org", "strategy"]:
                return self.reply(200, {"data": {"id": "p-" + body["org"], "org": body["org"]}})
            if self.path.startswith("/api/projects/p-") and self.path.endswith("/load"):
                if stub.fail_load:
                    return self.reply(422, {"code": "EXCHANGE_LAYER_CHECK_FAILED", "detail": "карта не прошла проверку"})
                return self.reply(200, {"data": {"maps": [{"map": "a", "outcome": "loaded", "findings": []},
                                                          {"map": "b", "outcome": "loaded", "findings": []}]}})
            return self.reply(404, {"code": "NOT_FOUND"})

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

    return Handler


def run(cmd, cwd, env=None):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=60)
    return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")


# git теста — без настроек человека: ни глобального, ни системного конфига.
GIT_VARS = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_VARS)
    return env


def git(cwd, *args):
    code, out = run(["git"] + list(args), cwd, git_env())
    check(code == 0, "git %s: %s" % (" ".join(args), out.strip()))
    return out.strip()


# Копия установки в base/<name>: файлы репо, .env образцового env с портом подставного API, подставной
# docker. clone — папка установки клоном временного репо base/origin.
def install(base, name, port, clone=False):
    root = os.path.join(base, name)
    src = os.path.join(base, "origin") if clone else root
    local = os.path.join(REPO, "scripts", "local.sh")
    model = [f for f in subprocess.run(["bash", local, "files"], check=True, stdout=subprocess.PIPE)
             .stdout.decode("utf-8").split() if f != "-f"]
    for rel in SCRIPTS + tuple(model) + (("NOTES",) if clone else ()):
        os.makedirs(os.path.dirname(os.path.join(src, rel)), exist_ok=True)
        if rel == "NOTES":
            with open(os.path.join(src, rel), "w", encoding="utf-8") as f:
                f.write("заметка\n")
        else:
            shutil.copy2(os.path.join(REPO, rel), os.path.join(src, rel))
    if clone:
        git(src, "init", "-q", "-b", "main")
        git(src, "add", "-A")
        git(src, "commit", "-q", "-m", "начало")
        git(base, "clone", "-q", src, root)
    # Порт — подставного API, имя проекта — своё: команда установки на этой машине не дойдёт до чужого
    # стека, даже если подставной docker не сработает. Папка проектов — своя и на месте: без неё make up
    # откажет до docker compose up.
    sample = subprocess.run(["bash", local, "sample-env"], check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
    projects = os.path.join(base, name + ".projects")
    os.makedirs(projects, exist_ok=True)
    swap = {"LOCAL_PORT": "%d" % port, "PROJECT_NAME": PROJECT, "LOCAL_PROJECTS_DIR": projects}
    sample = "".join("%s=%s\n" % (line.split("=", 1)[0], swap[line.split("=", 1)[0]])
                     if line.split("=", 1)[0] in swap else line + "\n" for line in sample.splitlines())
    fd = os.open(os.path.join(root, ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(sample)
    bindir = os.path.join(base, "bin")
    if not os.path.isdir(bindir):
        os.makedirs(bindir)
        with open(os.path.join(base, "fake-docker.py"), "w", encoding="utf-8") as f:
            f.write(FAKE_DOCKER)
        docker = os.path.join(bindir, "docker")
        with open(docker, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nexec %s -I %s "$@"\n' % (shlex.quote(sys.executable),
                                                        shlex.quote(os.path.join(base, "fake-docker.py"))))
        os.chmod(docker, 0o755)
    return root


def state(base, dbs=None):
    path = os.path.join(base, "state.json")
    if dbs is not None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"n": max([d["id"] for d in dbs.values()] or [0]), "dbs": dbs}, f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)["dbs"]


# Переменные make снаружи, SEED_ADMIN_*, FAKE_* и GIT_* в копию не идут; docker — только подставной.
def env_for(base, **fake):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("MAKE", "MFLAGS", "GNUMAKEFLAGS", "SEED_ADMIN_", "FAKE_", "GIT_"))}
    env.update(GIT_VARS)
    env.update(fake)
    env["PATH"] = os.path.join(base, "bin") + os.pathsep + os.environ.get("PATH", "")
    env["FAKE_DOCKER_LOG"] = os.path.join(base, "docker.log")
    env["FAKE_STATE"] = os.path.join(base, "state.json")
    env.setdefault("FAKE_IMAGES", IMAGES)
    check(shutil.which("docker", path=env["PATH"]) == os.path.join(base, "bin", "docker"), "docker теста — не подставной")
    open(env["FAKE_DOCKER_LOG"], "w").close()
    return env


def calls(base):
    with open(os.path.join(base, "docker.log"), encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def sql(base):
    out = []
    for c in calls(base):
        if "psql" in c["args"]:
            rest = c["args"][c["args"].index("psql"):]
            out.append(rest[rest.index("-c") + 1] if "-c" in rest else "init.sql")
    return out


def has_call(base, *words):
    return any(all(w in c["args"] for w in words) for c in calls(base))


# make <verb> в псевдотерминале: script — пары «текст на экране → ответ».
def make_tty(root, env, verb, script=(), timeout=30):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(root)
            os.execvpe("make", ["make", "-s", "--no-print-directory"] + verb.split(), env)
        finally:
            os._exit(127)
    script = [(want.encode("utf-8"), answer.encode("utf-8")) for want, answer in script]
    out, seen, deadline = b"", 0, time.time() + timeout
    try:
        while True:
            if time.time() > deadline:
                os.kill(pid, signal.SIGKILL)
                raise Failed("make %s не закончил за %d с: %s" % (verb, timeout, out[-300:].decode("utf-8", "replace")))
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
    return (os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1), out.decode("utf-8", "replace"), len(script)


def make(root, env, verb):
    return run(["make", "-s", "--no-print-directory"] + verb.split(), root, env)


def short(text):
    return " ".join(text.split())[-400:]


def test_update(base, port):
    n = 0
    root = install(base, "update", port, clone=True)
    origin = os.path.join(base, "origin")
    state(base, {DB: {"id": 1, "mark": "seed-admin"}})
    with open(os.path.join(origin, "NEWS"), "w", encoding="utf-8") as f:
        f.write("новая версия\n")
    git(origin, "add", "NEWS")
    git(origin, "commit", "-q", "-m", "новая версия")
    head = git(origin, "rev-parse", "HEAD")

    # Правленый файл репо и версия не на ветке — отказ до git pull и docker compose up.
    with open(os.path.join(root, "NOTES"), "a", encoding="utf-8") as f:
        f.write("правка\n")
    env = env_for(base)
    code, out = make(root, env, "update")
    check(code != 0 and "правлены файлы репо" in out and git(root, "rev-parse", "HEAD") != head
          and not has_call(base, "up"), "make update с правленым файлом: код %d, %s" % (code, short(out)))
    git(root, "checkout", "-q", "NOTES")
    git(root, "checkout", "-q", "--detach")
    env = env_for(base)
    code, out = make(root, env, "update")
    check(code != 0 and "не на ветке" in out and "git checkout main" in out and not has_call(base, "up"),
          "make update не на ветке: код %d, %s" % (code, short(out)))
    git(root, "checkout", "-q", "main")
    n += 2

    env = env_for(base)
    code, out = make(root, env, "update")
    check(code == 0 and git(root, "rev-parse", "HEAD") == head and os.path.isfile(os.path.join(root, "NEWS"))
          and "Версия " in out and "Готово" in out, "make update: код %d, %s" % (code, short(out)))
    data = os.path.join(root, "app-data")
    check(os.path.isdir(data) and (os.stat(data).st_mode & 0o777) == 0o750,
          "make up не создал папку данных app-data с правами 0750")
    ups = [c["args"] for c in calls(base) if "up" in c["args"]]
    check(len(ups) == 1 and "--remove-orphans" in ups[0] and "--wait" in ups[0] and "compose.local.yml" in ups[0],
          "после git pull — не один docker compose up стека: %r" % ups)
    # Установка с одной папкой проектов вид не меняет: список стратегий не появляется, модель — папкой целиком.
    check("compose.local.folder.yml" in ups[0] and "projects.local.yml" not in ups[0]
          and not os.path.exists(os.path.join(root, "projects.local.yml")),
          "make update сменил вид установки с папкой проектов: %r" % ups[0])
    # app-data — не папка: make up отказывает до docker compose up.
    os.rmdir(data)
    with open(data, "w", encoding="utf-8") as f:
        f.write("не папка\n")
    env = env_for(base)
    code, out = make(root, env, "up")
    check(code != 0 and "не ваша папка" in out and not has_call(base, "up"),
          "make up с app-data не папкой: код %d, %s" % (code, short(out)))
    os.remove(data)
    env = env_for(base)
    code, out = make(root, env, "update")
    check(code == 0 and "Новой версии нет" in out, "make update без новой версии: код %d, %s" % (code, short(out)))
    n += 3
    return n


def test_uninstall(base, port):
    n = 0
    root = install(base, "uninstall", port)
    state(base, {DB: {"id": 1, "mark": "seed-admin"}})

    def session_files():
        for name in (SESSION, SESSION + ".lock"):
            with open(os.path.join(root, name), "w", encoding="utf-8") as f:
                f.write("{}\n")

    session_files()
    os.makedirs(os.path.join(root, "app-data", "projects"), mode=0o750)
    env = env_for(base)
    code, out = make(root, env, "uninstall")
    check(code != 0 and "терминале" in out and not has_call(base, "down"),
          "make uninstall без терминала: код %d, %s" % (code, short(out)))
    env = env_for(base)
    code, out = make(root, env, "uninstall IMAGES=yes")
    check(code != 0 and "IMAGES=yes" in out and not has_call(base, "down"),
          "make uninstall IMAGES=yes: код %d, %s" % (code, short(out)))
    env = env_for(base)
    code, out = make(root, env, "uninstall APP_DATA=yes")
    check(code != 0 and "APP_DATA=yes" in out and not has_call(base, "down"),
          "make uninstall APP_DATA=yes: код %d, %s" % (code, short(out)))
    env = env_for(base)
    code, out, _ = make_tty(root, env, "uninstall", (("Введите «удалить»: ", "да\n"),))
    check(code != 0 and "ничего не удалено" in out and not has_call(base, "down")
          and os.path.isfile(os.path.join(root, ".env")), "make uninstall, ответ «да»: код %d, %s" % (code, short(out)))
    n += 4

    # Без IMAGES=1 и APP_DATA=1 в командной строке образы и учебный проект остаются — и при них в окружении.
    env = env_for(base, FAKE_UNWRITTEN="acme: map-1", IMAGES="1", APP_DATA="1")
    code, out, left = make_tty(root, env, "uninstall", (("Введите «удалить»: ", "удалить\n"),))
    check(code == 0 and left == 0 and "acme: map-1" in out and "пропадут" in out and "rm -r" in out
          and "IMAGES=1" in out and "APP_DATA=1" in out, "make uninstall: код %d, %s" % (code, short(out)))
    downs = [c["args"] for c in calls(base) if "down" in c["args"]]
    check(len(downs) == 1 and downs[0][-3:] == ["down", "--volumes", "--remove-orphans"] and "compose.local.yml" in downs[0],
          "команда удаления стека: %r" % downs)
    check(not has_call(base, "image", "rm") and not has_call(base, "--images"), "make uninstall без IMAGES=1 удаляет образы")
    left_files = [f for f in (".env", SESSION, SESSION + ".lock") if os.path.exists(os.path.join(root, f))]
    check(not left_files and os.path.isfile(os.path.join(root, "Makefile")), "после удаления остались: %r" % left_files)
    check(os.path.isdir(os.path.join(root, "app-data", "projects")), "make uninstall без APP_DATA=1 удалил учебный проект")
    n += 5

    # IMAGES=1 — образы модели, кроме тех, что берёт другой контейнер; APP_DATA=1 — и учебный проект.
    local = os.path.join(REPO, "scripts", "local.sh")
    sample = subprocess.run(["bash", local, "sample-env"], check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
    fd = os.open(os.path.join(root, ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join("PROJECT_NAME=%s\n" % PROJECT if line.startswith("PROJECT_NAME=") else line + "\n"
                        for line in sample.splitlines()))
    session_files()
    env = env_for(base, FAKE_IMAGE_BUSY="postgres:17.9-alpine")
    code, out, left = make_tty(root, env, "uninstall IMAGES=1 APP_DATA=1", (("Введите «удалить»: ", "удалить\n"),))
    check(code == 0 and left == 0 and "другие установки" in out and "С APP_DATA=1 уходит" in out,
          "make uninstall IMAGES=1 APP_DATA=1: код %d, %s" % (code, short(out)))
    removed = [c["args"][2] for c in calls(base) if c["args"][:2] == ["image", "rm"]]
    check(sorted(removed) == sorted(IMAGES.split()), "образы к удалению: %r" % removed)
    check("Образы оставлены" in out and "postgres:17.9-alpine" in out, "занятый образ не назван оставленным: %s" % short(out))
    check(not os.path.exists(os.path.join(root, ".env")), ".env остался после make uninstall IMAGES=1")
    check(not os.path.exists(os.path.join(root, "app-data")), "make uninstall APP_DATA=1 оставил учебный проект")
    n += 5
    return n


def test_rebuild(base, port, stub):
    n = 0
    root = install(base, "rebuild", port)
    fork = os.path.join(base, "projects", "acme-strategy")
    os.makedirs(fork)
    projects = json.dumps([{"org": "acme", "name": "Acme", "strategy": fork},
                           {"org": "gone", "name": "Gone", "strategy": os.path.join(base, "projects", "gone")}])
    fake = dict(FAKE_PROJECTS=projects, FAKE_UNWRITTEN="acme: map-1", FAKE_LOGIN=LOGIN)
    answers = (("Введите «да»: ", "да\n"), ("[%s]: " % LOGIN, "\n"), ("Пароль (от 8 символов): ", PASSWORD + "\n"),
               ("Пароль ещё раз: ", PASSWORD + "\n"))

    state(base, {DB: {"id": 1, "mark": "seed-admin"}})
    env = env_for(base, **fake)
    code, out = make(root, env, "rebuild")
    check(code != 0 and "терминале" in out and not any("rename" in s for s in sql(base)),
          "make rebuild без терминала: код %d, %s" % (code, short(out)))
    env = env_for(base, **fake)
    code, out, _ = make_tty(root, env, "rebuild", (("Введите «да»: ", "нет\n"),))
    check(code != 0 and "отменено" in out and not has_call(base, "stop") and state(base) == {DB: {"id": 1, "mark": "seed-admin"}},
          "make rebuild, ответ «нет»: код %d, %s" % (code, short(out)))
    check("Acme (acme): " + fork in out and "папки нет" in out and "acme: map-1" in out,
          "план сборки без проектов или правок вне файлов: %s" % short(out))
    n += 3

    # Сбой загрузки карт: новая база уходит, прежняя возвращается из копии.
    stub.fail_load = True
    env = env_for(base, **fake)
    code, out, left = make_tty(root, env, "rebuild", answers)
    stub.fail_load = False
    check(code != 0 and left == 0 and "карты не загрузились" in out and "База прежняя" in out
          and state(base) == {DB: {"id": 1, "mark": "seed-admin"}},
          "make rebuild со сбоем загрузки: код %d, база %r, %s" % (code, state(base), short(out)))
    n += 1

    with open(os.path.join(root, SESSION), "w", encoding="utf-8") as f:
        f.write("{}\n")
    with stub.lock:
        del stub.log[:]
    env = env_for(base, **fake)
    code, out, left = make_tty(root, env, "rebuild", answers)
    check(code == 0 and left == 0 and "Готово: база собрана заново" in out and "acme: карт из файлов — 2" in out
          and "gone: папки нет" in out, "make rebuild: код %d, %s" % (code, short(out)))
    dbs = state(base)
    check(list(dbs) == [DB] and dbs[DB]["id"] != 1 and dbs[DB]["mark"] == "seed-admin",
          "после сборки базы: %r" % dbs)
    order = [s.split(" ")[0] + " " + s.split(" ")[1] for s in sql(base) if s.startswith(("alter", "create", "drop", "comment"))]
    check(order == ["alter database", "create database", "comment on", "drop database"] and "init.sql" in sql(base),
          "порядок шагов базы: %r" % order)
    # Встроенный проект заводит сам бэкенд, его подключение отвечает 409 PROJECT_BUILTIN: в план — только подключённые.
    check(any("from projects where origin = 'connected'" in s for s in sql(base)),
          "проекты для новой базы — не только подключённые: %r" % [s for s in sql(base) if "from projects" in s])
    seeds = [c for c in calls(base) if "backend-seed-admin" in c["args"]]
    check(len(seeds) == 1 and seeds[0]["seed"].get("SEED_ADMIN_EMAIL") == LOGIN
          and seeds[0]["seed"].get("SEED_ADMIN_PASSWORD") == PASSWORD, "seed-admin новой базы: %r" % [s["seed"].get("SEED_ADMIN_EMAIL") for s in seeds])
    with stub.lock:
        log = list(stub.log)
    paths = [e["path"] for e in log]
    check(paths == ["/api/auth/login", "/api/projects", "/api/projects/p-acme/load", "/api/auth/logout"],
          "запросы к API: %r" % paths)
    check(log[0]["login"] == {"email": LOGIN, "agent": "нет", "password_ok": True} and log[0]["origin"] is None
          and all(e["origin"] == "http://localhost:%d" % port for e in log[1:]) and log[1]["body"]["strategy"] == fork,
          "вход человека и Origin запросов: %r" % log)
    check(not os.path.exists(os.path.join(root, SESSION)), "файл входа агента прежней базы остался")
    check(all(PASSWORD not in " ".join(c["args"]) for c in calls(base)), "пароль — в аргументах docker")
    check(not os.path.exists(os.path.join(root, "projects.local.yml")) and
          all("compose.local.folder.yml" in c["args"] for c in calls(base) if "up" in c["args"]),
          "make rebuild сменил вид установки с папкой проектов")
    n += 9

    # Оборванная сборка: копия прежней базы есть, новая не отмечена — make rebuild сначала возвращает копию.
    state(base, {DB: {"id": 7, "mark": ""}, OLD: {"id": 1, "mark": "seed-admin"}})
    env = env_for(base, **fake)
    code, out, _ = make_tty(root, env, "rebuild", (("Введите «да»: ", "нет\n"),))
    check(code != 0 and "оборвалась" in out and state(base) == {DB: {"id": 1, "mark": "seed-admin"}},
          "make rebuild после оборванной сборки: код %d, база %r, %s" % (code, state(base), short(out)))
    n += 1
    return n


# make doctor: папка данных приложения app-data — человека, папка на запись, права не шире 0750.
def test_doctor(base, port):
    root = install(base, "doctor", port)
    for rel in ("scripts/tools/doctor.sh", "scripts/tools/validate-local.sh", "scripts/tools/bots-sources.sh",
                "scripts/preflight-dns.sh"):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), os.path.join(root, rel))
    projects = os.path.join(base, "doctor-projects")
    os.makedirs(projects)
    swap = {"LOCAL_PROJECTS_DIR": projects, "LOCAL_UID": "%d" % os.getuid(), "LOCAL_GID": "%d" % os.getgid()}
    path = os.path.join(root, ".env")
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join("%s=%s\n" % (line.split("=", 1)[0], swap[line.split("=", 1)[0]])
                        if line.split("=", 1)[0] in swap else line + "\n" for line in lines))
    data = os.path.join(root, "app-data")

    def local_install():
        _, out = make(root, env_for(base), "doctor")
        return " ".join(line for line in out.splitlines() if "local install" in line)

    line = local_install()
    check("FAIL" in line and "создаст make up" in line, "make doctor без app-data: %s" % line)
    os.mkdir(data)
    os.chmod(data, 0o750)
    line = local_install()
    check("PASS" in line, "make doctor с app-data 0750: %s" % line)
    os.chmod(data, 0o755)
    line = local_install()
    check("FAIL" in line and "шире 0750" in line, "make doctor с app-data 0755: %s" % line)
    os.rmdir(data)
    with open(data, "w", encoding="utf-8") as f:
        f.write("не папка\n")
    line = local_install()
    check("FAIL" in line and "не ваша папка" in line, "make doctor с app-data не папкой: %s" % line)
    return 4


def main():
    if pty is None:
        print("нет модуля pty: тест — для Linux и macOS")
        return 3
    for tool in ("make", "bash", "git"):
        if shutil.which(tool) is None:
            print("%s не установлен" % tool)
            return 3
    stub = Stub()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(stub))
    stub.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = tempfile.mkdtemp(prefix="verbs-test.")
    try:
        n = (test_update(base, stub.port) + test_uninstall(base, stub.port) + test_rebuild(base, stub.port, stub)
             + test_doctor(base, stub.port))
    except (Failed, subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, IndexError) as e:
        text = str(e) if isinstance(e, Failed) else "%s: %s" % (e.__class__.__name__, e)
        print(" ".join(text.split()))
        return 1
    finally:
        server.shutdown()
        shutil.rmtree(base, ignore_errors=True)
    print("проверок: %d — make update, make uninstall, make rebuild: отказы, порядок шагов, возврат прежней базы;"
          " папка app-data у make up, make uninstall и make doctor" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
