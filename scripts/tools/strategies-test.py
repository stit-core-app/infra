#!/usr/bin/env python3
# Тест подключения стратегий (scripts/strategies.py: make strategies, strategy-add, strategy-remove, strategy-connect)
# и двух видов установки (scripts/local.sh) для make validate. Всё — во временной папке: своя домашняя папка (HOME)
# с выдуманными форками, копия установки с .env на образцовом env, подставной docker (пишет аргументы в журнал,
# отвечает на версии и psql) и подставной API на 127.0.0.1. Модель — настоящим docker compose config: он только
# разбирает файлы. Живой стек, настоящие папки компьютера и сеть не нужны.
#
# Код: 0 — всё верно; 1 — проверка упала (что — в stdout); 3 — проверить нечем (причина — в stdout).
import hashlib
import http.server
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = ("Makefile", "scripts/local.sh", "scripts/preflight-env.sh", "scripts/agent.py", "scripts/strategies.py",
           "compose.local.folder.yml", "scripts/tools/doctor.sh", "scripts/tools/validate-local.sh",
           "scripts/tools/bots-sources.sh", "scripts/preflight-dns.sh")
PROJECT = "strategies-test"
TOKEN = "s3cr3t-T0KEN"
SCHEMA = b'{"properties": {"xpm": {"const": 4}}}\n'
SCHEMA_PATH = ".claude/skills/xpm-deep-dive/schemas/map.schema.json"

FAKE_DOCKER = r'''import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\n")
if args[:1] == ["info"]:
    if "--format" in args:
        print("[name=seccomp,profile=builtin]")
    sys.exit(0)
if args[:1] == ["version"]:
    print("28.3.0")
    sys.exit(0)
if args[:3] == ["compose", "version", "--short"]:
    print("2.30.3")
    sys.exit(0)
if args[:2] == ["volume", "inspect"]:
    sys.exit(1)
if "psql" in args:
    print(os.environ.get("FAKE_MARK", ""))
    sys.exit(0)
if "cp" in args:
    sys.exit(1)
sys.exit(0)
'''

# Настоящий docker, но create_host_path в итоге compose config — как его пишет compose другой версии: одни
# пишут поле false и опускают true, другие — наоборот (validate-local.sh, host_path_probe).
FLIP_DOCKER = r'''import json, os, subprocess, sys
real = os.environ["FLIP_REAL_DOCKER"]
args = sys.argv[1:]
if args[:1] != ["compose"] or "config" not in args or "json" not in args:
    os.execv(real, [real] + args)
p = subprocess.run([real] + args, stdout=subprocess.PIPE)
if p.returncode != 0:
    sys.stdout.buffer.write(p.stdout)
    sys.exit(p.returncode)
model = json.loads(p.stdout)
for svc in (model.get("services") or {}).values():
    for vol in svc.get("volumes") or []:
        bind = vol.get("bind")
        if isinstance(bind, dict) and "create_host_path" in bind:
            del bind["create_host_path"]
        elif isinstance(bind, dict):
            bind["create_host_path"] = os.environ["FLIP_FALSE_SHOWN"] == "1"
json.dump(model, sys.stdout)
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
        self.projects = []
        self.visible = set()
        self.old_backend = False
        self.unavailable = False
        self.n = 0


def handler(stub):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def reply(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/problem+json" if status >= 400 else "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def problem(self, status, code, detail="подставной ответ", errors=None):
            body = {"title": "stub", "status": status, "code": code, "detail": detail}
            if errors:
                body["errors"] = errors
            self.reply(status, body)

        def do_GET(self):
            self.serve()

        do_POST = do_GET

        def serve(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.loads(raw.decode("utf-8")) if raw else None
            with stub.lock:
                stub.log.append({"method": self.command, "path": self.path, "body": body,
                                 "origin": self.headers.get("Origin"), "cookie": self.headers.get("Cookie")})
            if self.headers.get("Host") != "localhost:%d" % stub.port:
                return self.problem(404, "NOT_FOUND")
            if self.headers.get("Cookie") != "access_token=acc":
                return self.problem(401, "AUTH_ACCESS_EXPIRED")
            if self.command != "GET" and self.headers.get("Origin") != "http://localhost:%d" % stub.port:
                return self.problem(403, "ORIGIN_NOT_ALLOWED")
            if self.command == "GET" and self.path.startswith("/api/projects?"):
                return self.reply(200, {"data": stub.projects, "total": len(stub.projects), "page": 1, "size": 100})
            if self.command == "POST" and self.path == "/api/projects":
                if stub.old_backend and "description" in body:
                    return self.problem(422, "", "validation failed",
                                        [{"message": "unexpected property", "location": "body.description"}])
                if len(body.get("description", "")) > 160:
                    return self.problem(422, "PROJECT_INVALID_DESCRIPTION")
                if stub.unavailable:
                    return self.problem(503, "PROJECT_STRATEGY_UNAVAILABLE")
                if body.get("strategy") not in stub.visible:
                    return self.problem(422, "PROJECT_STRATEGY_NOT_FOUND")
                with stub.lock:
                    old = [p for p in stub.projects if p["org"] == body["org"]]
                    if old:
                        old[0]["strategy"] = body["strategy"]
                        project = old[0]
                    else:
                        stub.n += 1
                        project = {"id": "p%d" % stub.n, "org": body["org"], "name": body["name"], "origin": "connected",
                                   "strategy": body["strategy"]}
                        stub.projects.append(project)
                return self.reply(200, {"data": project})
            if self.command == "POST" and self.path.endswith("/load"):
                return self.reply(200, {"data": {"maps": [
                    {"map": "flow", "outcome": "loaded", "findings": [{"severity": "warning", "code": "W", "file": "",
                                                                      "message": "m"}]},
                    {"map": "old", "outcome": "in-base", "findings": []}]}})
            return self.problem(404, "NOT_FOUND")

    return Handler


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


# Форк стратегии: признак, карты, схема формата, git с origin и журналом HEAD (время последней работы).
def fork(path, maps=(), origin=None, when=None, schema=SCHEMA):
    os.makedirs(os.path.join(path, os.path.dirname(SCHEMA_PATH)), exist_ok=True)
    os.makedirs(os.path.join(path, "docs", "xpm"), exist_ok=True)
    with open(os.path.join(path, SCHEMA_PATH), "wb") as f:
        f.write(schema)
    for m in maps:
        write(os.path.join(path, "docs", "xpm", m, "map.yaml"), "map: %s\n" % m)
    if origin is not None or when is not None:
        git = os.path.join(path, ".git")
        os.makedirs(os.path.join(git, "logs"), exist_ok=True)
        write(os.path.join(git, "HEAD"), "ref: refs/heads/main\n")
        if origin:
            write(os.path.join(git, "config"), '[core]\n\tbare = false\n[remote "origin"]\n\turl = %s\n'
                                               '\tfetch = +refs/heads/*:refs/remotes/origin/*\n' % origin)
        if when:
            write(os.path.join(git, "logs", "HEAD"), "0000 1111 Имя <a@example.com> %d +0300\tcommit: правка\n" % when)
    return path


def clean_env(home, bindir, log, **extra):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("MAKE", "MFLAGS", "GNUMAKEFLAGS", "AGENT_", "STRATEGY_", "LOCAL_", "COMPOSE_"))
           and k not in ("M", "P", "BODY", "DIR", "DIRS", "ORG", "NAME", "DESC", "SWITCH", "FORMAT")}
    env.update(HOME=home, PATH=bindir + os.pathsep + env.get("PATH", ""), FAKE_DOCKER_LOG=log, FAKE_MARK="seed-admin")
    env.update(extra)
    return env


def make(root, env, *args):
    p = subprocess.run(["make", "-s", "--no-print-directory"] + list(args), cwd=root, env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def install(base, home, name, port, parent, mounts=None, env_file=True):
    root = os.path.join(home, name)
    local = os.path.join(REPO, "scripts", "local.sh")
    model = [f for f in subprocess.run(["bash", local, "files"], check=True, stdout=subprocess.PIPE)
             .stdout.decode("utf-8").split() if f not in ("-f", "projects.local.yml")]
    for rel in SCRIPTS + tuple(model):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), os.path.join(root, rel))
    shutil.copytree(os.path.join(REPO, "configs", "traefik", "local"), os.path.join(root, "configs", "traefik", "local"))
    if env_file:
        sample = subprocess.run(["bash", local, "sample-env"], check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
        swap = {"LOCAL_PORT": "%d" % port, "PROJECT_NAME": PROJECT, "LOCAL_PROJECTS_DIR": "'%s'" % parent,
                "LOCAL_UID": "%d" % os.getuid(), "LOCAL_GID": "%d" % os.getgid()}
        sample = "".join("%s=%s\n" % (line.split("=", 1)[0], swap[line.split("=", 1)[0]])
                         if line.split("=", 1)[0] in swap else line + "\n" for line in sample.splitlines())
        fd = os.open(os.path.join(root, ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(sample)
        write(os.path.join(root, ".agent-session"), json.dumps({"access_token": "acc", "refresh_token": "ref"}), 0o600)
        os.makedirs(os.path.join(root, "app-data"), mode=0o750)
    if mounts is not None:
        p = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "strategies.py"), "render"] + mounts,
                           check=True, stdout=subprocess.PIPE)
        with open(os.path.join(root, "projects.local.yml"), "wb") as f:
            f.write(p.stdout)
    return root


def mounts_of(root):
    probe = ("import importlib.util; s = importlib.util.spec_from_file_location('agent', %r); m = "
             "importlib.util.module_from_spec(s); s.loader.exec_module(m); import json; print(json.dumps(m.read_mounts()))"
             % os.path.join(root, "scripts", "agent.py"))
    p = subprocess.run([sys.executable, "-I", "-c", probe], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
    return json.loads(p.stdout.decode("utf-8"))


# Bind с create_host_path: false в итоге compose config этого docker — проба, как в validate-local.sh.
def host_path_false(docker):
    probe = ("services:\n  probe:\n    image: scratch\n    volumes:\n      - type: bind\n        source: /\n"
             "        target: /probe\n        bind:\n          create_host_path: false\n")
    p = subprocess.run([docker, "compose", "--env-file", os.devnull, "--project-name", "host-path-probe", "-f", "-",
                        "config", "--format", "json"], input=probe.encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=60, check=True)
    return json.loads(p.stdout.decode("utf-8"))["services"]["probe"]["volumes"][0]["bind"]


# Модель установки настоящим docker compose config: только разбор файлов, ни контейнеров, ни демона. У bind —
# источник, цель, только чтение и создаст ли Docker папку сам: нет, если bind записан, как в пробе.
def model(root, docker):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "LOCAL_"))}
    env["PATH"] = os.path.dirname(docker) + os.pathsep + env.get("PATH", "")
    p = subprocess.run(["bash", os.path.join(root, "scripts", "local.sh"), "config", ".env"], cwd=root, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    check(p.returncode == 0, "модель установки не собралась: %s" % p.stderr.decode("utf-8", "replace")[-300:])
    backend = json.loads(p.stdout.decode("utf-8"))["services"]["backend"]
    false = host_path_false(docker).get("create_host_path")
    binds = sorted((v["source"], v["target"], bool(v.get("read_only")),
                    not (isinstance(v.get("bind"), dict) and v["bind"].get("create_host_path") is false))
                   for v in backend.get("volumes") or [] if v.get("type") == "bind" and v["target"] != "/app-data")
    return backend["environment"].get("PROJECTS_DIR"), binds


def compose_calls(log):
    with open(log, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def scenario(base, stub, docker):
    home = os.path.join(base, "home")
    projects = os.path.join(home, "projects")
    gitdir = os.path.join(home, "git")
    bindir = os.path.join(base, "bin")
    log = os.path.join(base, "docker.log")
    os.makedirs(bindir)
    write(os.path.join(base, "fake-docker.py"), FAKE_DOCKER)
    write(os.path.join(bindir, "docker"), '#!/bin/sh\nexec %s -I %s "$@"\n'
          % (shlex.quote(sys.executable), shlex.quote(os.path.join(base, "fake-docker.py"))), 0o755)
    write(os.path.join(home, ".gitconfig"), "[user]\n\tname = Имя Фамилия\n\temail = owner@example.com\n")
    n = 0

    # Выдуманные форки: рабочий и клон одной организации, без origin, без карт, глубже трёх уровней, скрытый, шаблон
    # и его рабочее дерево, стратегия приложения, источник переноса, другой формат.
    acme = fork(os.path.join(projects, "acme", "strategy"), ("flow", "old"),
                "https://user:%s@git.example.com/acme/strategy.git" % TOKEN, when=2000000000)
    clone = fork(os.path.join(projects, "acme-copy"), ("flow",), "git@git.example.com:acme/strategy.git", when=1900000000)
    beta = fork(os.path.join(projects, "beta-strategy"), ("one",))
    empty = fork(os.path.join(projects, "gamma", "strategy"), (), "ssh://git@git.example.com:2222/gamma/strategy.git", when=1)
    fork(os.path.join(projects, "deep", "a", "b", "c", "strategy"), ("x",), "https://git.example.com/deep/strategy")
    third = fork(os.path.join(projects, "x", "y", "z"), ("z",), "https://git.example.com/zeta/strategy")
    kappa = fork(os.path.join(projects, "kappa"), ("k",), "https://git.example.com/kappa/strategy.git?private_token=" + TOKEN)
    lam = fork(os.path.join(projects, "lambda"), ("l",), "oauth2:%s@git.example.com:lambda/strategy.git" % TOKEN)
    fork(os.path.join(projects, ".hidden", "strategy"), ("h",), "https://git.example.com/hidden/strategy")
    os.symlink(acme, os.path.join(projects, "link"))
    template = fork(os.path.join(gitdir, "business-strategy-template"), (),
                    "https://git.example.com/stit-core/business-strategy-template.git", when=5)
    os.makedirs(os.path.join(template, ".git", "worktrees", "pilot"))
    write(os.path.join(template, ".git", "worktrees", "pilot", "commondir"), "../..\n")
    pilot = fork(os.path.join(gitdir, "pilot"), ("p",))
    write(os.path.join(pilot, ".git"), "gitdir: %s\n" % os.path.join(template, ".git", "worktrees", "pilot"))
    app = fork(os.path.join(gitdir, "stit-core-app", "strategy"), ("kak-rabotat",),
               "https://git.example.com/stit-core-app/strategy.git", when=7)
    moved = fork(os.path.join(gitdir, "lswot-app", "strategy"), ("s",), "https://git.example.com/lswot-app/strategy", when=7)
    oldfmt = fork(os.path.join(gitdir, "omega", "strategy"), ("o",), "https://git.example.com/omega/strategy",
                  when=7, schema=b'{"properties": {"xpm": {"const": 3}}}\n')
    manifest = os.path.join(base, "manifest.json")
    write(manifest, json.dumps({"tag": "v9.9.9", "formats": {"xpm": {"version": 4, "schema": SCHEMA_PATH, "sha256": {
        "v9.9.9": hashlib.sha256(SCHEMA).hexdigest()}}}}))

    # Установка со стратегиями по одной: общая папка — домашняя, клон подключён в приложении.
    root = install(base, home, "stit-app", stub.port, home, mounts=[clone])
    env = clean_env(home, bindir, log)
    check(shutil.which("docker", path=env["PATH"]) == os.path.join(bindir, "docker"), "docker теста — не подставной")
    stub.projects = [{"id": "b1", "org": "stit-core", "name": "stit-core", "origin": "builtin", "strategy": ""},
                     {"id": "p0", "org": "acme", "name": "Acme", "origin": "connected", "strategy": clone}]
    p = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "strategies.py"), "find",
                        "~/projects ~/git", "--manifest=" + manifest, "--json"], cwd=root, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    out, err = p.stdout.decode("utf-8"), p.stderr.decode("utf-8")
    check(p.returncode == 0, "поиск: код %d, %s" % (p.returncode, err.strip()))
    check(TOKEN not in out + err and "git.example.com" not in out + err, "адрес origin попал в вывод поиска")
    rows = {r["path"]: r for r in json.loads(out)["rows"]}
    check(sorted(rows) == sorted([acme, clone, beta, empty, third, kappa, lam, template, pilot, app, moved, oldfmt]),
          "найдены не те форки: %r" % sorted(rows))
    check((rows[kappa]["org"], rows[kappa]["repo"], rows[lam]["org"], rows[lam]["repo"]) ==
          ("kappa", "strategy", "lambda", "strategy"), "организация из адреса с токеном: %r %r" % (rows[kappa], rows[lam]))
    expect = {acme: ("переезд", "acme"), clone: ("не подключаю", "клон"), beta: ("подключить", ""),
              kappa: ("подключить", ""), lam: ("подключить", ""),
              empty: ("не подключаю", "карт нет"), third: ("подключить", ""), template: ("не подключаю", "шаблон"),
              pilot: ("не подключаю", "рабочее дерево шаблона"), app: ("не подключаю", "самого приложения"),
              moved: ("не подключаю", "источник переноса"), oldfmt: ("не подключаю", "формат не тот")}
    for path, (decision, reason) in expect.items():
        r = rows[path]
        check(r["decision"] == decision and reason in r["reason"], "%s: %s — %s, а нужно %s — %s"
              % (path, r["decision"], r["reason"], decision, reason))
    check(rows[acme]["org"] == "acme" and rows[acme]["org_from"] == "origin" and rows[acme]["maps"] == 2,
          "рабочий форк: %r" % rows[acme])
    check(rows[clone]["instead"] == acme and rows[acme]["instead"] == clone, "клон и рабочий форк не связаны")
    check(rows[beta]["org"] == "beta-strategy" and rows[beta]["org_from"] == "папка" and
          rows[third]["format"] == "совместим" and "формат xpm — 3" in rows[oldfmt]["reason"],
          "организация без origin и формат: %r %r" % (rows[beta], rows[oldfmt]))
    n += 7

    rc, out, err = make(root, env, "strategies", "DIRS=~/projects")
    check(rc == 0 and "Переезд" in out and "проверит подключение" in out and TOKEN not in out + err,
          "make strategies DIRS=: код %d, %s %s" % (rc, out, err))
    check(any("cp" in c for c in compose_calls(log)), "make strategies не спросил опись утилиты у бэкенда")
    rc, out, err = make(root, env, "strategies")
    check(rc == 0 and clone in out and "на месте" in out and "acme «Acme»" in out, "make strategies: %s %s" % (out, err))
    n += 3

    # Список монтирования: добавить, повтор, отказы, убрать.
    rc, out, err = make(root, env, "strategy-add", "DIR=~/projects/acme/strategy")
    check(rc == 0 and mounts_of(root) == sorted([acme, clone]), "make strategy-add: код %d, %s %s" % (rc, out, err))
    rc, out, err = make(root, env, "strategy-add", "DIR=" + acme)
    check(rc == 0 and "Уже в списке" in out, "повторный make strategy-add: %s %s" % (out, err))
    inner = fork(os.path.join(acme, "sub"), ("q",))
    dollar = fork(os.path.join(projects, "cost$x"), ("q",))
    inside_install = fork(os.path.join(root, "inner"), ("q",))
    for target, text in ((projects, "не форк"), (inner, "вложены"), (dollar, "«$»"), (inside_install, "папка установки"),
                         (os.path.join(projects, "link"), "ссылка"), (os.path.join(projects, "nope"), "нет такой папки")):
        rc, out, err = make(root, env, "strategy-add", "DIR=" + target)
        check(rc != 0 and text in err and mounts_of(root) == sorted([acme, clone]),
              "make strategy-add %s: код %d, %s" % (target, rc, err.strip()))
        n += 1
    os.chmod(beta, 0o555)
    rc, out, err = make(root, env, "strategy-add", "DIR=" + beta)
    os.chmod(beta, 0o755)
    check(rc != 0 and "нет прав" in err, "форк без записи: код %d, %s" % (rc, err.strip()))
    rc, out, err = make(root, env, "strategy-remove", "DIR=" + beta)
    check(rc == 0 and "нечего" in out, "make strategy-remove не из списка: %s %s" % (out, err))
    n += 4

    # Модель: каждая стратегия — по тому же пути и на запись, PROJECTS_DIR — общая папка; правила установки.
    projects_dir, binds = model(root, docker)
    check(projects_dir == home and binds == sorted((f, f, False, False) for f in (acme, clone)),
          "модель стратегий по одной: %r %r" % (projects_dir, binds))
    # Имя проекта у копии своё — правила имён здесь не в счёт, в счёт папки.
    p = subprocess.run(["bash", os.path.join(root, "scripts", "tools", "validate-local.sh"), ".env"], cwd=root,
                       env=dict(clean_env(home, os.path.dirname(docker), log)), stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=60)
    text = p.stdout.decode("utf-8", "replace")
    bad = [x for x in text.splitlines() if "стратег" in x or "PROJECTS_DIR" in x or "папк" in x or "прервалась" in x]
    check(p.returncode in (0, 1, 3) and not bad, "правила установки со стратегиями: %s" % text)
    # Запись create_host_path: false в итоге compose config — как у compose другой версии: проба её видит,
    # модель и правила установки — те же.
    flip = os.path.join(base, "flip")
    write(os.path.join(base, "flip-docker.py"), FLIP_DOCKER)
    write(os.path.join(flip, "docker"), '#!/bin/sh\nexec %s -I %s "$@"\n'
          % (shlex.quote(sys.executable), shlex.quote(os.path.join(base, "flip-docker.py"))), 0o755)
    shown = "create_host_path" in host_path_false(docker)
    os.environ.update(FLIP_REAL_DOCKER=docker, FLIP_FALSE_SHOWN="1" if shown else "")
    check(("create_host_path" in host_path_false(os.path.join(flip, "docker"))) != shown,
          "подставной docker пишет create_host_path: false так же, как настоящий")
    flipped = model(root, os.path.join(flip, "docker"))
    check(flipped == (projects_dir, binds),
          "модель стратегий по одной, другая запись create_host_path: %r" % (flipped,))
    q = subprocess.run(["bash", os.path.join(root, "scripts", "tools", "validate-local.sh"), ".env"], cwd=root,
                       env=dict(clean_env(home, flip, log)), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=60)
    out = q.stdout.decode("utf-8", "replace")
    bad = [x for x in out.splitlines() if "стратег" in x or "PROJECTS_DIR" in x or "папк" in x or "прервалась" in x]
    check(q.returncode == p.returncode and not bad, "правила установки, другая запись create_host_path: %s" % out)
    n += 3
    # Список не той формы: стратегия вне общей папки, вложенная, домашняя; без стратегий — PROJECTS_DIR задан.
    if p.returncode != 3:
        none = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "strategies.py"), "render"],
                              check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
        # Общая папка над домашней: домашняя внутри неё, но целиком её не монтируют.
        with open(os.path.join(root, ".env"), encoding="utf-8") as f:
            write(os.path.join(root, "above.env"), f.read().replace("LOCAL_PROJECTS_DIR='%s'" % home,
                                                                    "LOCAL_PROJECTS_DIR='%s'" % base))
        for env_name, forks, text in ((".env", [os.path.join(base, "elsewhere")], "вне PROJECTS_DIR"),
                                      (".env", [acme, inner], "вложена"), ("above.env", [home], "домашняя папка"),
                                      (".env", None, "PROJECTS_DIR задан")):
            sample = os.path.join(base, "sample.yml")
            if forks is None:
                body = none.replace('PROJECTS_DIR: ""', "PROJECTS_DIR: ${LOCAL_PROJECTS_DIR}")
            else:
                body = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "strategies.py"), "render"]
                                      + forks, check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
            write(sample, body)
            p = subprocess.run(["bash", os.path.join(root, "scripts", "tools", "validate-local.sh"), env_name, sample],
                               cwd=root, env=dict(clean_env(home, os.path.dirname(docker), log)), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=60)
            out = p.stdout.decode("utf-8", "replace")
            check(p.returncode == 1 and text in out, "правила установки, список %r: код %d, %s" % (forks, p.returncode, out))
            n += 1
        # Стратегия без create_host_path: false — Docker создал бы её папку сам, от root: при любой записи поля.
        body = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "strategies.py"), "render", acme],
                              check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
        write(sample, body.replace("        bind:\n          create_host_path: false\n", ""))
        for path in (os.path.dirname(docker), flip):
            q = subprocess.run(["bash", os.path.join(root, "scripts", "tools", "validate-local.sh"), ".env", sample],
                               cwd=root, env=dict(clean_env(home, path, log)), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=60)
            out = q.stdout.decode("utf-8", "replace")
            check(q.returncode == 1 and "стратегию %s Docker создаст сам" % acme in out,
                  "правила установки, стратегия без create_host_path: код %d, %s" % (q.returncode, out))
            n += 1
    n += 2

    # Подключение входом агента: описание, переезд с клона, старый бэкенд без description, отказы.
    stub.visible = {acme, clone, beta}
    rc, out, err = make(root, env, "strategy-connect", "DIR=" + acme, "ORG=acme", "NAME=Acme $x `y`",
                        "DESC=Студия: карты процессов")
    post = [e for e in stub.log if e["method"] == "POST" and e["path"] == "/api/projects"][-1]
    check(rc == 0 and "переехал" in out and "загружено из файлов — 1" in out and "уже были в базе — 1" in out,
          "make strategy-connect: код %d, %s %s" % (rc, out, err))
    check(post["body"] == {"org": "acme", "name": "Acme $x `y`", "strategy": acme, "description": "Студия: карты процессов"}
          and post["origin"] == "http://localhost:%d" % stub.port, "тело подключения: %r" % post)
    stub.old_backend = True
    rc, out, err = make(root, env, "strategy-connect", "DIR=" + clone, "ORG=acme", "NAME=Acme", "DESC=Описание")
    stub.old_backend = False
    bodies = [e["body"] for e in stub.log if e["method"] == "POST" and e["path"] == "/api/projects"][-2:]
    check(rc == 0 and "описание не сохранено" in out and "description" in bodies[0] and "description" not in bodies[1],
          "подключение к бэкенду без description: код %d, %s %s %r" % (rc, out, err, bodies))
    before = len(stub.log)
    for args, text in ((["DIR=" + beta, "ORG=beta", "NAME=Beta"], "нет в списке монтирования"),
                       (["DIR=" + acme, "ORG=Acme!", "NAME=Acme"], "ORG="),
                       (["DIR=" + acme, "ORG=acme", "NAME=Acme", "DESC=" + "д" * 161], "до 160"),
                       (["DIR=" + acme, "ORG=acme", "NAME="], "NAME=")):
        rc, out, err = make(root, env, "strategy-connect", *args)
        check(rc != 0 and text in err and len(stub.log) == before, "отказ подключения %r: код %d, %s" % (args, rc, err))
        n += 1
    stub.unavailable = True
    rc, out, err = make(root, env, "strategy-connect", "DIR=" + acme, "ORG=acme", "NAME=Acme")
    stub.unavailable = False
    check(rc != 0 and "PROJECT_STRATEGY_UNAVAILABLE" in err and "make up" in err, "ответ 503: код %d, %s" % (rc, err))
    os.unlink(os.path.join(root, ".agent-session"))
    rc, out, err = make(root, env, "strategy-connect", "DIR=" + acme, "ORG=acme", "NAME=Acme")
    check(rc != 0 and "make agent-login" in err, "подключение без входа агента: код %d, %s" % (rc, err))
    n += 4

    # make up со стратегиями по одной: папки нет — отказ до compose; make doctor — запись в стратегии.
    rc, out, err = make(root, env, "strategy-remove", "DIR=" + clone)
    check(rc == 0 and mounts_of(root) == [acme], "make strategy-remove: код %d, %s %s" % (rc, out, err))
    open(log, "w").close()
    rc, out, err = make(root, env, "up")
    check(rc == 0 and any(c[-6:] == ["up", "-d", "--remove-orphans", "--wait", "--wait-timeout", "180"]
                          and "projects.local.yml" in c for c in compose_calls(log)),
          "make up со стратегиями: код %d, %s %s" % (rc, out, err))
    gone = fork(os.path.join(projects, "gone"), ("g",))
    rc, out, err = make(root, env, "strategy-add", "DIR=" + gone)
    shutil.rmtree(gone)
    open(log, "w").close()
    rc, out, err = make(root, env, "up")
    check(rc != 0 and "нет на месте" in err and not any("up" in c for c in compose_calls(log)),
          "make up без папки стратегии: код %d, %s" % (rc, err))
    rc, out, err = make(root, env, "doctor")
    line = " ".join(x for x in out.splitlines() if "local install" in x)
    check("FAIL" in line and "нет на месте" in line, "make doctor без папки стратегии: %s" % line)
    make(root, env, "strategy-remove", "DIR=" + gone)
    os.chmod(acme, 0o555)
    rc, out, err = make(root, env, "doctor")
    os.chmod(acme, 0o755)
    line = " ".join(x for x in out.splitlines() if "local install" in x)
    check("FAIL" in line and "нельзя писать" in line, "make doctor со стратегией без записи: %s" % line)
    rc, out, err = make(root, env, "doctor")
    line = " ".join(x for x in out.splitlines() if "local install" in x)
    check("PASS" in line, "make doctor со стратегиями на месте: %s" % line)
    n += 5

    # Файл входа агента: установка внутри подключённой стратегии — отказ, внутри общей папки — можно.
    rc, out, err = make(root, env, "agent-login")
    check(rc != 0 and "терминал" in err, "вход агента из установки в общей папке: код %d, %s" % (rc, err.strip()))
    host = fork(os.path.join(projects, "host"), ("h",))
    nested = install(base, host, "app", stub.port, home, mounts=[host])
    rc, out, err = make(nested, env, "agent-login")
    check(rc != 0 and "видит приложение" in err, "вход агента из установки внутри стратегии: код %d, %s" % (rc, err))
    n += 2

    # make rebuild со стратегиями по одной: проект, чей форк не в списке, в новой базе не подключится.
    plan = json.dumps([{"org": "acme", "name": "Acme", "strategy": acme}, {"org": "beta", "name": "Beta", "strategy": beta}])
    p = subprocess.run([sys.executable, "-I", os.path.join(root, "scripts", "agent.py"), "rebuild-plan"],
                       input=plan.encode("utf-8"), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    out = p.stdout.decode("utf-8", "replace")
    check(p.returncode == 0 and "%s\n" % acme in out and "%s — форк не в списке" % beta in out,
          "make rebuild со стратегиями по одной: код %d, %s" % (p.returncode, out))
    n += 1

    # Установка с одной папкой проектов: strategy-add без SWITCH=1 — отказ, файл не появляется; с SWITCH=1 — список.
    folder = os.path.join(home, "work")
    os.makedirs(folder)
    inside = fork(os.path.join(folder, "delta", "strategy"), ("d",))
    legacy = install(base, home, "legacy", stub.port, folder)
    rc, out, err = make(legacy, env, "strategy-add", "DIR=" + inside)
    check(rc != 0 and "SWITCH=1" in err and not os.path.exists(os.path.join(legacy, "projects.local.yml")),
          "strategy-add у установки с папкой проектов: код %d, %s" % (rc, err))
    rc, out, err = make(legacy, env, "strategy-remove", "DIR=" + inside)
    check(rc != 0 and "целиком" in err, "strategy-remove у установки с папкой проектов: код %d, %s" % (rc, err))
    p = subprocess.run([sys.executable, "-I", os.path.join(legacy, "scripts", "strategies.py"), "find", "~/projects ~/work",
                        "--json"], cwd=legacy, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    rows = {r["path"]: r for r in json.loads(p.stdout.decode("utf-8"))["rows"]}
    check(p.returncode == 0 and "вне общей папки" in rows[kappa]["reason"] and not rows[kappa]["visible"]
          and rows[inside]["visible"] and rows[inside]["decision"] == "подключить" and not rows[inside]["reason"],
          "поиск у установки с папкой проектов: %r %r" % (rows.get(kappa), rows.get(inside)))
    projects_dir, binds = model(legacy, docker)
    check(projects_dir == folder and binds == [(folder, folder, False, False)],
          "модель с папкой проектов: %r %r" % (projects_dir, binds))
    open(log, "w").close()
    rc, out, err = make(legacy, env, "up")
    check(rc == 0 and not os.path.exists(os.path.join(legacy, "projects.local.yml")) and
          any("compose.local.folder.yml" in c and "up" in c for c in compose_calls(log)),
          "make up установки с папкой проектов: код %d, %s %s" % (rc, out, err))
    projects_dir2, binds2 = model(legacy, docker)
    check((projects_dir2, binds2) == (projects_dir, binds), "make up сменил монтирование папки проектов")
    rc, out, err = make(legacy, env, "strategy-add", "DIR=" + inside, "SWITCH=1")
    check(rc == 0 and mounts_of(legacy) == [inside], "strategy-add SWITCH=1: код %d, %s %s" % (rc, out, err))
    projects_dir, binds = model(legacy, docker)
    check(projects_dir == folder and binds == [(inside, inside, False, False)], "модель после SWITCH=1: %r" % binds)
    with open(os.path.join(legacy, ".env"), encoding="utf-8") as f:
        text = f.read()
    with open(os.path.join(legacy, ".env"), "w", encoding="utf-8") as f:
        f.write(text.replace("LOCAL_PROJECTS_DIR='%s'" % folder, "LOCAL_PROJECTS_DIR='%s'" % home))
    os.unlink(os.path.join(legacy, "projects.local.yml"))
    open(log, "w").close()
    rc, out, err = make(legacy, env, "up")
    check(rc != 0 and "домашняя" in err and not any("up" in c for c in compose_calls(log)),
          "make up с папкой проектов — домашней: код %d, %s" % (rc, err))
    n += 9

    # Первый make up новой установки: без вопроса о папке, общая папка — домашняя, пустой список стратегий.
    port = free_port()
    fresh = install(base, home, "fresh", port, home, env_file=False)
    rc, out, err = make(fresh, clean_env(home, bindir, log, FAKE_MARK="", LOCAL_PORT=str(port)), "up")
    with open(os.path.join(fresh, ".env"), encoding="utf-8") as f:
        text = f.read()
    empty_list = subprocess.run([sys.executable, "-I", os.path.join(fresh, "scripts", "strategies.py"), "render"],
                                check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")
    with open(os.path.join(fresh, "projects.local.yml"), encoding="utf-8") as f:
        check(rc == 0 and f.read() == empty_list, "первый make up: код %d, %s %s" % (rc, out, err))
    check("LOCAL_PROJECTS_DIR=%s\n" % home in text, "общая папка новой установки — не домашняя")
    projects_dir, binds = model(fresh, docker)
    check(projects_dir == "" and binds == [], "модель новой установки без стратегий: %r %r" % (projects_dir, binds))
    n += 3
    return n


def main():
    for tool in ("make", "bash"):
        if shutil.which(tool) is None:
            print("%s не установлен" % tool)
            return 3
    docker = shutil.which("docker")
    if docker is None or subprocess.run([docker, "compose", "version"], stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL).returncode != 0:
        print("нет docker compose: модель установки не собрать")
        return 3
    stub = Stub()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler(stub))
    server.daemon_threads = True
    stub.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = tempfile.mkdtemp(prefix="strategies-test.")
    try:
        n = scenario(base, stub, docker)
    except (Failed, subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, IndexError) as e:
        text = str(e) if isinstance(e, Failed) else "%s: %s" % (e.__class__.__name__, e)
        print(" ".join(text.split()))
        return 1
    finally:
        server.shutdown()
        server.server_close()
        for path, dirs, _ in os.walk(base):
            for d in dirs:
                try:
                    os.chmod(os.path.join(path, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(base, ignore_errors=True)
    print("проверок: %d — поиск форков и причины «не подключаю», origin без адреса в выводе, список монтирования, "
          "подключение и переезд на подставном API, make up и make doctor в обоих видах, первый make up" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
