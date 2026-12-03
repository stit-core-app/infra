#!/usr/bin/env python3
# Подключить стратегии — скилл connect-strategies локальной установки: поиск форков стратегии в папках, которые
# назвал человек, список монтирования установки (projects.local.yml) и подключение проекта входом агента.
#
#   find <папка>…   make strategies DIRS='…': форки на глубину до трёх уровней от каждой папки — список до
#                   подключения: организация, имя, карт, формат, где лежит и что с ним делать; --json — для агента
#   list            make strategies: вид установки, смонтированные форки и подключённые проекты
#   add <форк>      make strategy-add DIR=: форк — в список монтирования, на запись и по тому же пути; новый
#                   список действует после make up. Установку с одной папкой проектов переводит на список только
#                   add --switch (SWITCH=1)
#   remove <форк>   make strategy-remove DIR=: форк — из списка; папку форка команда не трогает
#   connect <форк> <организация> <имя> [<описание>]
#                   make strategy-connect: connectProject, затем loadProject входом агента; та же организация с
#                   новым путём — переезд проекта
#   render [<форк>…]  список монтирования для этих форков в stdout — образцы make validate
#
# Признак форка — папки .claude/skills/xpm-deep-dive и docs, имя папки не важно. Организацию форк получает из
# адреса origin в .git/config; адрес команда не печатает и не пишет никуда: в нём бывают логин и токен. Git не
# запускается, в форки команда не пишет: коммитят и пушат человек или его агент.
#
# Коды: 0 — готово; 1 — отказ приложения или папки (причина — строкой ERR в stderr); 2 — не та команда,
# установка или аргумент; 3 — нужен вход человека: make agent-login. Python 3.8+ без сторонних пакетов.
import hashlib
import importlib.util
import json
import os
import re
import shlex
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(ROOT, ".env")
MOUNTS = os.path.join(ROOT, "projects.local.yml")
DEPTH = 3
# Организация самого приложения: её стратегия держит встроенные проекты, их не подключают.
APP_ORG = "stit-core-app"
TEMPLATE_REPO = "business-strategy-template"
# Прежние приложения методов: их стратегии переносятся в стратегию приложения, до переноса их не подключают.
MOVED_ORGS = ("xpm-app", "sim-app", "hypothesis-map-app", "lswot-app")
ORG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MAX_ORG, MAX_NAME, MAX_DESCRIPTION = 64, 200, 160
SKIP = ("node_modules", "__pycache__", "venv")
MAX_SCHEMA = 1 << 20


def agent():
    spec = importlib.util.spec_from_file_location("agent", os.path.join(ROOT, "scripts", "agent.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


A = agent()
Stop = A.Stop


def say(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


# --- установка и список монтирования -------------------------------------------------------------------------------

def local_env():
    env = A.env_values(ENV_FILE)
    if env is None:
        raise Stop(2, "установки в этой папке нет: нет .env. Поставить — make up.")
    if env.get("ENV") != "local":
        raise Stop(2, "стратегии подключают к локальной установке, а в этой папке .env серверной среды (ENV=%s)."
                      % env.get("ENV", ""))
    parent = env.get("LOCAL_PROJECTS_DIR", "")
    if not parent.startswith("/"):
        raise Stop(2, "LOCAL_PROJECTS_DIR в .env — не полный путь: поправьте .env и запустите make up.")
    return env, os.path.normpath(parent)


def full(path):
    return os.path.normpath(os.path.abspath(os.path.expanduser(path)))


# Путь ложится в список монтирования строкой YAML в кавычках и в compose: знаки, которые меняют смысл строки или
# подставляют переменную, — отказ.
def path_problem(path):
    if re.search(r'["\\$\x00-\x1f\x7f]', path):
        return "в пути есть кавычка, «\\», «$» или управляющий знак — такой путь не смонтировать"
    return ""


def render(forks):
    head = ("# Стратегии, подключённые к приложению: бэкенд видит каждую своей папкой — по тому же пути и на запись,\n"
            "# а остальное в папке проектов (LOCAL_PROJECTS_DIR) ему не видно. Файл ведут make strategy-add и\n"
            "# make strategy-remove (скилл connect-strategies), новый список действует после make up.\n"
            "services:\n  backend:\n    environment:\n")
    if not forks:
        return head + ("      # Подключённых стратегий нет: у бэкенда нет папки проектов, подключение отвечает 503.\n"
                       "      PROJECTS_DIR: \"\"\n")
    body = "      PROJECTS_DIR: ${LOCAL_PROJECTS_DIR}\n    volumes:\n"
    for fork in forks:
        quoted = json.dumps(fork, ensure_ascii=False)
        body += ("      - type: bind\n        source: %s\n        target: %s\n        bind:\n"
                 "          create_host_path: false\n" % (quoted, quoted))
    return head + body


# Список монтирования: None — файла нет, установка видит папку проектов целиком (compose.local.folder.yml).
read_mounts = A.read_mounts


def write_mounts(forks):
    fd, tmp = tempfile.mkstemp(prefix=".projects.local.", dir=ROOT)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(render(forks))
        os.chmod(tmp, 0o644)
        os.replace(tmp, MOUNTS)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def inside(path, parent):
    return path.startswith(parent.rstrip("/") + "/")


# --- форк, его git и карты ------------------------------------------------------------------------------------------

def is_fork(path):
    return os.path.isdir(os.path.join(path, ".claude", "skills", "xpm-deep-dive")) and \
        os.path.isdir(os.path.join(path, "docs"))


def find_forks(roots):
    found, seen = [], set()
    for root in roots:
        stack = [(root, 0)]
        while stack:
            path, depth = stack.pop()
            if is_fork(path):
                real = os.path.realpath(path)
                if real not in seen:
                    seen.add(real)
                    found.append(path)
                continue
            if depth == DEPTH:
                continue
            try:
                entries = sorted(os.scandir(path), key=lambda e: e.name, reverse=True)
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or e.name in SKIP:
                    continue
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append((e.path, depth + 1))
                except OSError:
                    continue
    return sorted(found)


def read_text(path, limit=1 << 20):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


# Папка git форка: (gitdir, общая папка репо, рабочее дерево ли). Рабочее дерево — .git файлом «gitdir: …».
def git_dirs(fork):
    dot = os.path.join(fork, ".git")
    if os.path.isdir(dot):
        return dot, dot, False
    text = read_text(dot, 4096)
    m = re.match(r"gitdir:\s*(.+?)\s*$", text or "")
    if not m:
        return None
    gitdir = os.path.normpath(os.path.join(fork, m.group(1)))
    common = read_text(os.path.join(gitdir, "commondir"), 4096)
    common = os.path.normpath(os.path.join(gitdir, common.strip())) if common and common.strip() else gitdir
    return gitdir, common, common != gitdir


# Адрес origin из конфига репо — только чтение файла: ни git, ни хуков. Значение не печатается.
def origin_url(common):
    text = read_text(os.path.join(common, "config"))
    section = None
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s[0] in "#;":
            continue
        m = re.match(r'\[\s*([A-Za-z0-9.-]+)(?:\s+"((?:[^"\\]|\\.)*)")?\s*\]', s)
        if m:
            section = (m.group(1).lower(), m.group(2))
            continue
        key, sep, value = s.partition("=")
        if section == ("remote", "origin") and sep and key.strip().lower() == "url":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            return value
    return None


# Адрес без логина, токена и параметров: (хост, путь без .git). Формы — scheme://[кто@]хост[:порт]/путь[?…],
# [кто@]хост:путь и путь.
def origin_key(url):
    m = re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*://(?:[^@/]*@)?([^/:?#@]*)(?::\d+)?(/[^?#]*)?(?:[?#].*)?", url)
    if m:
        host, path = m.group(1), m.group(2) or ""
    else:
        m = re.fullmatch(r"(?:[^@/]*@)?([^/:@]+):([^?#]*)(?:[?#].*)?", url)
        host, path = (m.group(1), m.group(2)) if m else ("", url.split("?")[0].split("#")[0])
    path = re.sub(r"\.git/?$", "", path.strip("/"))
    return host.lower(), path


# Последняя работа в репо — время последней строки журнала HEAD, иначе время изменения HEAD и index.
def activity(gitdir):
    text = read_text(os.path.join(gitdir, "logs", "HEAD"), 1 << 22)
    for line in reversed((text or "").splitlines()):
        m = re.search(r"> (\d+) [+-]\d{4}\t", line)
        if m:
            return int(m.group(1))
    times = [os.stat(os.path.join(gitdir, n)).st_mtime for n in ("HEAD", "index")
             if os.path.exists(os.path.join(gitdir, n))]
    return max(times) if times else 0


def maps_of(fork):
    base = os.path.join(fork, "docs", "xpm")
    try:
        names = os.listdir(base)
    except OSError:
        return []
    out = []
    for name in sorted(names):
        if len(name) > 100 or not SLUG.fullmatch(name) or os.path.islink(os.path.join(base, name)):
            continue
        if os.path.isfile(os.path.join(base, name, "map.yaml")):
            out.append(name)
    return out


# Совместим ли формат — как сверка бэкенда (layertool.VerifyFork): у каждой схемы слоя тот же номер формата, что
# знает утилита образа, и отпечаток одного из её тегов. Без описи утилиты — «проверит подключение».
def format_of(fork, manifest):
    if not manifest:
        return None, "проверит подключение"
    for key in sorted(manifest.get("formats") or {}):
        spec = manifest["formats"][key]
        try:
            with open(os.path.join(fork, spec["schema"]), "rb") as f:
                data = f.read(MAX_SCHEMA + 1)
        except OSError:
            return False, "нет схемы %s" % key
        try:
            version = json.loads(data.decode("utf-8"))["properties"][key]["const"]
        except (ValueError, UnicodeDecodeError, KeyError, TypeError):
            version = 0
        if version != spec.get("version"):
            return False, "формат %s — %s, приложение знает %s" % (key, version, spec.get("version"))
        if hashlib.sha256(data).hexdigest() not in (spec.get("sha256") or {}).values():
            return False, "схема %s новее приложения или правлена" % key
    return True, "совместим"


def describe(fork):
    item = {"path": fork, "org": "", "org_from": "", "repo": "", "maps": len(maps_of(fork)),
            "profile": "docs/business/profile.md" if os.path.isfile(os.path.join(fork, "docs", "business", "profile.md"))
            else "", "worktree": False, "main": "", "key": "", "activity": 0}
    dirs = git_dirs(fork)
    if dirs:
        gitdir, common, worktree = dirs
        item["activity"] = activity(gitdir)
        item["worktree"] = worktree
        if worktree:
            item["main"] = os.path.dirname(common) if os.path.basename(common) == ".git" else common
        url = origin_url(common)
        if url:
            host, path = origin_key(url)
            # В вывод идут только организация и имя репо, и только той формы, где логину и токену негде лечь.
            parts = [p for p in path.split("/") if re.fullmatch(r"[A-Za-z0-9._-]+", p)]
            item["key"] = host + "/" + "/".join(parts)
            if len(parts) >= 2:
                item["org"], item["repo"] = parts[-2].lower(), parts[-1]
                item["org_from"] = "origin"
            elif parts:
                item["repo"] = parts[-1]
    if not item["org"]:
        # Без origin — допущение по имени папки: проект обычно лежит как <организация>/strategy.
        name = os.path.basename(fork)
        guess = os.path.basename(os.path.dirname(fork)) if name in ("strategy", "strategies") else name
        guess = re.sub(r"[^a-z0-9]+", "-", guess.lower()).strip("-")
        item["org"], item["org_from"] = guess, "папка"
    if not ORG.fullmatch(item["org"]) or len(item["org"]) > MAX_ORG:
        item["org"], item["org_from"] = "", ""
    return item


# --- приложение -----------------------------------------------------------------------------------------------------

def call(inst, method, path, payload=None):
    session = A.read_session()
    if session is None:
        raise Stop(3, "агент не вошёл — " + A.NEED_LOGIN + ".")
    raw = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    status, _, data = A.request(inst, method, path, body=raw, cookie="access_token=" + session["access_token"])
    if status == 401:
        session = A.refresh(inst, session)
        status, _, data = A.request(inst, method, path, body=raw, cookie="access_token=" + session["access_token"])
    return status, data


def body_of(data):
    try:
        body = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return body if isinstance(body, dict) else {}


def projects(inst):
    out, page = [], 1
    while True:
        status, data = call(inst, "GET", "/api/projects?page=%d&size=100" % page)
        if status != 200:
            raise Stop(1, "проекты приложения не прочитаны — " + A.problem(status, data)[1])
        body = body_of(data)
        items = [p for p in body.get("data") or [] if isinstance(p, dict)]
        out.extend(items)
        if not items or len(out) >= int(body.get("total") or 0):
            return out
        page += 1


# Проекты приложения, если агент вошёл и приложение отвечает; иначе пусто и причина.
def projects_or_why(inst):
    try:
        return projects(inst), ""
    except Stop as e:
        return [], e.text


# Опись утилиты слоя образа бэкенда: файл, который положил make strategies (scripts/local.sh manifest).
def read_manifest(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("formats"), dict) else None


# --- список до подключения -------------------------------------------------------------------------------------------

def classify(items, mounted, parent, connected, builtin):
    by_path = {p.get("strategy"): p for p in connected}
    by_org = {p.get("org"): p for p in connected}
    # Рабочий форк организации — тот, где работали позже всего; остальные с той же организацией по origin — клоны.
    working = {}
    for it in items:
        if it["worktree"] or it["org_from"] != "origin" or it["repo"] == TEMPLATE_REPO or \
                it["org"] == APP_ORG or it["org"] in MOVED_ORGS:
            continue
        best = working.get(it["org"])
        if best is None or (it["activity"], it["maps"]) > (best["activity"], best["maps"]):
            working[it["org"]] = it
    for it in items:
        it["visible"] = it["path"] in mounted if mounted is not None else inside(it["path"], parent)
        it["project"] = by_path.get(it["path"])
        it["decision"], it["reason"], it["instead"] = "не подключаю", "", ""
        if it["worktree"]:
            # Адрес origin у рабочего дерева — из общей папки репо: шаблон узнаётся по нему.
            if it["repo"] == TEMPLATE_REPO:
                it["reason"] = "рабочее дерево шаблона стратегии"
            else:
                it["reason"] = "рабочее дерево git, подключают основную папку репо"
                it["instead"] = it["main"]
        elif it["repo"] == TEMPLATE_REPO:
            it["reason"] = "шаблон стратегии"
        elif it["org"] == APP_ORG:
            it["reason"] = "стратегия самого приложения: её карты — встроенные проекты"
        elif it["org"] in MOVED_ORGS:
            it["reason"] = "источник переноса в стратегию приложения"
        elif it["org"] in builtin:
            it["reason"] = "организация встроенного проекта"
        elif it["org_from"] == "origin" and working.get(it["org"]) is not it:
            it["reason"] = "клон: рядом рабочий форк той же организации"
            it["instead"] = working[it["org"]]["path"]
        elif not it["maps"]:
            it["reason"] = "карт нет — подключить можно позже"
        elif it["format_ok"] is False:
            it["reason"] = "формат не тот (%s): обновите форк из шаблона или приложение" % it["format"]
        elif not it["org"]:
            it["decision"], it["reason"] = "подключить", "организацию назовите сами: в адресе её нет"
        elif it["project"]:
            it["decision"] = "подключён" if it["visible"] else "подключён, не смонтирован"
        elif it["org"] in by_org:
            it["decision"] = "переезд"
            it["reason"] = "проект %s подключён из другой папки — переезд отдельным шагом" % it["org"]
            it["instead"] = by_org[it["org"]].get("strategy", "")
        else:
            it["decision"] = "подключить"
        if it["decision"] in ("подключить", "переезд") and not inside(it["path"], parent):
            it["reason"] = ("вне общей папки стратегий LOCAL_PROJECTS_DIR=%s: сначала общий родитель в .env и make up"
                            % parent + ("; " + it["reason"] if it["reason"] else ""))
    return items


def find(args, as_json):
    _, parent = local_env()
    manifest_path, roots = "", []
    for a in args:
        if a.startswith("--manifest="):
            manifest_path = a.split("=", 1)[1]
            continue
        try:
            roots.extend(shlex.split(a))
        except ValueError:
            raise Stop(2, "DIRS= не разобрать: папки — через пробел, путь с пробелом — в кавычках.")
    if not roots:
        raise Stop(2, "назовите папки, где искать стратегии: make strategies DIRS='~/projects ~/work'.")
    named = []
    for r in roots:
        path = full(r)
        if not os.path.isdir(path):
            raise Stop(2, "нет такой папки: %s" % r)
        named.append(path)
    manifest = read_manifest(manifest_path)
    inst = A.Install()
    connected, why = projects_or_why(inst)
    builtin = {p.get("org") for p in connected if p.get("origin") == "builtin"}
    connected = [p for p in connected if p.get("origin") == "connected"]
    items = [describe(f) for f in find_forks(named)]
    for it in items:
        it["format_ok"], it["format"] = format_of(it["path"], manifest)
    mounted = read_mounts()
    classify(items, mounted, parent, connected, builtin)
    if as_json:
        keys = ("path", "org", "org_from", "repo", "maps", "format", "profile", "decision", "reason", "instead", "visible")
        rows = [dict({k: it[k] for k in keys}, project={k: it["project"].get(k) for k in ("id", "name", "description")}
                     if it["project"] else None) for it in items]
        print(json.dumps({"folders": named, "projects_read": not why, "rows": rows}, ensure_ascii=False, indent=2))
        return 0
    print("Папки: %s; глубина — до %d уровней. Форков стратегии: %d." % (", ".join(map(short, named)), DEPTH, len(items)))
    if why:
        print("Проекты приложения не прочитаны — %s Уже подключённые в списке не отмечены." % why.rstrip(".") + ".")
    groups = (("Подключить", ("подключить",)), ("Переезд — отдельный шаг с «да»", ("переезд",)),
              ("Уже подключены", ("подключён", "подключён, не смонтирован")), ("Не подключаю", ("не подключаю",)))
    for title, decisions in groups:
        rows = [it for it in items if it["decision"] in decisions]
        if not rows:
            continue
        print("\n%s — %d:" % (title, len(rows)))
        for it in rows:
            print("  " + line(it))
    return 0


# Путь для человека: домашняя папка — «~». Полный путь — в --json и в командах подключения.
def short(path):
    home = os.path.expanduser("~").rstrip("/")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def line(it):
    org = it["org"] or "организация?"
    if it["org_from"] == "папка":
        org += " (по имени папки)"
    name = (it["project"] or {}).get("name") or ""
    parts = [org + (" «%s»" % name if name else ""), "карт %d" % it["maps"]]
    if it["decision"] != "не подключаю":
        parts.append("формат %s" % it["format"])
        if it["decision"] == "подключить":
            parts.append("профиль бизнеса — %s" % it["profile"] if it["profile"] else "профиля бизнеса нет")
    text = " · ".join(parts) + " · " + short(it["path"])
    if it["decision"] == "подключён, не смонтирован":
        text += " — подключён, но не смонтирован: make strategy-add и make up"
    elif it["reason"]:
        text += " — " + it["reason"]
    if it["instead"]:
        text += ": " + short(it["instead"])
    return text


# --- список монтирования ---------------------------------------------------------------------------------------------

def check_fork(path, parent):
    problem = path_problem(path)
    if problem:
        raise Stop(2, "%s: %s." % (path, problem))
    if not os.path.isdir(path):
        raise Stop(2, "нет такой папки: %s" % path)
    if os.path.islink(path):
        raise Stop(2, "%s — ссылка: назовите папку, на которую она ведёт." % path)
    if not is_fork(path):
        raise Stop(2, "%s — не форк стратегии: нет .claude/skills/xpm-deep-dive и docs." % path)
    home = os.path.realpath(os.path.expanduser("~"))
    real = os.path.realpath(path)
    if (home + "/").startswith(real.rstrip("/") + "/"):
        raise Stop(2, "%s — домашняя папка или папка над ней: приложение увидело бы её целиком." % path)
    if not inside(path, parent):
        raise Stop(2, "%s — вне общей папки стратегий LOCAL_PROJECTS_DIR=%s: приложение не подключит его. "
                      "Подключать стратегии из других папок — LOCAL_PROJECTS_DIR=<общий родитель, например "
                      "домашняя папка> в .env и make up." % (path, parent))
    root = os.path.realpath(ROOT)
    if root == real or inside(root, real) or inside(real, root):
        raise Stop(2, "%s и папка установки вложены друг в друга: файл входа агента не должен быть виден "
                      "приложению." % path)
    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
        raise Stop(2, "нет прав на чтение и запись: %s — приложение пишет в форк файлы карт от вашего имени." % path)


def add(args):
    switch = "--switch" in args
    rest = [a for a in args if a != "--switch"]
    if len(rest) != 1 or not rest[0]:
        raise Stop(2, "назовите форк: make strategy-add DIR=<полный путь к форку>.")
    _, parent = local_env()
    path = full(rest[0])
    forks = read_mounts()
    if forks is None and not switch:
        raise Stop(2, "установка видит папку проектов целиком (LOCAL_PROJECTS_DIR=%s), списка подключённых стратегий "
                      "у неё нет. Перевести её на подключение стратегий по одной — make strategy-add DIR=… SWITCH=1, "
                      "затем make up: приложение увидит только форки из списка (README, «Переезд на подключение "
                      "стратегий»)." % parent)
    forks = forks or []
    if path in forks:
        print("Уже в списке: %s." % path)
        return 0
    check_fork(path, parent)
    for other in forks:
        if inside(path, other) or inside(other, path):
            raise Stop(2, "%s и подключённый форк %s вложены друг в друга." % (path, other))
    write_mounts(sorted(forks + [path]))
    print("В списке монтирования: %s. Приложение увидит форк после make up (бэкенд перезапустится за несколько "
          "секунд), подключить — make strategy-connect." % path)
    return 0


def remove(args):
    if len(args) != 1 or not args[0]:
        raise Stop(2, "назовите форк: make strategy-remove DIR=<полный путь к форку>.")
    local_env()
    path = full(args[0])
    forks = read_mounts()
    if forks is None:
        raise Stop(2, "у установки нет списка подключённых стратегий: она видит папку проектов целиком.")
    if path not in forks:
        print("В списке нет: %s — убирать нечего." % path)
        return 0
    write_mounts([f for f in forks if f != path])
    print("Убран из списка монтирования: %s. Папка на месте. Приложение перестанет видеть форк после make up; "
          "проект остаётся в приложении, его карты не откроются, пока форк снова не смонтирован." % path)
    return 0


def listing():
    env, parent = local_env()
    forks = read_mounts()
    if forks is None:
        print("Вид: папка проектов целиком — %s; списка подключённых стратегий нет (README, «Переезд на "
              "подключение стратегий»)." % parent)
    else:
        print("Вид: стратегии по одной, список — projects.local.yml; общая папка — %s." % parent)
        if not forks:
            print("Смонтированных форков нет.")
        for f in forks:
            state = "на месте" if os.path.isdir(f) else "папки нет"
            if os.path.isdir(f) and not os.access(f, os.R_OK | os.W_OK | os.X_OK):
                state = "нет прав на запись"
            print("  %s — %s" % (f, state))
    connected, why = projects_or_why(A.Install())
    if why:
        print("Проекты приложения не прочитаны: %s" % why)
        return 0
    rows = [p for p in connected if p.get("origin") == "connected"]
    print("Подключённых проектов: %d." % len(rows))
    for p in rows:
        path = p.get("strategy") or ""
        seen = (path in forks) if forks is not None else inside(path, parent)
        print("  %s «%s» · %s%s" % (p.get("org"), p.get("name"), path, "" if seen else " — приложение папку не видит"))
    return 0


# --- подключение -----------------------------------------------------------------------------------------------------

def connect(args):
    if len(args) not in (3, 4):
        raise Stop(2, "make strategy-connect DIR=<форк> ORG=<организация> NAME=<имя> [DESC=<описание одной строкой>].")
    _, parent = local_env()
    path, org, name = full(args[0]), args[1].strip(), " ".join(args[2].split())
    description = " ".join(args[3].split()) if len(args) == 4 else ""
    if not ORG.fullmatch(org) or len(org) > MAX_ORG:
        raise Stop(2, "ORG=%s — организация как в адресе репо: строчные латинские буквы, цифры и «-», до %d знаков."
                      % (org, MAX_ORG))
    if not name or len(name) > MAX_NAME:
        raise Stop(2, "NAME= — имя заказчика, от 1 до %d знаков." % MAX_NAME)
    if len(description) > MAX_DESCRIPTION:
        raise Stop(2, "DESC= — описание одной строкой, до %d знаков, а в нём %d." % (MAX_DESCRIPTION, len(description)))
    forks = read_mounts()
    if forks is not None and path not in forks:
        raise Stop(2, "%s нет в списке монтирования: make strategy-add DIR=… и make up, затем подключение." % path)
    if forks is None and not inside(path, parent):
        raise Stop(2, "%s — вне папки проектов установки (%s): приложение его не видит." % (path, parent))
    inst = A.Install()
    before = {p.get("org"): p for p in projects(inst)}
    payload = {"org": org, "name": name, "strategy": path}
    note = ""
    if description:
        payload["description"] = description
    status, data = call(inst, "POST", "/api/projects", payload)
    code = A.problem(status, data)[0]
    if status == 422 and description and code != "PROJECT_INVALID_DESCRIPTION" and b"description" in data:
        # Бэкенд без поля description отвергает лишнее поле: подключение — без описания.
        del payload["description"]
        status, data = call(inst, "POST", "/api/projects", payload)
        code = A.problem(status, data)[0]
        note = "описание не сохранено: бэкенд установки поле description ещё не принимает — make update, потом " \
               "подключите снова"
    if status != 200:
        hint = {"PROJECT_STRATEGY_UNAVAILABLE": "у приложения нет папки проектов: форк в списке монтирования и make up?",
                "PROJECT_STRATEGY_NOT_FOUND": "приложение не видит форк по этому пути: make up после make strategy-add?",
                "PROJECT_FORMAT_VERSION_MISMATCH": "формат форка не тот, что знает приложение",
                "PROJECT_BUILTIN": "это организация встроенного проекта"}.get(code, "")
        raise Stop(1, "%s: проект не подключился — %s%s" % (org, A.problem(status, data)[1], "; " + hint if hint else ""))
    project = body_of(data).get("data") or {}
    pid = project.get("id")
    if not isinstance(pid, str) or not re.fullmatch(r"[0-9A-Za-z-]+", pid):
        raise Stop(1, "%s: в ответе подключения нет id проекта" % org)
    old = before.get(org)
    if old and old.get("strategy") and old.get("strategy") != path:
        print("%s: проект переехал — %s → %s. Карты в базе прежние; изменённое в файлах — «Перенести из файлов» по "
              "каждой карте (скилл connect-strategies, «Переезд»)." % (org, old.get("strategy"), path))
    status, data = call(inst, "POST", "/api/projects/%s/load" % pid)
    if status != 200:
        raise Stop(1, "%s: проект подключён (id %s), карты не загрузились — %s. Повтор — та же команда."
                      % (org, pid, A.problem(status, data)[1]))
    maps = (body_of(data).get("data") or {}).get("maps") or []
    loaded = [m.get("map") for m in maps if m.get("outcome") == "loaded"]
    kept = [m.get("map") for m in maps if m.get("outcome") == "in-base"]
    warnings = sum(1 for m in maps for f in m.get("findings") or [] if f.get("severity") == "warning")
    print("%s «%s»: подключён, id %s; карт загружено из файлов — %d, уже были в базе — %d%s."
          % (org, name, pid, len(loaded), len(kept), ", предупреждений утилиты — %d" % warnings if warnings else ""))
    if note:
        print("Внимание: " + note + ".")
    return 0


def main(argv):
    cmd, args = (argv[1], argv[2:]) if len(argv) > 1 else ("", [])
    try:
        if cmd == "find":
            as_json = "--json" in args
            return find([a for a in args if a != "--json"], as_json)
        if cmd == "list" and not args:
            return listing()
        if cmd == "add":
            return add(args)
        if cmd == "remove":
            return remove(args)
        if cmd == "connect":
            return connect(args)
        if cmd == "render":
            for a in args:
                if not a.startswith("/") or path_problem(a):
                    raise Stop(2, "render: нужен полный путь без кавычек, «\\» и «$»: %s" % a)
            sys.stdout.write(render([os.path.normpath(a) for a in args]))
            return 0
    except Stop as e:
        say("ERR: " + e.text)
        return e.code
    except KeyboardInterrupt:
        say("")
        return 130
    say("usage: scripts/strategies.py find <папка>… [--json] [--manifest=<файл>]|list|add <форк> [--switch]|"
        "remove <форк>|connect <форк> <организация> <имя> [<описание>]|render [<форк>…] — make strategies, "
        "strategy-add, strategy-remove, strategy-connect")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
