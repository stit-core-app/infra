#!/usr/bin/env python3
# Тест make password (scripts/local.sh password) для make validate. Копия установки — Makefile, скрипты,
# файлы модели и .env на образцовом env — во временной папке; вместо docker — подставная команда: пишет в
# журнал свои аргументы и SEED_ADMIN_* окружения, на psql отвечает отметкой базы, разовому
# backend-seed-admin — кодом из FAKE_SEED_RC. Человек отвечает в псевдотерминале. Живой Docker не нужен.
#
# Код: 0 — всё верно; 1 — проверка упала (что — в stdout); 3 — проверить нечем (причина — в stdout).
import json
import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

try:
    import pty
except ImportError:
    pty = None

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = ("Makefile", "scripts/local.sh", "scripts/preflight-env.sh", "scripts/account.sh", "scripts/tools/ssh.sh")
# Почта и имя git образцового env (scripts/local.sh sample-env).
EMAIL = "user@example.com"
NAME = "Имя Фамилия"
# Знаки, которые ломают шелл и аргументы команд, если пароль не держать в кавычках.
PASSWORD = 'pa$$ "w\\ord" пароль'
PROMPT = "Пароль (от 8 символов): "
AGAIN = "Пароль ещё раз: "

FAKE_DOCKER = '''import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a", encoding="utf-8") as f:
    seed = {k: v for k, v in os.environ.items() if k.startswith("SEED_ADMIN_")}
    f.write(json.dumps({"args": args, "seed": seed}) + "\\n")
if "psql" in args:
    if os.environ.get("FAKE_DB") == "down":
        sys.stderr.write("service postgres is not running\\n")
        sys.exit(1)
    print(os.environ.get("FAKE_MARK", "seed-admin"))
if "backend-seed-admin" in args:
    sys.exit(int(os.environ.get("FAKE_SEED_RC", "0")))
'''


class Failed(Exception):
    pass


def check(ok, text):
    if not ok:
        raise Failed(text)


def install(base):
    root = os.path.join(base, "install")
    local = os.path.join(REPO, "scripts", "local.sh")
    model = [f for f in subprocess.run(["bash", local, "files"], check=True, stdout=subprocess.PIPE)
             .stdout.decode("utf-8").split() if f != "-f"]
    for rel in SCRIPTS + tuple(model):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), os.path.join(root, rel))
    sample = subprocess.run(["bash", local, "sample-env"], check=True, stdout=subprocess.PIPE).stdout
    fd = os.open(os.path.join(root, ".env"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(sample)
    bindir = os.path.join(base, "bin")
    os.makedirs(bindir)
    with open(os.path.join(base, "fake-docker.py"), "w", encoding="utf-8") as f:
        f.write(FAKE_DOCKER)
    docker = os.path.join(bindir, "docker")
    with open(docker, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nexec %s -I %s "$@"\n' % (shlex.quote(sys.executable),
                                                    shlex.quote(os.path.join(base, "fake-docker.py"))))
    os.chmod(docker, 0o755)
    return root


# Переменные make снаружи (MAKEFLAGS make validate), SEED_ADMIN_* и FAKE_* в копию не идут.
def env_for(base, **fake):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("MAKE", "MFLAGS", "GNUMAKEFLAGS", "SEED_ADMIN_", "FAKE_"))}
    env["PATH"] = os.path.join(base, "bin") + os.pathsep + env.get("PATH", "")
    env["FAKE_DOCKER_LOG"] = os.path.join(base, "docker.log")
    env.update(fake)
    return env


def calls(base):
    with open(os.path.join(base, "docker.log"), encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def fresh_log(base):
    open(os.path.join(base, "docker.log"), "w").close()


def seeded(base):
    return [c for c in calls(base) if "backend-seed-admin" in c["args"]]


# make password в псевдотерминале: script — пары «текст на экране → ответ»; ответ уходит, когда текст
# появился после предыдущего ответа.
def make_tty(root, env, script=(), timeout=20):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(root)
            os.execvpe("make", ["make", "-s", "--no-print-directory", "password"], env)
        finally:
            os._exit(127)
    script = [(want.encode("utf-8"), answer.encode("utf-8")) for want, answer in script]
    out, seen, deadline = b"", 0, time.time() + timeout
    try:
        while True:
            if time.time() > deadline:
                os.kill(pid, signal.SIGKILL)
                raise Failed("make password не закончил за %d с: %s" % (timeout, out[-300:].decode("utf-8", "replace")))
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


def scenario(base):
    root = install(base)
    with open(os.path.join(root, ".env"), "rb") as f:
        env_file = f.read()
    n = 0

    fresh_log(base)
    p = subprocess.run(["make", "-s", "--no-print-directory", "password"], cwd=root, env=env_for(base),
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    err = p.stderr.decode("utf-8", "replace")
    check(p.returncode != 0 and "терминале" in err and not seeded(base)
          and not any("psql" in c["args"] for c in calls(base)),
          "make password без терминала: код %d, %s" % (p.returncode, err.strip()))
    n += 1

    for fake, text in (({"FAKE_DB": "down"}, "база не отвечает"), ({"FAKE_MARK": ""}, "учётной записи ещё нет")):
        fresh_log(base)
        code, out, _ = make_tty(root, env_for(base, **fake))
        check(code != 0 and text in out and "make up" in out and not seeded(base),
              "make password, %s: код %d, %s" % (text, code, out.strip()[-300:]))
        n += 1

    # Логин по умолчанию — почта git из .env; короткий и несовпавший пароль — переспрос.
    fresh_log(base)
    code, out, left = make_tty(root, env_for(base), (
        ("[%s]: " % EMAIL, "\n"),
        (PROMPT, "short\n"),
        (PROMPT, PASSWORD + "\n"),
        (AGAIN, "не тот пароль\n"),
        (PROMPT, PASSWORD + "\n"),
        (AGAIN, PASSWORD + "\n"),
    ))
    check(code == 0 and left == 0 and "Готово: пароль для %s задан заново" % EMAIL in out,
          "make password: код %d, вопросов без ответа %d, %s" % (code, left, out.strip()[-300:]))
    check("Короче 8 символов." in out and "Пароли не совпали." in out,
          "короткий или несовпавший пароль не переспрошен: %s" % out.strip()[-300:])
    check(PASSWORD not in out and "short" not in out and "не тот пароль" not in out, "пароль виден в терминале при вводе")
    runs = seeded(base)
    check(len(runs) == 1, "разовых backend-seed-admin — %d, а нужен один" % len(runs))
    args = runs[0]["args"]
    check(args[:3] == ["compose", "--env-file", ".env"] and "compose.local.yml" in args
          and args[-5:] == ["run", "--rm", "--no-deps", "-T", "backend-seed-admin"],
          "команда seed-admin: %r" % args)
    check(runs[0]["seed"] == {"SEED_ADMIN_EMAIL": EMAIL, "SEED_ADMIN_PASSWORD": PASSWORD, "SEED_ADMIN_NAME": NAME},
          "окружение seed-admin: логин %r, имя %r, пароль дошёл как есть: %s"
          % (runs[0]["seed"].get("SEED_ADMIN_EMAIL"), runs[0]["seed"].get("SEED_ADMIN_NAME"),
             runs[0]["seed"].get("SEED_ADMIN_PASSWORD") == PASSWORD))
    others = [c for c in calls(base) if "backend-seed-admin" not in c["args"]]
    check(all(not c["seed"] for c in others), "SEED_ADMIN_* ушли и другим командам docker")
    check(all(PASSWORD not in " ".join(c["args"]) for c in calls(base)), "пароль — в аргументах docker")
    n += 8

    for top, _, names in os.walk(root):
        for name in names:
            with open(os.path.join(top, name), "rb") as f:
                check(PASSWORD.encode("utf-8") not in f.read(), "пароль записан в файл %s" % name)
    with open(os.path.join(root, ".env"), "rb") as f:
        check(f.read() == env_file, ".env изменился")
    n += 2

    # Другой логин: бэкенд отказывает кодом 1 — make password говорит, что пароль не задан.
    fresh_log(base)
    code, out, left = make_tty(root, env_for(base, FAKE_SEED_RC="1"), (
        ("[%s]: " % EMAIL, "other@example.com\n"),
        (PROMPT, PASSWORD + "\n"),
        (AGAIN, PASSWORD + "\n"),
    ))
    runs = seeded(base)
    check(code != 0 and left == 0 and "пароль не задан" in out and "Готово" not in out
          and len(runs) == 1 and runs[0]["seed"].get("SEED_ADMIN_EMAIL") == "other@example.com",
          "отказ бэкенда: код %d, %s" % (code, out.strip()[-300:]))
    n += 1
    return n


FAKE_SSH = '''import json, os, sys
with open(os.environ["FAKE_SSH_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": sys.argv[1:], "tty": os.isatty(0)}) + "\\n")
'''


# Сервер: .env среды prod с профилем backend и тегом — make password заводит учётную запись разовым
# backend-seed-admin; HOST_ROLE без бэкенда и профиль без backend — отказ. Рабочая станция: .env нет —
# make password уходит на сервер через ssh -t, пароль локально не спрашивается.
def server_scenario(base):
    n = 0
    root = os.path.join(base, "server")
    model = ["docker-compose.yml"] + ["compose/" + f for f in sorted(os.listdir(os.path.join(REPO, "compose"))) if f.endswith(".yml")]
    for rel in SCRIPTS + tuple(model):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), os.path.join(root, rel))
    def env_file(role="all", profiles="postgres,backend"):
        with open(os.path.join(root, ".env"), "w", encoding="utf-8") as f:
            f.write("PROJECT_NAME=acme\nENV=prod\nDOMAIN=example.com\nHOST_ROLE=%s\nCOMPOSE_PROFILES=%s\n"
                    "BACKEND_TAG=v1.2.3\nPOSTGRES_USER=stit\nPOSTGRES_PASSWORD=pg\nPOSTGRES_DB=stit\n" % (role, profiles))
        os.chmod(os.path.join(root, ".env"), 0o600)
    answers = (("Логин (почта): ", EMAIL + "\n"), ("Имя (подпись правок): ", NAME + "\n"),
               (PROMPT, PASSWORD + "\n"), (AGAIN, PASSWORD + "\n"))
    env_file()
    fresh_log(base)
    p = subprocess.run(["make", "-s", "--no-print-directory", "password"], cwd=root, env=env_for(base),
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    check(p.returncode != 0 and "терминале" in p.stderr.decode("utf-8", "replace") and not seeded(base),
          "make password на сервере без терминала: код %d" % p.returncode)
    for role, profiles, text in (("db", "postgres,backend", "HOST_ROLE=db"), ("all", "postgres", "профиля backend")):
        env_file(role, profiles)
        fresh_log(base)
        code, out, _ = make_tty(root, env_for(base))
        check(code != 0 and text in out and not seeded(base), "make password, %s: код %d, %s" % (text, code, out.strip()[-200:]))
    n += 3
    env_file()
    fresh_log(base)
    code, out, left = make_tty(root, env_for(base), answers)
    runs = seeded(base)
    check(code == 0 and left == 0 and "Готово: учётная запись %s" % EMAIL in out and len(runs) == 1,
          "make password на сервере: код %d, вопросов без ответа %d, %s" % (code, left, out.strip()[-300:]))
    args = runs[0]["args"]
    check(args[:3] == ["compose", "--env-file", ".env"] and "compose/backend.yml" in args and "compose.local.yml" not in args
          and args[-7:] == ["--profile", "seed-admin", "run", "--rm", "--no-deps", "-T", "backend-seed-admin"],
          "команда seed-admin сервера: %r" % args)
    check(runs[0]["seed"] == {"SEED_ADMIN_EMAIL": EMAIL, "SEED_ADMIN_PASSWORD": PASSWORD, "SEED_ADMIN_NAME": NAME},
          "окружение seed-admin сервера: %r" % sorted(runs[0]["seed"]))
    check(PASSWORD not in out and all(PASSWORD not in " ".join(c["args"]) for c in calls(base)),
          "пароль на сервере виден в терминале или в аргументах docker")
    n += 4

    ws = os.path.join(base, "workstation")
    for rel in SCRIPTS:
        os.makedirs(os.path.dirname(os.path.join(ws, rel)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, rel), os.path.join(ws, rel))
    with open(os.path.join(ws, ".env.local"), "w", encoding="utf-8") as f:
        f.write("SSH_HOST=203.0.113.10\nSSH_USER=deploy\nPROJECT_NAME=acme\n")
    with open(os.path.join(base, "fake-ssh.py"), "w", encoding="utf-8") as f:
        f.write(FAKE_SSH)
    ssh = os.path.join(base, "bin", "ssh")
    with open(ssh, "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\nexec %s -I %s "$@"\n' % (shlex.quote(sys.executable), shlex.quote(os.path.join(base, "fake-ssh.py"))))
    os.chmod(ssh, 0o755)
    log = os.path.join(base, "ssh.log")
    open(log, "w").close()
    p = subprocess.run(["make", "-s", "--no-print-directory", "password"], cwd=ws, env=env_for(base, FAKE_SSH_LOG=log),
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    with open(log, encoding="utf-8") as f:
        check(p.returncode != 0 and not f.read().strip(), "make password с рабочей станции без терминала: код %d" % p.returncode)
    code, out, _ = make_tty(ws, env_for(base, FAKE_SSH_LOG=log))
    with open(log, encoding="utf-8") as f:
        sent = [json.loads(line) for line in f if line.strip()]
    check(code == 0 and len(sent) == 1 and sent[0]["tty"] and sent[0]["args"][0] == "-t"
          and sent[0]["args"][-2] == "deploy@203.0.113.10" and shlex.split(sent[0]["args"][-1]) == ["bash", "-lc", "cd /opt/acme-infra && make password"]
          and "Пароль" not in out, "make password с рабочей станции: код %d, ssh %r, %s" % (code, sent, out.strip()[-200:]))
    n += 2
    return n


def main():
    if pty is None:
        print("нет модуля pty: тест — для Linux и macOS")
        return 3
    for tool in ("make", "bash"):
        if shutil.which(tool) is None:
            print("%s не установлен" % tool)
            return 3
    base = tempfile.mkdtemp(prefix="password-test.")
    try:
        n = scenario(base) + server_scenario(base)
    except (Failed, subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError) as e:
        # Одной строкой: make validate показывает последнюю.
        text = str(e) if isinstance(e, Failed) else "%s: %s" % (e.__class__.__name__, e)
        print(" ".join(text.split()))
        return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("проверок: %d — вопросы в терминале, логин по умолчанию, пароль только окружением seed-admin, отказы; сервер и ssh -t" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
