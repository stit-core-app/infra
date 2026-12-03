#!/usr/bin/env bash
# Локальная установка: её модель и вход — по итогу `compose config` и разобранному YAML, а не по
# тексту (серверную модель держат остальные проверки make validate). Зовут make validate — на
# образцовом .env (scripts/local.sh sample-env) — и make doctor — на .env установки.
#
#   validate-local.sh <env-файл> [<список стратегий>]
#
# Список стратегий — projects.local.yml установки или образец make validate: с ним модель — стратегии
# по одной, без него — папка проектов целиком (compose.local.folder.yml), как выбирает scripts/local.sh.
#
# Проблемы — по строке в stdout. Код: 0 — всё верно, 1 — есть проблемы, 3 — проверить нечем
# (причина — в stdout). Значений .env не печатает: итог модели идёт в python только через трубу.
#
# Что держит:
#   - ключи .env — из render_env (scripts/local.sh): все на месте, и другого ключа, который меняет
#     модель, нет; каждая ${VAR} модели берётся из .env, а не из шелла;
#   - make ps, logs, restart, recreate и migrate установки идут через scripts/local.sh, а не прямым
#     docker: переменные шелла, которые меняют модель, снимает его compose();
#   - состав: семь сервисов, у каждого включён профиль; разовая учётная запись сама не поднимается;
#   - наружу открыт один порт — у входа, на 127.0.0.1; host-сетей, привилегий и docker-сокета нет;
#     файлы компьютера — только конфиги репо на чтение, а бэкенду ещё и папки проектов и папка
#     данных приложения app-data папки установки — на запись, по пути APP_DATA_DIR, не внутри папки
#     проектов. Папка проектов целиком — не домашняя, на запись и по тому же пути. Стратегии по
#     одной — каждая на запись и по тому же пути, внутри PROJECTS_DIR, не домашняя и не вложена в
#     другую или в папку установки; без стратегий PROJECTS_DIR пуст: папки, которой нет, бэкенд не
#     переживёт на старте;
#   - имя проекта — из scripts/local.sh, по нему названы контейнеры, сети и тома, и все они свои;
#   - образы приложения — из ghcr.io с тегом версии, у бэкенда, миграций и учётной записи он один;
#   - бэкенд работает от LOCAL_UID и LOCAL_GID из .env — файлы карт, которые он пишет, получают
#     этого владельца, — не от root и не в группе root; корень у него только для чтения, /tmp —
#     tmpfs, привилегий нет; он знает адрес кабинета, APP_ENV у него и учётной записи — prod;
#   - ключей GIT_* у бэкенда нет: git и хуки проектов он не запускает;
#   - логина и пароля учётной записи в модели нет;
#   - вход настроен только файлами и отвечает только на Host localhost: /api и подпути — бэкенд
#     любым методом, остальное — кабинет, только GET и HEAD.
#
# Bash 3.2 (macOS), как scripts/local.sh: heredoc живёт в функции, а не внутри $(…).
set -o pipefail
cd "$(dirname "$0")/../.."

env_file=${1:?usage: validate-local.sh <env-файл> [<список стратегий>]}
mounts=${2:-projects.local.yml}
MODE=folder
[ ! -f "$mounts" ] || MODE=forks
command -v docker >/dev/null || { echo "docker не установлен"; exit 3; }
command -v python3 >/dev/null || { echo "python3 не установлен"; exit 3; }
command -v make >/dev/null || { echo "make не установлен"; exit 3; }

# Ключи установки и ключи, которые читает модель (текст её файлов без комментариев).
keys() { sed -nE 's/^([A-Za-z_][A-Za-z0-9_]*)=.*/\1/p' | sort -u; }
want=$(bash scripts/local.sh sample-env | keys)
have=$(keys <"$env_file")
# shellcheck disable=SC2046
used=$(sed '/^[[:space:]]*#/d' $(bash scripts/local.sh files | sed 's/-f //g') |
  grep -oE '\$\{?[A-Z_][A-Z0-9_]*' | tr -d '${' | sort -u)

fail=0
missing=$(comm -23 <(printf '%s\n' "$want") <(printf '%s\n' "$have") | paste -sd' ' -)
[ -z "$missing" ] || { echo "в .env установки нет ключей: $missing (scripts/local.sh)"; fail=1; }
extra=$(comm -13 <(printf '%s\n' "$want") <(printf '%s\n' "$have") |
  comm -12 - <(printf '%s\n' "$used") | paste -sd' ' -)
[ -z "$extra" ] || { echo "ключи не установки, а модель они меняют: $extra — уберите их из .env"; fail=1; }

# Вербы OPS установки: ветку Makefile для неё показывает make -n LOCAL=1. Прямой docker compose взял
# бы из терминала и профили, и ${VAR} модели. MAKEFLAGS — не от make, который зовёт проверку.
for verb in ps logs restart recreate migrate; do
  out=$(MAKEFLAGS='' make --no-print-directory -n LOCAL=1 "$verb" SVC=backend CMD=version TAG= 2>&1)
  case "$out"$'\n' in
    *docker*) echo "make $verb установки зовёт docker сам, мимо scripts/local.sh $verb (Makefile)"; fail=1 ;;
    *"bash scripts/local.sh $verb"[[:space:]]*) ;;
    *) echo "make $verb установки не идёт через scripts/local.sh $verb (Makefile)"; fail=1 ;;
  esac
done

# Переменная шелла важнее файла: с ней compose не заметил бы, что ключа в .env нет, а SEED_ADMIN_*
# выглядели бы записанными в модель.
# shellcheck disable=SC2086
unset $used SEED_ADMIN_EMAIL SEED_ADMIN_PASSWORD SEED_ADMIN_NAME

# Скрипт приходит в stdin, модель — в fd 3.
check() {
  python3 - 3<&0 <<'PY'
import itertools
import json
import os
import re
import subprocess
import sys


def broken(kind, _value, trace):
    # Без текста исключения: в нём может оказаться значение .env.
    while trace.tb_next:
        trace = trace.tb_next
    print(f"проверка прервалась: модель или конфиг не той формы ({kind.__name__}, строка {trace.tb_lineno})")


sys.excepthook = broken

with os.fdopen(3, encoding="utf-8") as f:
    raw = f.read()
if not raw.strip():
    sys.exit(2)  # модель не собралась: причину печатает обёртка
model = json.loads(raw)

bad = []
project = os.environ["PROJECT"]
services = model.get("services") or {}
repo = os.path.realpath(".")

# Сервисы приложения и имя образа каждого.
IMAGES = {
    "backend": "backend",
    "backend-migrate": "backend-migrate",
    "backend-seed-admin": "backend",
    "frontend": "frontend",
}


def environment(name):
    return (services.get(name) or {}).get("environment") or {}


for name in sorted({"traefik", "postgres", "nats", *IMAGES} - set(services)):
    bad.append(f"{name}: сервиса нет в модели установки")

# Имена: на компьютере живут и другие стеки, а том базы и образы make up ищет по имени проекта.
if model.get("name") != project:
    bad.append(f"имя проекта compose — не {project} (PROJECT_NAME, COMPOSE_PROJECT_NAME)")
for name, svc in sorted(services.items()):
    if svc.get("container_name") != f"{project}-{name}":
        bad.append(f"{name}: container_name — не {project}-{name}")
for key, net in sorted((model.get("networks") or {}).items()):
    if net.get("name") != f"{project}-{key}" or net.get("external") or net.get("driver") != "bridge":
        bad.append(f"сеть {key}: нужна своя (bridge), с именем {project}-{key}")
for key, vol in sorted((model.get("volumes") or {}).items()):
    if vol != {"name": f"{project}_{key}"}:
        bad.append(f"том {key}: нужен свой, с именем {project}_{key} и без других настроек")

# Профили: сервис без включённого профиля молча не поднимется. Разовую учётную запись зовёт
# make up, вместе со стеком она не поднимается.
enabled = set(filter(None, os.environ["PROFILES"].split(",")))
for name, svc in sorted(services.items()):
    profiles = set(svc.get("profiles") or [])
    if name == "backend-seed-admin":
        if not profiles or profiles & enabled:
            bad.append(f"{name}: нужен свой профиль, которого нет в COMPOSE_PROFILES")
    elif profiles and not profiles & enabled:
        bad.append(f"{name}: его профиля нет в COMPOSE_PROFILES")

# Наружу — один порт, у входа и только на этом компьютере.
ports = [(name, p) for name, svc in sorted(services.items()) for p in svc.get("ports") or []]
port = ""
for name, p in ports:
    if name != "traefik":
        bad.append(f"{name}: публикует порт — наружу открыт только вход (traefik)")
    elif p.get("host_ip") != "127.0.0.1":
        bad.append("traefik: порт опубликован не только на 127.0.0.1")
    else:
        port = str(p.get("published", ""))
if len(ports) != 1 or not re.fullmatch(r"\d+", port):
    bad.append("порт приложения должен быть один — у traefik, с адресом 127.0.0.1")

# Доступ к компьютеру. Вид установки (MODE): folder — папка проектов целиком, forks — стратегии по одной.
mode = os.environ["MODE"]
raw_projects = environment("backend").get("PROJECTS_DIR")
projects = str(raw_projects or "")
# «/» в конце пути из .env — тот же путь: compose снимает её только у target.
projects = os.path.normpath(projects) if projects.startswith("/") else ""
home = os.path.realpath(os.path.expanduser("~"))
mounted = []
forks = []
app_mounts = []


def within(path, parent):
    return path.startswith(parent.rstrip("/") + "/")


# create_host_path: false в итоге compose config версии compose пишут по-разному: одни — полем false, а
# другие (Compose 2.40 из пакета Ubuntu) поле со значением false опускают и пишут только true. Как пишет
# этот compose — по пробе: bind с create_host_path: false; проба не собралась — нужно поле false.
def host_path_probe():
    probe = ("services:\n  probe:\n    image: scratch\n    volumes:\n      - type: bind\n        source: /\n"
             "        target: /probe\n        bind:\n          create_host_path: false\n")
    try:
        p = subprocess.run(["docker", "compose", "--env-file", os.devnull, "--project-name", "host-path-probe",
                            "-f", "-", "config", "--format", "json"], input=probe.encode(),
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
        bind = json.loads(p.stdout.decode("utf-8"))["services"]["probe"]["volumes"][0]["bind"]
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError):
        bind = None
    return bind.get("create_host_path") if isinstance(bind, dict) else False


HOST_PATH_FALSE = host_path_probe()


def no_host_path(vol):
    bind = vol.get("bind")
    return isinstance(bind, dict) and bind.get("create_host_path") is HOST_PATH_FALSE


for name, svc in sorted(services.items()):
    for key in ("privileged", "cap_add", "devices", "device_cgroup_rules", "volumes_from", "configs", "secrets", "build"):
        if svc.get(key):
            bad.append(f"{name}: {key} — в установке его быть не должно")
    for key in ("network_mode", "pid", "ipc", "uts", "userns_mode", "cgroup"):
        if svc.get(key) == "host":
            bad.append(f"{name}: {key}: host")
    if set(svc.get("security_opt") or []) - {"no-new-privileges:true"}:
        bad.append(f"{name}: security_opt — только no-new-privileges:true")
    for vol in svc.get("volumes") or []:
        if vol.get("type") == "volume":
            continue
        source, target = str(vol.get("source", "")), str(vol.get("target", ""))
        own = vol.get("type") == "bind" and name == "backend"
        if own and os.path.realpath(source) == repo + "/app-data":
            app_mounts.append((os.path.normpath(target), bool(vol.get("read_only"))))
            if not no_host_path(vol):
                bad.append("backend: папку данных приложения Docker создаст сам, от root — нужно create_host_path: false")
        elif own and mode == "folder" and os.path.normpath(source) == projects:
            mounted.append((os.path.normpath(target), bool(vol.get("read_only"))))
            if not no_host_path(vol):
                bad.append("backend: папку проектов Docker создаст сам, от root — нужно create_host_path: false")
        elif own and mode == "forks" and source.startswith("/") and not os.path.realpath(source).startswith(repo + "/configs/"):
            forks.append((os.path.normpath(source), os.path.normpath(target), bool(vol.get("read_only"))))
            if not no_host_path(vol):
                bad.append(f"backend: стратегию {source} Docker создаст сам, от root — нужно create_host_path: false")
        elif vol.get("type") != "bind" or not os.path.realpath(source).startswith(repo + "/configs/"):
            bad.append(f"{name}: монтирует с компьютера не конфиги репо ({target})")
        elif not vol.get("read_only"):
            bad.append(f"{name}: {target} — конфиг смонтирован на запись")

# Данные приложения (APP_DATA_DIR): папка app-data папки установки, один раз, на запись, по пути переменной, и
# с папкой проектов они не вложены друг в друга.
app_data = str(environment("backend").get("APP_DATA_DIR") or "")
app_data = os.path.normpath(app_data) if app_data.startswith("/") else ""
if not app_data or app_mounts != [(app_data, False)]:
    bad.append("backend: APP_DATA_DIR — абсолютный путь, на него один раз и на запись смонтирована папка app-data установки")
elif projects and ((app_data + "/").startswith(projects.rstrip("/") + "/") or (projects + "/").startswith(app_data.rstrip("/") + "/")):
    bad.append("backend: APP_DATA_DIR и папка проектов вложены друг в друга")

# Папка проектов целиком: то же правило перед подъёмом держит check_projects (scripts/local.sh).
if mode == "folder":
    if not projects or mounted != [(projects, False)]:
        bad.append("backend: папка проектов должна монтироваться один раз, на запись и по тому же пути")
    elif (home + "/").startswith(os.path.realpath(projects).rstrip("/") + "/"):
        bad.append("папка проектов — вся домашняя папка или папка над ней: в ней ключи и пароли")
# Стратегии по одной: то же правило при записи списка держит scripts/strategies.py.
elif not forks:
    if raw_projects not in ("", None):
        bad.append("backend: подключённых стратегий нет, а PROJECTS_DIR задан — папки нет в контейнере, бэкенд не стартует")
elif not projects or projects == "/":
    bad.append("backend: PROJECTS_DIR — общая папка стратегий, полный путь и не корень")
else:
    for source, target, read_only in forks:
        if source != target or read_only:
            bad.append(f"backend: стратегия {source} — нужна по тому же пути и на запись")
        elif not within(source, projects):
            bad.append(f"backend: стратегия {source} — вне PROJECTS_DIR: бэкенд её не подключит")
        elif (home + "/").startswith(os.path.realpath(source).rstrip("/") + "/"):
            bad.append(f"backend: стратегия {source} — домашняя папка или папка над ней")
        elif source == repo or within(repo, source) or within(source, repo):
            bad.append(f"backend: стратегия {source} и папка установки вложены друг в друга: бэкенд увидел бы файл входа агента")
        for other, _, _ in forks:
            if within(source, other):
                bad.append(f"backend: стратегия {source} вложена в стратегию {other}")

# Образы приложения. Версию остальных образов держит проверка image pins.
tags = set()
for name, svc in sorted(services.items()):
    image = str(svc.get("image", ""))
    head = image.split("/")[0]
    if name not in IMAGES and ("/" not in image or not ("." in head or ":" in head)):
        continue  # Docker Hub
    repo_name = IMAGES.get(name, "<имя>")
    pattern = re.escape(repo_name) if name in IMAGES else "[a-z0-9-]+"
    m = re.fullmatch(rf"ghcr\.io/{re.escape(project)}/{pattern}:(v\d+\.\d+\.\d+(?:[-.][0-9A-Za-z.-]+)?)", image)
    if not m:
        bad.append(f"{name}: образ — не ghcr.io/{project}/{repo_name}:vX.Y.Z; закрепите его в compose.local.yml")
    elif name.startswith("backend"):
        tags.add(m.group(1))
if len(tags) > 1:
    bad.append("backend, backend-migrate и backend-seed-admin — разных версий: " + ", ".join(sorted(tags)))

# Бэкенд. Процесс — от UID и GID человека из .env: файлы карт в папке проектов получают его
# владельцем, а не пользователя образа. Группа процесса — не root: так велит контракт образа, его
# файлы принадлежат root. Корень — только для чтения, запись — в tmpfs /tmp: образ пишет только туда.
backend = services.get("backend") or {}
user = str(backend.get("user", ""))
if user != os.environ["OWNER"]:
    bad.append("backend: user — не LOCAL_UID:LOCAL_GID из .env: файлы карт получат не владельца папки проектов")
elif not re.fullmatch(r"[1-9]\d*:[1-9]\d*", user):
    bad.append("backend: user — root или группа root (UID или GID 0)")
if not (backend.get("read_only") is True and "/tmp" in (backend.get("tmpfs") or [])
        and backend.get("cap_drop") == ["ALL"] and "no-new-privileges:true" in (backend.get("security_opt") or [])):
    bad.append("backend: нужны read_only: true, tmpfs /tmp, cap_drop: [ALL] и no-new-privileges (compose/backend.yml)")
for name in ("backend", "backend-seed-admin"):
    if environment(name).get("APP_ENV") != "prod":
        bad.append(f"{name}: APP_ENV — не prod: в dev бэкенд пускает небезопасные настройки")
if environment("backend").get("HTTP_CORS_ORIGINS") != f"http://localhost:{port}":
    bad.append("backend: HTTP_CORS_ORIGINS — не адрес кабинета http://localhost:<порт входа>")
# В папке проектов коммитят человек или его агент.
for key in sorted(environment("backend")):
    if key.startswith("GIT_"):
        bad.append(f"backend: {key} — git и хуки проектов бэкенд не запускает")

# Логин и пароль приходят из окружения make up и в модель не попадают.
for name in sorted(services):
    for key, value in sorted(environment(name).items()):
        if key.startswith("SEED_ADMIN_") and (name != "backend-seed-admin" or value is not None):
            bad.append(f"{name}: {key} задан в модели")


def finish(note=""):
    if bad:
        print("\n".join(bad))
        sys.exit(1)
    if note:
        print(note)
        sys.exit(3)
    sys.exit(0)


# Вход: конфиги берём те, что смонтированы в traefik.
try:
    import yaml
except ImportError:
    finish("вход не проверен: нет PyYAML — make setup")

STATIC, ROUTES = "/etc/traefik/traefik.yml", "/etc/traefik/dynamic"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        conf = yaml.safe_load(text) or {}
    except (OSError, ValueError, yaml.YAMLError) as e:
        bad.append(f"{os.path.relpath(path)}: не читается ({type(e).__name__})")
        return {}
    if "{{" in text or not isinstance(conf, dict):
        # Шаблон Traefik раскрывает до разбора YAML: проверка прочла бы не то, что он.
        bad.append(f"{os.path.relpath(path)}: нужен YAML-словарь без шаблонов {{{{ }}}}")
        return {}
    return conf


traefik = services.get("traefik") or {}
mounts = {v.get("target"): v.get("source") for v in traefik.get("volumes") or []}
if not mounts.get(STATIC) or not mounts.get(ROUTES):
    bad.append(f"traefik: нет конфига входа ({STATIC}, {ROUTES})")
    finish()
if traefik.get("command") != [f"--configFile={STATIC}"] or traefik.get("entrypoint") or environment("traefik"):
    bad.append(f"traefik: настройки — только файлом: command — --configFile={STATIC}, без entrypoint и environment")

static = load(mounts[STATIC])
extra = set(static) - {"global", "ping", "entryPoints", "providers", "log"}
if extra:
    bad.append("вход: лишнее в статическом конфиге — " + ", ".join(sorted(extra)))
providers = static.get("providers") or {}
provider = providers.get("file") or {}
if set(providers) != {"file"} or provider.get("directory") != ROUTES or set(provider) - {"directory", "watch"}:
    bad.append(f"вход: маршруты — только файлами из {ROUTES} (providers.file), без docker-сокета")
points = static.get("entryPoints") or {}
if set(points) != {"web", "traefik"} or any(set(p or {}) != {"address"} for p in points.values()):
    bad.append("вход: нужны два entryPoint только с address — web и traefik")
elif ports and points["web"]["address"] != f":{ports[0][1].get('target')}":
    bad.append("вход: наружу опубликован не entryPoint web")

# Каталог маршрутов Traefik читает со вложенными папками: файлы .yml, .yaml и .toml.
http = {"routers": {}, "services": {}, "middlewares": {}}
for base, _, names in sorted(os.walk(mounts[ROUTES])):
    for name in sorted(names):
        if not name.lower().endswith((".yml", ".yaml", ".toml")):
            continue
        path = os.path.join(base, name)
        conf = load(path)
        part = conf.get("http") or {}
        if set(conf) - {"http"} or set(part) - set(http):
            bad.append(f"{os.path.relpath(path)}: нужны только http.routers, http.services и http.middlewares")
        for kind, known in http.items():
            for key, value in (part.get(kind) or {}).items():
                if key in known:
                    bad.append(f"{os.path.relpath(path)}: {kind}.{key} уже задан")
                known[key] = value or {}

for name, mw in sorted(http["middlewares"].items()):
    if set(mw) != {"headers"}:
        bad.append(f"middleware {name}: во входе только headers — остальные меняют путь, ответ или доступ")

# Куда ведёт сервис маршрутов: один адрес — сервис установки в одной сети со входом. Порт —
# контракт образов, тот же, что в labels compose/backend.yml и compose/frontend.yml.
leads = {}
for name, svc in sorted(http["services"].items()):
    balancer = svc.get("loadBalancer") or {}
    urls = [str(server.get("url")) for server in balancer.get("servers") or []]
    m = re.fullmatch(r"http://([a-z0-9-]+):8080", urls[0]) if len(urls) == 1 else None
    target = services.get(m.group(1)) if m else None
    if set(svc) != {"loadBalancer"} or set(balancer) != {"servers"} or not target or \
            not set(target.get("networks") or {}) & set(traefik.get("networks") or {}):
        bad.append(f"маршрут {name}: нужен один адрес http://<сервис>:8080 — сервис установки в сети входа")
    else:
        leads[name] = m.group(1)

# Правила роутеров — по смыслу: какой запрос какому сервису достанется. Запросы собираются из
# каждого хоста, метода и пути, названных в правилах, и своих, поэтому покрывают их целиком.
MATCHERS = {
    "Host": lambda value, host, method, path: host == value.lower(),
    "Method": lambda value, host, method, path: method == value,
    "Path": lambda value, host, method, path: path == value,
    "PathPrefix": lambda value, host, method, path: path.startswith(value),
}
TOKEN = re.compile(r"\s*(?:(&&|\|\||[!()])|(" + "|".join(MATCHERS) + r")\(`([^`]*)`\))\s*")


def parse(rule):
    """Правило → функция запроса и матчеры правила. Другой матчер или другая запись — ValueError."""
    tokens, named, pos = [], [], 0
    while pos < len(rule):
        m = TOKEN.match(rule, pos)
        if not m:
            raise ValueError("матчер")
        tokens.append(m.groups())
        pos = m.end()

    def take(sign):
        return bool(tokens) and tokens[0][0] == sign and bool(tokens.pop(0))

    def either():
        parts = [both()]
        while take("||"):
            parts.append(both())
        return lambda *request: any(part(*request) for part in parts)

    def both():
        parts = [single()]
        while take("&&"):
            parts.append(single())
        return lambda *request: all(part(*request) for part in parts)

    def single():
        if take("!"):
            inner = single()
            return lambda *request: not inner(*request)
        if take("("):
            inner = either()
            if not take(")"):
                raise ValueError("скобка")
            return inner
        if not tokens or tokens[0][0]:
            raise ValueError("запись")
        _, kind, value = tokens.pop(0)
        named.append((kind, value))
        return lambda *request: MATCHERS[kind](value, *request)

    matches = either()
    if tokens:
        raise ValueError("запись")
    return matches, named


hosts = {"localhost", "127.0.0.1", "other.example"}
methods = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
paths = {"/", "/maps", "/api", "/api/", "/api/maps", "/apis"}
routers = []
for name, router in sorted(http["routers"].items()):
    rule = str(router.get("rule", ""))
    if router.get("entryPoints") != ["web"] or set(router) - {"rule", "priority", "entryPoints", "middlewares", "service"}:
        bad.append(f"роутер {name}: нужен только entryPoint web, без tls и других настроек")
    for mw in router.get("middlewares") or []:
        if re.sub(r"@file$", "", mw) not in http["middlewares"]:
            bad.append(f"роутер {name}: middleware {mw} в маршрутах нет")
    if router.get("service") not in http["services"]:
        bad.append(f"роутер {name}: сервиса {router.get('service')} в маршрутах нет")
    try:
        matches, named = parse(rule)
    except ValueError:
        bad.append(f"роутер {name}: правило не разобрано — нужны только Host, Method, Path и PathPrefix")
        continue
    # Приоритет по умолчанию у Traefik — длина правила.
    routers.append((router.get("priority") or len(rule), matches, leads.get(router.get("service"), "неизвестно куда")))
    for kind, value in named:
        if kind == "Host":
            hosts.add(value.lower())
        elif kind == "Method":
            methods.add(value)
        else:
            paths.update((value, value + "x", value + "/x"))

shown = set()
for host, method, path in itertools.product(sorted(hosts), sorted(methods), sorted(paths)):
    if host != "localhost":
        need = "никуда"
    elif path == "/api" or path.startswith("/api/"):
        need = "backend"
    else:
        need = "frontend" if method in ("GET", "HEAD") else "никуда"
    hits = [(priority, lead) for priority, matches, lead in routers if matches(host, method, path)]
    top = max((priority for priority, _ in hits), default=0)
    got = " или ".join(sorted({lead for priority, lead in hits if priority == top})) or "никуда"
    # По одному примеру на вид ошибки.
    if got != need and (host == "localhost", need, got) not in shown:
        shown.add((host == "localhost", need, got))
        bad.append(f"вход: {method} {path} с Host {host} идёт не туда: {got}, а нужно — {need}")

finish()
PY
}

# Предупреждения compose — отдельно от модели: в них имена ключей, которых нет в env-файле.
PROJECT=$(bash scripts/local.sh sample-env | sed -n 's/^PROJECT_NAME=//p')
PROFILES=$(sed -n 's/^COMPOSE_PROFILES=//p' "$env_file" | tail -n 1 | tr -d "\"'")
# Чьим UID и GID бэкенду работать — LOCAL_UID:LOCAL_GID из .env; секретов в них нет.
OWNER=$(for key in LOCAL_UID LOCAL_GID; do
  sed -n "s/^$key=//p" "$env_file" | tail -n 1 | tr -d "\"'"
done | paste -sd: -)
export PROJECT PROFILES OWNER MODE
exec 4>&1
err=$({ bash scripts/local.sh config "$env_file" "$mounts" | check >&4; } 2>&1)
rc=$?
exec 4>&-

# Ключ, которого нет и в render_env: .env установки его не получит.
unset_keys=$(printf '%s\n' "$err" | sed -nE 's/.*The \\?"([A-Za-z0-9_]+)\\?" variable is not set.*/\1/p' |
  sort -u | comm -23 - <(printf '%s\n' "$want") | paste -sd' ' -)
if [ -n "$unset_keys" ]; then
  echo "модель читает ключи, которых render_env не пишет: $unset_keys (scripts/local.sh)"
  fail=1
elif [ "$rc" -ne 0 ] && [ "$rc" -ne 1 ] && [ "$rc" -ne 3 ]; then
  echo "модель не собралась: $(printf '%s\n' "$err" | grep -v 'level=warning' | head -n 1)"
  fail=1
fi
[ "$fail" -eq 0 ] || exit 1
exit "$rc"
