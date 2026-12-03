#!/usr/bin/env python3
# Вход агента в API локальной установки и его запросы — make agent-login, make api, make agent-logout.
#
#   login    человек в терминале вводит логин и пароль (пароль — скрытым вводом), команда входит с
#            "agent": true и пишет в .agent-session папки установки вход — cookie access_token и
#            refresh_token, права 600. Пароль не записывается и в аргументы команд не попадает
#   api      запрос агента с этим входом: метод, путь и тело — окружением AGENT_M, AGENT_P и
#            AGENT_BODY (их ставит Makefile из M=, P= и BODY=)
#   logout   закрывает вход агента и удаляет .agent-session; ответ 401 — вход уже закрыт, файл тоже удаляется
#   rebuild-plan, rebuild-connect
#            make rebuild (scripts/local.sh): что подключится в новой базе и само подключение. Проекты —
#            JSON [{org, name, strategy}] на stdin, у rebuild-connect — после двух строк: логин и пароль.
#            Вход — человека, без метки агента, и после подключения закрывается. Папки форка нет или он
#            не в списке подключённых стратегий установки (projects.local.yml) — проект пропускается:
#            приложение его не видит
#
# Вывод api: тело ответа — в stdout как есть; ошибка — строка ERR в stderr. Коды: 0 — ответ 2xx;
# 1 — ответ с ошибкой или приложение не отвечает; 2 — не та команда или установка; 3 — нужен вход
# человека: файла входа нет или вход закрыт. make на любой ошибке выходит с кодом 2.
#
# Соединение — с 127.0.0.1:LOCAL_PORT и Host localhost: вход установки принимает только его. Cookie
# входа — с Secure, а адрес — http, поэтому cookie команда шлёт заголовком сама. Изменяющему запросу
# с cookie — Origin адреса установки: без него бэкенд отвечает 403 ORIGIN_NOT_ALLOWED. Сервер — из папки
# хаба на рабочей станции: .env там нет, адрес кабинета — APP_URL в .env.local (https://app.<домен>),
# соединение — HTTPS с проверкой сертификата по хранилищу системы, Host и Origin — этого адреса. Refresh
# одноразовый: обновление идёт под замком .agent-session.lock, и параллельные запросы берут вход
# последнего ответа. Токены команда не печатает.
#
# Python 3.8+ без сторонних пакетов; Linux и macOS (fcntl, termios).
import fcntl
import getpass
import http.client
import json
import os
import re
import socket
import ssl
import stat
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(ROOT, ".env")
ENV_LOCAL = os.path.join(ROOT, ".env.local")
SESSION = os.path.join(ROOT, ".agent-session")
LOCK = SESSION + ".lock"
# Список подключённых стратегий установки: его пишет scripts/strategies.py, читают обе команды.
MOUNTS = os.path.join(ROOT, "projects.local.yml")
COOKIES = ("access_token", "refresh_token")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
AUTH_TIMEOUT = 30
# Загрузка карт проверяет каждую утилитой слоя: ответ может идти минуты.
API_TIMEOUT = 300
NEED_LOGIN = "нужен вход человека: make agent-login в терминале, в этой папке"


class Stop(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code
        self.text = text


def say(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


# Значение ключа — последняя строка KEY=… без обрамляющих кавычек, как val() в scripts/local.sh.
def env_values(path):
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return None
    values = {}
    for line in lines:
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if m:
            value = m.group(2)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            values[m.group(1)] = value
    return values


class Install:
    def __init__(self):
        env = env_values(ENV_FILE)
        if env is None:
            self.server(env_values(ENV_LOCAL) or {})
            return
        if env.get("ENV") != "local":
            raise Stop(2, "в этой папке .env серверной среды (ENV=%s): агент входит в сервер с рабочей станции, "
                          "из папки хаба — адрес кабинета APP_URL в .env.local." % env.get("ENV", ""))
        port = env.get("LOCAL_PORT", "")
        if not re.fullmatch(r"[1-9][0-9]{3,4}", port) or not 1024 <= int(port) <= 65535:
            raise Stop(2, "LOCAL_PORT в .env — не порт от 1024 до 65535: поправьте .env и запустите make up.")
        self.secure = False
        self.address, self.port = "127.0.0.1", int(port)
        self.host = "localhost:%d" % self.port
        self.origin = "http://" + self.host
        self.projects = env.get("LOCAL_PROJECTS_DIR", "")
        self.email = env.get("LOCAL_GIT_EMAIL", "")
        self.down = "приложение не отвечает на %s: запустите make up, состояние — make ps." % self.origin

    # Сервер: адрес кабинета — https://<имя>[:порт], без пути; его /api — бэкенду.
    def server(self, local):
        url = local.get("APP_URL", "")
        if not url:
            raise Stop(2, "установки в этой папке нет: нет .env. Поставить — make up; сервер — адрес кабинета "
                          "APP_URL=https://app.<домен> в .env.local папки хаба.")
        m = re.fullmatch(r"https://([a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*)(:([1-9][0-9]{0,4}))?/?",
                         url)
        if not m or (m.group(6) and int(m.group(6)) > 65535):
            raise Stop(2, "APP_URL в .env.local — не адрес кабинета https://<имя>[:порт] без пути: %s" % url)
        self.secure = True
        self.address = m.group(1)
        self.port = int(m.group(6) or 443)
        # Порт 443 браузер в Origin не пишет: с ним Origin не совпал бы с адресом кабинета у бэкенда.
        self.host = m.group(1) + (":%d" % self.port if self.port != 443 else "")
        self.origin = "https://" + self.host
        self.projects = ""
        self.email = local.get("APP_LOGIN", "")
        self.down = "сервер не отвечает на %s: состояние — make status." % self.origin


# Подключённые стратегии — пути source из списка монтирования, у каждой source и target одни: None — списка нет,
# установка видит папку проектов целиком (compose.local.folder.yml).
def read_mounts(path=MOUNTS):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return None
    found = {"source": [], "target": []}
    for line in text.splitlines():
        m = re.fullmatch(r"\s*(source|target):\s*(\".*\")\s*", line)
        if not m:
            continue
        try:
            value = json.loads(m.group(2))
        except ValueError:
            value = None
        if not isinstance(value, str) or not value.startswith("/") or re.search(r'["\\$\x00-\x1f\x7f]', value):
            raise Stop(2, "projects.local.yml не той формы (%s): его ведут make strategy-add и make strategy-remove."
                          % m.group(1))
        found[m.group(1)].append(os.path.normpath(value))
    if found["source"] != found["target"]:
        raise Stop(2, "projects.local.yml не той формы: у каждой стратегии source и target — один путь.")
    return found["source"]


def request(inst, method, path, body=None, cookie=None, timeout=API_TIMEOUT):
    headers = {"Host": inst.host, "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if cookie:
        headers["Cookie"] = cookie
        # Браузер ставит Origin изменяющему запросу, и бэкенд без него cookie сессии не принимает.
        if method != "GET":
            headers["Origin"] = inst.origin
    if inst.secure:
        conn = http.client.HTTPSConnection(inst.address, inst.port, timeout=timeout,
                                           context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(inst.address, inst.port, timeout=timeout)
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.msg, resp.read()
    except socket.timeout:
        raise Stop(1, "приложение не ответило за %d с: состояние — make ps, логи — make logs SVC=backend." % timeout)
    except ssl.SSLError as e:
        raise Stop(1, "сертификат %s не прошёл проверку (%s): запрос не отправлен." % (inst.origin, getattr(e, "reason", e)))
    except (OSError, http.client.HTTPException):
        raise Stop(1, inst.down)
    finally:
        conn.close()


# Ответ с ошибкой — problem+json бэкенда: code и detail.
def problem(status, data):
    try:
        body = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        body = {}
    code = body.get("code") if isinstance(body.get("code"), str) else ""
    detail = body.get("detail") if isinstance(body.get("detail"), str) else ""
    return code, "HTTP %d%s%s" % (status, " " + code if code else "", ": " + detail if detail else "")


def session_cookies(msg):
    found = {}
    for line in msg.get_all("Set-Cookie") or []:
        name, sep, value = line.split(";", 1)[0].partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] == '"':
            value = value[1:-1]
        if sep and name.strip() in COOKIES and value:
            found[name.strip()] = value
    if all(k in found for k in COOKIES):
        return found
    return None


class Locked:
    def __enter__(self):
        self.fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


def read_session():
    try:
        fd = os.open(SESSION, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None
    except OSError:
        raise Stop(2, ".agent-session не открывается как обычный файл: войдите снова — make agent-login, "
                      "прежний файл уберите сами.")
    mode = os.fstat(fd).st_mode
    if not stat.S_ISREG(mode):
        os.close(fd)
        raise Stop(2, ".agent-session — не обычный файл: уберите его сами и войдите снова — make agent-login.")
    with os.fdopen(fd, encoding="utf-8") as f:
        if mode & 0o077:
            os.fchmod(f.fileno(), 0o600)
            say("WARN: права .agent-session были шире 600 — вернул 600.")
        try:
            data = json.load(f)
        except ValueError:
            data = None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data.get(k) for k in COOKIES):
        raise Stop(3, "файл входа .agent-session испорчен — " + NEED_LOGIN + ".")
    return data


# Новый файл — рядом, с правами 600 (mkstemp), и одной заменой: читатель видит прежний вход или новый.
def write_session(cookies):
    fd, tmp = tempfile.mkstemp(prefix=".agent-session.", dir=ROOT)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({k: cookies[k] for k in COOKIES}, f)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, SESSION)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def remove_session():
    try:
        os.unlink(SESSION)
    except FileNotFoundError:
        pass


def logout_request(inst, session):
    return request(inst, "POST", "/api/auth/logout", cookie="refresh_token=" + session["refresh_token"],
                   timeout=AUTH_TIMEOUT)


# Файл входа в папке, которую видит бэкенд, читали бы бэкенд и агент, который работает в ней: у установки с
# подключёнными стратегиями — в любой из них, с одной папкой проектов — в ней.
def check_place(inst):
    if not inst.projects:
        return
    root = os.path.realpath(ROOT)
    forks = read_mounts()
    for seen in forks if forks is not None else [inst.projects]:
        real = os.path.realpath(seen).rstrip("/")
        if root == real or root.startswith(real + "/"):
            raise Stop(2, "папка установки лежит в папке, которую видит приложение (%s): её читают бэкенд и агент, "
                          "файлу входа там не место. Нужна папка установки вне неё: make down, перенос папки, make up."
                          % seen)


def ask_email(default):
    while True:
        try:
            answer = input("Логин (почта)%s: " % (" [%s]" % default if default else ""))
        except EOFError:
            raise Stop(2, "ввод закрыт")
        email = answer.strip() or default
        if re.fullmatch(r"\S+@\S+", email):
            return email
        print("Нужен адрес почты, например name@example.com.")


def login(inst):
    check_place(inst)
    if not sys.stdin.isatty():
        raise Stop(2, "вход агента — только в терминале: логин и пароль вводит человек. Запустите make "
                      "agent-login в терминале, в этой папке.")
    print("Вход агента: логин и пароль — как в кабинете. Пароль не записывается, в .agent-session остаётся вход.")
    email = ask_email(inst.email)
    password = getpass.getpass("Пароль: ")
    if not password:
        raise Stop(2, "пароль пустой — вход отменён.")
    body = json.dumps({"email": email, "password": password, "agent": True}).encode("utf-8")
    status, msg, data = request(inst, "POST", "/api/auth/login", body=body, timeout=AUTH_TIMEOUT)
    if status != 200:
        raise Stop(1, "вход не удался — " + problem(status, data)[1])
    cookies = session_cookies(msg)
    if cookies is None:
        raise Stop(1, "ответ входа без cookie сессии: make logs SVC=backend.")
    with Locked():
        try:
            old = read_session()
        except Stop:
            old = None
        write_session(cookies)
    # Прежний вход агента закрывается, чтобы живые сессии агента не копились.
    if old:
        try:
            logout_request(inst, old)
        except Stop:
            pass
    print("Готово: вход агента — в .agent-session (права 600). Действует до 30 дней, без работы — 7; потом "
          "снова make agent-login. Закрыть — make agent-logout.")
    return 0


# Под замком: другой запрос мог уже обновить вход — тогда берётся его.
def refresh(inst, used):
    with Locked():
        current = read_session()
        if current is None:
            raise Stop(3, NEED_LOGIN + ".")
        if current["access_token"] != used["access_token"]:
            return current
        status, msg, data = request(inst, "POST", "/api/auth/refresh",
                                    cookie="refresh_token=" + current["refresh_token"], timeout=AUTH_TIMEOUT)
        if status in (200, 204):
            cookies = session_cookies(msg)
            if cookies is None:
                raise Stop(1, "ответ обновления входа без cookie сессии: make logs SVC=backend.")
            write_session(cookies)
            return cookies
        code, text = problem(status, data)
        if status == 401:
            remove_session()
            raise Stop(3, "вход агента закрыт или истёк (%s), .agent-session удалён — %s." % (code or text, NEED_LOGIN))
        raise Stop(1, "вход агента не обновился — " + text)


def api_input():
    method = (os.environ.get("AGENT_M") or "GET").upper()
    path = os.environ.get("AGENT_P") or ""
    raw = os.environ.get("AGENT_BODY") or ""
    usage = " Пример: make api M=POST P=/api/projects BODY='{\"org\":\"acme\",\"name\":\"Acme\",\"strategy\":\"<путь>\"}'"
    if method not in METHODS:
        raise Stop(2, "M=%s — не метод API: %s." % (method, ", ".join(METHODS)) + usage)
    if not path.startswith("/api/") or len(path) > 2048 or re.search(r"[\s#\\]|[\x00-\x1f\x7f]", path):
        raise Stop(2, "P= — путь API от /api/, без пробелов и #, как в openapi.json бэкенда." + usage)
    route = path.split("?", 1)[0]
    if route == "/api/auth" or route.startswith("/api/auth/"):
        raise Stop(2, "вход и выход — не make api: make agent-login и make agent-logout.")
    if ".." in route.split("/") or "." in route.split("/") or "%" in route:
        raise Stop(2, "P= — путь без «.», «..» и %-кодов: id и имена карт пишутся как есть." + usage)
    body = None
    if raw:
        if method == "GET":
            raise Stop(2, "у GET тела нет: BODY= — для POST, PUT, PATCH и DELETE.")
        try:
            json.loads(raw)
        except ValueError:
            raise Stop(2, "BODY= — не JSON." + usage)
        body = raw.encode("utf-8")
    return method, path, body


def api(inst):
    method, path, body = api_input()
    session = read_session()
    if session is None:
        raise Stop(3, "агент не вошёл — " + NEED_LOGIN + ".")
    status, _, data = request(inst, method, path, body=body, cookie="access_token=" + session["access_token"])
    if status == 401:
        session = refresh(inst, session)
        status, _, data = request(inst, method, path, body=body, cookie="access_token=" + session["access_token"])
    if data:
        sys.stdout.buffer.write(data if data.endswith(b"\n") else data + b"\n")
        sys.stdout.flush()
    if not 200 <= status < 300:
        raise Stop(1, problem(status, data)[1])
    return 0


def logout(inst):
    with Locked():
        try:
            session = read_session()
        except Stop:
            remove_session()
            print("Файл входа был испорчен — удалён; вход на сервере закроется сам по сроку.")
            return 0
        if session is None:
            print("Вход агента не сохранён — закрывать нечего.")
            return 0
        status, _, data = logout_request(inst, session)
        # 401 — приложение входа уже не знает: закрывать нечего, файл входа больше не нужен.
        if status == 401:
            remove_session()
            print("Вход агента уже закрыт (%s), .agent-session удалён." % problem(status, data)[1])
            return 0
        if not 200 <= status < 300:
            raise Stop(1, "выход не удался — %s. Файл входа на месте: повторите make agent-logout." % problem(status, data)[1])
        remove_session()
    print("Вход агента закрыт, .agent-session удалён.")
    return 0


def read_projects(text):
    try:
        items = json.loads(text or "[]")
    except ValueError:
        items = None
    keys = ("org", "name", "strategy")
    if not isinstance(items, list) or not all(isinstance(p, dict) and all(isinstance(p.get(k), str) for k in keys)
                                              for p in items):
        raise Stop(2, "проекты на stdin — не JSON [{org, name, strategy}]")
    return [{k: p[k] for k in keys} for p in items]


# Почему проект не подключится в новой базе: папки нет или приложение её не видит; пусто — подключится.
def unseen(p, forks):
    if not os.path.isdir(p["strategy"]):
        return "папки нет"
    if forks is not None and os.path.normpath(p["strategy"]) not in forks:
        return "форк не в списке подключённых стратегий (make strategy-add)"
    return ""


def rebuild_plan(inst):
    projects = read_projects(sys.stdin.read())
    if not projects:
        print("Подключённых проектов в базе нет: новая база будет без них.")
        return 0
    forks = read_mounts()
    print("Проекты подключатся снова, их карты загрузятся из файлов:")
    for p in projects:
        why = unseen(p, forks)
        print("  %s (%s): %s%s" % (p["name"], p["org"], p["strategy"], " — %s, проект не подключится" % why if why else ""))
    return 0


def reply_data(data):
    try:
        body = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        body = None
    return body.get("data") if isinstance(body, dict) and isinstance(body.get("data"), dict) else {}


def rebuild_connect(inst):
    email = sys.stdin.readline().rstrip("\n")
    password = sys.stdin.readline().rstrip("\n")
    projects = read_projects(sys.stdin.read())
    session = {}

    def enter():
        body = json.dumps({"email": email, "password": password}).encode("utf-8")
        status, msg, data = request(inst, "POST", "/api/auth/login", body=body, timeout=AUTH_TIMEOUT)
        if status != 200:
            raise Stop(1, "вход в новую базу не удался — " + problem(status, data)[1])
        cookies = session_cookies(msg)
        if cookies is None:
            raise Stop(1, "ответ входа без cookie сессии: make logs SVC=backend.")
        session.update(cookies)

    # Загрузка большого проекта может пережить срок access-токена: на 401 — вход заново, один раз.
    def call(path, payload=None):
        raw = None if payload is None else json.dumps(payload).encode("utf-8")
        status, _, data = request(inst, "POST", path, body=raw, cookie="access_token=" + session["access_token"])
        if status == 401:
            enter()
            status, _, data = request(inst, "POST", path, body=raw, cookie="access_token=" + session["access_token"])
        return status, data

    forks = read_mounts()
    enter()
    try:
        for p in projects:
            why = unseen(p, forks)
            if why:
                print("  %s: %s (%s) — не подключён" % (p["org"], why, p["strategy"]))
                continue
            status, data = call("/api/projects", p)
            if status != 200:
                raise Stop(1, "%s: проект не подключился — %s" % (p["org"], problem(status, data)[1]))
            project = reply_data(data).get("id")
            if not isinstance(project, str) or not re.fullmatch(r"[0-9A-Za-z-]+", project):
                raise Stop(1, "%s: в ответе подключения нет id проекта" % p["org"])
            status, data = call("/api/projects/%s/load" % project)
            if status != 200:
                raise Stop(1, "%s: карты не загрузились — %s" % (p["org"], problem(status, data)[1]))
            maps = reply_data(data).get("maps") or []
            print("  %s: карт из файлов — %d" % (p["org"], len(maps)))
    finally:
        try:
            logout_request(inst, session)
        except Stop:
            pass
    return 0


def main(argv):
    commands = {"login": login, "api": api, "logout": logout,
                "rebuild-plan": rebuild_plan, "rebuild-connect": rebuild_connect}
    if len(argv) != 2 or argv[1] not in commands:
        say("usage: scripts/agent.py login|api|logout|rebuild-plan|rebuild-connect — make agent-login, make api, "
            "make agent-logout, make rebuild")
        return 2
    try:
        inst = Install()
        if inst.secure and argv[1].startswith("rebuild-"):
            raise Stop(2, "make rebuild — команда локальной установки, а здесь адрес сервера.")
        return commands[argv[1]](inst)
    except Stop as e:
        say("ERR: " + e.text)
        return e.code
    except KeyboardInterrupt:
        say("")
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv))
