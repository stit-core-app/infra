#!/usr/bin/env bash
# Локальная установка: приложение на компьютере человека, одна на компьютер (compose.local.yml).
#
#   up          make up — первый запуск задаёт вопросы, создаёт .env и заводит учётную запись;
#               дальше только поднимает стек
#   down        make down — останавливает стек, база остаётся
#   password    make password — новый пароль учётной записи в терминале: логин тот же, все входы
#               закрываются, и вход агента тоже
#   update      make update — новая версия: git pull в папке установки и make up уже новых скриптов
#   rebuild     make rebuild — база заново из файлов стратегий, в терминале: проекты подключаются
#               снова, учётная запись заводится заново; сбой — прежняя база возвращается
#   uninstall [1] [1]
#               make uninstall [IMAGES=1] [APP_DATA=1] — удалить установку, в терминале: контейнеры,
#               сети, тома, .env и вход агента, с IMAGES=1 — и образы, с APP_DATA=1 — и учебный проект
#               (папка app-data); файлы стратегий и сама папка остаются
#   ps, logs [SVC], restart SVC, recreate SVC, migrate SVC CMD [TAG]
#               make ps, logs, restart, recreate и migrate в папке установки: те же команды compose,
#               что у сервера, на модели установки; TAG= у migrate — отказ
#
# Внутренности вербов, make validate и make doctor:
#   is-local    код 0 — в .env этой папки локальная установка (ENV=local)
#   files       compose-файлы её модели (-f …)
#   config      итог модели в JSON при всех профилях: config <env-файл> [<список стратегий>]
#   sample-env  образцовый .env: на нём make validate собирает модель
#   manifest    опись утилиты слоя образа бэкенда в файл: manifest <файл>; стек не поднят — код 1
#
# Вопросов два: логин и пароль. Остальное берётся с машины (UID и GID, имя и почта git, домашняя
# папка) или создаётся здесь (секреты). Пароль не попадает ни в .env, ни в аргументы команд: база
# хранит только его хэш. Без терминала (запускает агент) логин и пароль спросит следующий make up в
# терминале. Стратегии первый запуск не подключает: он кладёт пустой список projects.local.yml, их
# подключает агент — скилл connect-strategies. Общая папка стратегий LOCAL_PROJECTS_DIR — домашняя,
# другая — LOCAL_PROJECTS_DIR=<папка> на первом запуске. Другой порт — LOCAL_PORT=<порт> на первом
# запуске, потом — правка .env и make up.
#
# Папка проектов у бэкенда — одним из двух файлов модели, последним (files):
#   projects.local.yml        список подключённых стратегий установки: каждая — своей папкой, по тому же
#                             пути и на запись (scripts/strategies.py). Кладёт его только первый запуск
#   compose.local.folder.yml  файла списка нет — установка с одной папкой проектов: LOCAL_PROJECTS_DIR
#                             целиком. make up, make update и make rebuild её вид не меняют
#
# Bash 3.2 (macOS) и утилиты BSD: без mapfile, declare -A, sed -i и GNU-ключей.
set -euo pipefail
cd "$(dirname "$0")/.."

# Имя проекта compose, приставка контейнеров и сетей. Образы — ghcr.io/<имя>/… (compose.local.yml).
PROJECT=stit-core-app
DEFAULT_PORT=8800
MIN_PASSWORD=8
# Фрагменты модели: CrowdSec, заглушки корня, хранилища и бэкапа в ней нет. Новый фрагмент попадает
# в установку только этой строкой.
FRAGMENTS="traefik postgres nats backend frontend"
# Учётной записью отмечена сама база (комментарий к ней): у новой базы отметки нет, и make up
# спросит логин и пароль снова.
MARK=seed-admin
# Файл входа агента и его замок (scripts/agent.py): удаление установки и новая база их убирают.
SESSION_FILES=".agent-session .agent-session.lock"
# Данные приложения — встроенный проект с правками учебных карт (APP_DATA_DIR бэкенда, compose.local.yml):
# папка в папке установки, владелец — человек, права 0750.
DATA_DIR=app-data
# Список подключённых стратегий установки; config <env-файл> <список> подменяет его образцом make validate.
MOUNTS=projects.local.yml
mounts=$MOUNTS

die() { printf 'ERR: %s\n' "$*" >&2; exit 1; }

files() {
  local f
  printf '%s' '-f docker-compose.yml'
  for f in $FRAGMENTS; do printf ' -f compose/%s.yml' "$f"; done
  if [ -f "$mounts" ]; then
    printf ' -f compose.local.yml -f %s\n' "$mounts"
  else
    printf ' -f compose.local.yml -f compose.local.folder.yml\n'
  fi
}

# Пустой список стратегий — тот же текст, что пишет scripts/strategies.py без форков (держит тест
# local strategies у make validate).
empty_mounts() {
  cat <<'EOF'
# Стратегии, подключённые к приложению: бэкенд видит каждую своей папкой — по тому же пути и на запись,
# а остальное в папке проектов (LOCAL_PROJECTS_DIR) ему не видно. Файл ведут make strategy-add и
# make strategy-remove (скилл connect-strategies), новый список действует после make up.
services:
  backend:
    environment:
      # Подключённых стратегий нет: у бэкенда нет папки проектов, подключение отвечает 503.
      PROJECTS_DIR: ""
EOF
}

# Папки проектов на месте, иначе compose не поднимет бэкенд: каждая подключённая стратегия списка или
# папка проектов целиком. Папка целиком — не домашняя и не над ней: в домашней ключи и пароли.
check_projects() {
  local dir real home
  if [ -f "$MOUNTS" ]; then
    while IFS= read -r dir; do
      [ -d "$dir" ] && continue
      printf 'ERR: %s\n' "подключённой стратегии нет на месте: $dir. Вернули папку — make up; не нужна — make strategy-remove DIR=\"$dir\", затем make up." >&2
      return 1
    done < <(sed -n 's/^[[:space:]]*source:[[:space:]]*"\(.*\)"[[:space:]]*$/\1/p' "$MOUNTS")
    return 0
  fi
  dir=$(val LOCAL_PROJECTS_DIR)
  real=$(cd "$dir" 2>/dev/null && pwd -P) || {
    printf 'ERR: %s\n' "папки проектов нет: $dir (LOCAL_PROJECTS_DIR в .env)." >&2
    return 1
  }
  home=$(cd "$HOME" && pwd -P)
  case "$home/" in
    "${real%/}/"*)
      printf 'ERR: %s\n' "папка проектов $dir — вся домашняя папка или папка над ней: приложение видело бы её целиком. Подключайте стратегии по одной — README, «Переезд на подключение стратегий»." >&2
      return 1 ;;
  esac
}

# Значение ключа — последняя строка KEY=… без обрамляющих кавычек (как в preflight-env.sh).
val() { sed -n "s/^$1=//p" .env | tail -n 1 | sed -e "s/^'\(.*\)'\$/\1/" -e 's/^"\(.*\)"$/\1/'; }

# Ключ и значение в форме, которую держит scripts/preflight-env.sh: слово, '…' или "…" без
# подстановок. Значение, которое в неё не ложится, — отказ.
env_line() {
  local word='^[A-Za-z0-9_./:@%+=,-]*$'
  if [[ $2 =~ $word ]]; then
    printf '%s=%s\n' "$1" "$2"
    return
  fi
  case $2 in
    *\'*)
      case $2 in
        *[\"\`\$\\]*) return 1 ;;
        *) printf '%s="%s"\n' "$1" "$2" ;;
      esac ;;
    *) printf "%s='%s'\n" "$1" "$2" ;;
  esac
}

# .env установки: render_env <порт> <папка> <uid> <gid> <имя git> <почта git> <пароль базы> <ключ JWT>.
# Каждая ${VAR} модели (files) — ключ этого списка: держит make validate.
render_env() {
  cat <<EOF
# Локальная установка: файл создал первый make up (scripts/local.sh). Права — 600, в git его нет.
# Поменяли значение — make up.

PROJECT_NAME=$PROJECT
ENV=local
DOMAIN=localhost
COMPOSE_PROFILES=postgres,backend,frontend

# Адрес приложения — http://localhost:<порт>; с других устройств он не виден.
$(env_line LOCAL_PORT "$1")
# Папка проектов: приложение видит её по тому же пути, читает и пишет в неё только файлы карт.
$(env_line LOCAL_PROJECTS_DIR "$2")
# От чьего имени приложение читает и пишет файлы (id -u, id -g): файлы карт принадлежат ему.
$(env_line LOCAL_UID "$3")
$(env_line LOCAL_GID "$4")
# Имя и почта из git — для учётной записи: её имя и логин по умолчанию.
$(env_line LOCAL_GIT_NAME "$5")
$(env_line LOCAL_GIT_EMAIL "$6")

# Версии образов приложения закреплены в compose.local.yml. С пустым тегом серверный стек
# (compose/ без compose.local.yml) на этом .env не поднимется.
BACKEND_TAG=
FRONTEND_TAG=

# Секреты создал первый запуск. Пароль базы записан и в самой базе: правка здесь его не меняет.
POSTGRES_USER=stit
$(env_line POSTGRES_PASSWORD "$7")
POSTGRES_DB=stit
$(env_line JWT_SECRET "$8")
# Сколько дней хранить журнал входов и действий.
AUDIT_RETENTION_DAYS=30
EOF
}

sample_env() {
  render_env "$DEFAULT_PORT" "/srv/my projects" 1000 1000 "Имя Фамилия" user@example.com sample sample
}

is_local() { [ -f .env ] && [ "$(val ENV)" = local ]; }

# Имена всех ${VAR} модели: и ключи render_env, и те, что живут умолчанием (${PG_HOST:-postgres}).
model_vars() {
  # shellcheck disable=SC2046
  sed '/^[[:space:]]*#/d' $(files | sed 's/-f //g') | grep -oE '\$\{?[A-Z_][A-Z0-9_]*' | tr -d '${' | sort -u
}

# Одноимённые переменные шелла снимаются: у compose они важнее файла, а у ключа не из .env — важнее
# умолчания. Из COMPOSE_* снимаются те, что меняют состав и файлы модели: профили, имя проекта,
# файлы compose и env-файлы. DOCKER_HOST и DOCKER_CONTEXT остаются: какой Docker взять, решает
# человек. SEED_ADMIN_* остаются: их передаёт account().
env_file=.env
compose() {
  # shellcheck disable=SC2046
  (unset $(sample_env | sed -nE 's/^([A-Z][A-Z0-9_]*)=.*/\1/p') $(model_vars) COMPOSE_PROFILES \
     COMPOSE_PROJECT_NAME COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_DISABLE_ENV_FILE
   exec docker compose --env-file "$env_file" $(files) "$@")
}

# version_ge <версия> <не ниже> — сравнение трёх чисел; хвост сборки (-desktop.1) не считается.
version_ge() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    sub(/^v/, "", a); split(a, x, /[.+-]/); split(b, y, /[.+-]/)
    for (i = 1; i <= 3; i++) {
      if (x[i] + 0 > y[i] + 0) exit 0
      if (x[i] + 0 < y[i] + 0) exit 1
    }
    exit 0
  }'
}

check_docker() {
  command -v docker >/dev/null 2>&1 ||
    die "нет Docker. Поставьте Docker Engine с плагином compose и повторите."
  docker info >/dev/null 2>&1 ||
    die "Docker не отвечает: запустите его; на Linux вашему пользователю нужен доступ к Docker (группа docker)."
}

check_machine() {
  local v
  [ "$(id -u)" -ne 0 ] ||
    die "запустите make up от своего пользователя, без sudo: от его имени приложение читает файлы стратегий и пишет файлы карт."
  [ "$(id -g)" -ne 0 ] ||
    die "основная группа вашего пользователя — root (GID 0): с ней бэкенд не запускают, файлы его образа принадлежат root. Нужен пользователь со своей группой."
  check_docker
  # Теги !reset и !override в compose.local.yml.
  v=$(docker compose version --short 2>/dev/null) || die "нет плагина docker compose: поставьте его и повторите."
  version_ge "$v" 2.24.4 || die "нужен Docker Compose 2.24.4 или новее, а стоит $v: обновите Docker."
  # До Engine 28 порт, опубликованный на 127.0.0.1, был доступен соседям по локальной сети
  # (moby/moby#45610). Ключу healthcheck.start_interval кабинета хватает и 25.
  v=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || v=""
  version_ge "$v" 28.0.0 ||
    die "нужен Docker Engine 28 или новее, а стоит ${v:-неизвестная версия}: в прежних порт приложения видят соседи по локальной сети. Обновите Docker."
  case "$(docker info --format '{{.SecurityOptions}}' 2>/dev/null)" in
    *name=rootless* | *name=userns*)
      die "Docker работает в режиме rootless или userns-remap: UID в контейнере и у вас не совпадут, и приложение не сможет читать файлы стратегий и писать файлы карт. Нужен обычный режим." ;;
  esac
}

require_local() {
  is_local ||
    die "в этой папке .env серверной среды (ENV=$(val ENV)), а это верб локальной установки. На сервере — make deploy."
}

# ask <переменная> <вопрос> [умолчание]
ask() {
  local answer=""
  IFS= read -r -p "$2${3:+ [$3]}: " answer || die "ввод закрыт"
  printf -v "$1" '%s' "${answer:-${3:-}}"
}

port_ok() { [[ $1 =~ ^[1-9][0-9]{3,4}$ ]] && [ "$1" -ge 1024 ] && [ "$1" -le 65535 ]; }
port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# Общая папка стратегий → dir: полный путь, как его пишут человек и его агент. Бэкенд видит в ней только
# подключённые стратегии (projects.local.yml), поэтому подходит и домашняя; корень файловой системы —
# отказ: бэкенд с ним не стартует.
use_projects_dir() {
  local path=$1
  case $path in
    "~") path=$HOME ;;
    "~/"*) path=$HOME/${path#??} ;;
  esac
  [ -d "$path" ] || { echo "Нет такой папки: $path"; return 1; }
  path=$(cd "$path" && pwd) || { echo "Папка не открывается: $1"; return 1; }
  [ "$(cd "$path" && pwd -P)" != / ] ||
    { echo "Корень файловой системы не подойдёт: нужна папка, в которой лежат стратегии, например домашняя."; return 1; }
  env_line LOCAL_PROJECTS_DIR "$path" >/dev/null ||
    { echo "В пути есть и одинарная кавычка, и знак \", \$, \` или \\ — переименуйте папку: $path"; return 1; }
  dir=$path
}

# Логин и пароль → email, password: ask_account <логин по умолчанию> [вступление]. Правила — бэкенда:
# логин — почта, пароль — от 8 символов.
ask_account() {
  local again
  echo "${2:-Учётная запись для входа в приложение. Пароль не записывается: забыли — новый задаст make password.}"
  while :; do
    ask email "Логин (почта)" "$1"
    case $email in
      *[[:space:]]*) ;;
      ?*@?*) break ;;
    esac
    echo "Нужен адрес почты, например name@example.com."
  done
  while :; do
    IFS= read -r -s -p "Пароль (от $MIN_PASSWORD символов): " password || die "ввод закрыт"
    echo
    if [ "${#password}" -lt "$MIN_PASSWORD" ]; then echo "Короче $MIN_PASSWORD символов."; continue; fi
    IFS= read -r -s -p "Пароль ещё раз: " again || die "ввод закрыт"
    echo
    [ "$password" != "$again" ] || break
    echo "Пароли не совпали."
  done
}

secret() { head -c 32 /dev/urandom | od -An -v -tx1 | tr -d ' \n'; }

first_run() {
  local port=${LOCAL_PORT:-$DEFAULT_PORT} volume="${PROJECT}_postgres-data" from git_name git_email content
  # Установка на компьютере одна: её том базы живёт и без папки. Новый .env к нему не подойдёт —
  # пароль базы другой, — а второй клон пересоздал бы контейнеры первого.
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    from=$(docker ps -a --filter "label=com.docker.compose.project=$PROJECT" \
      --format '{{.Label "com.docker.compose.project.working_dir"}}' | head -n 1)
    die "на этом компьютере уже есть установка — том базы $volume${from:+, папка $from}, а в этой папке нет .env. Запустите make up в папке установки; .env потерян — README, «Если потерялся .env»."
  fi
  port_ok "$port" || die "LOCAL_PORT=$port не подходит: нужно число от 1024 до 65535."
  ! port_busy "$port" || die "порт $port занят другой программой. Выберите другой: LOCAL_PORT=<порт> make up"

  use_projects_dir "${LOCAL_PROJECTS_DIR:-$HOME}" || exit 1
  [ ! -t 0 ] || echo "Первый запуск: два вопроса — логин и пароль."

  git_name=$(git config --global --get user.name || true)
  git_email=$(git config --global --get user.email || true)
  if [ -z "$git_name" ] || [ -z "$git_email" ]; then
    [ -t 0 ] || die "в git нет имени или почты: git config --global user.name и user.email."
    echo "В git нет имени или почты: они нужны для учётной записи."
    while [ -z "$git_name" ]; do ask git_name "Имя"; done
    while [ -z "$git_email" ]; do ask git_email "Почта"; done
  fi
  if ! env_line LOCAL_GIT_NAME "$git_name" >/dev/null || ! env_line LOCAL_GIT_EMAIL "$git_email" >/dev/null; then
    die "имя или почту git не записать в .env: в них и одинарная кавычка, и знак \", \$, \` или \\."
  fi
  [ ! -t 0 ] || ask_account "$git_email"

  content=$(render_env "$port" "$dir" "$(id -u)" "$(id -g)" "$git_name" "$git_email" "$(secret)" "$(secret)")
  # Новая установка подключает стратегии по одной: список пуст, пока их не подключит агент. Список,
  # оставшийся в папке, остаётся как есть.
  [ -e "$MOUNTS" ] || empty_mounts >"$MOUNTS" || die "список стратегий $MOUNTS не создаётся в $PWD (причина — выше)."
  (umask 077 && printf '%s\n' "$content" >.env)
  echo "Создан .env (права 600). Стратегии подключаются по одной — скилл connect-strategies агента, их общая папка — $dir; файлы читает и пишет $(id -un) ($(id -u):$(id -g)), имя учётной записи — $git_name."
}

db() { compose exec -T postgres psql -U "$(val POSTGRES_USER)" -d "$(val POSTGRES_DB)" -X -q -t -A -v ON_ERROR_STOP=1 -c "$1"; }
# Служебная база postgres: переименовать, создать и удалить базу установки.
db_admin() { compose exec -T postgres psql -U "$(val POSTGRES_USER)" -d postgres -X -q -t -A -v ON_ERROR_STOP=1 -c "$1"; }

# Отметка базы об учётной записи: MARK или пусто.
db_mark() { db "select shobj_description(oid, 'pg_database') from pg_database where datname = current_database()"; }

# Таблицы бэкенда (его миграции 0001, 0010, 0011), которые читают make rebuild и make uninstall:
# подключённые проекты — JSON [{org, name, strategy}], встроенный проект бэкенд кладёт сам; карты с
# правками, которых ещё нет в файлах, — строками «организация: карта»; логин учётной записи.
db_projects() { db "select coalesce(json_agg(json_build_object('org', org, 'name', name, 'strategy', strategy) order by org), '[]') from projects where origin = 'connected'"; }
db_unwritten() { db "select p.org || ': ' || f.map_ref from map_folders f join projects p on p.id = f.project_id where f.revision > f.written_revision order by 1"; }
db_login() { db "select email from users where status <> 'deleted' order by created_at limit 1"; }

# Копия базы на время make rebuild: с ней сборка возвращает прежнюю базу.
old_db() { printf '%s_before_rebuild\n' "$(val POSTGRES_DB)"; }
has_db() { [ -n "$(db_admin "select 1 from pg_database where datname = '$1'")" ]; }

# Подтверждение словом: confirm <слово> <вопрос>; другой ответ — код 1.
confirm() {
  local answer=""
  IFS= read -r -p "$2 Введите «$1»: " answer || die "ввод закрыт"
  [ "$answer" = "$1" ]
}

# Стек целиком, с миграциями init-контейнером до старта бэкенда; папку данных приложения и папки проектов
# бэкенд ждёт готовыми.
start() { app_data && check_projects && compose up -d --remove-orphans --wait --wait-timeout 180; }

# Папка данных приложения: нет — создаётся с правами 0750; есть — она должна быть папкой человека, на
# запись: бэкенд пишет в неё от его UID и GID.
app_data() {
  if [ ! -e "$DATA_DIR" ]; then
    (umask 027 && mkdir "$DATA_DIR") || die "папка данных приложения $DATA_DIR не создаётся в $PWD (причина — выше)."
  fi
  { [ -d "$DATA_DIR" ] && [ ! -L "$DATA_DIR" ] && [ -O "$DATA_DIR" ] && [ -w "$DATA_DIR" ]; } ||
    die "$PWD/$DATA_DIR — не ваша папка на запись: в ней бэкенд держит учебный проект от вашего имени. Верните её себе (chown) или уберите, и make up создаст новую."
}

# Разовый backend-seed-admin с логином и паролем email и password вызывающего: они идут окружением
# команды, в .env и аргументы не попадают. У существующей учётной записи с тем же логином он задаёт
# пароль заново, снимает блокировку и закрывает все входы; с другим логином — отказ, код 1.
seed_admin() {
  (SEED_ADMIN_EMAIL=$email SEED_ADMIN_PASSWORD=$password SEED_ADMIN_NAME=$(val LOCAL_GIT_NAME)
   export SEED_ADMIN_EMAIL SEED_ADMIN_PASSWORD SEED_ADMIN_NAME
   compose run --rm --no-deps -T backend-seed-admin)
}

# Учётная запись, если у базы нет отметки о ней.
account() {
  local mark
  mark=$(db_mark) || die "база не отвечает: make logs SVC=postgres"
  [ "$mark" != "$MARK" ] || return 0
  if [ -z "$password" ]; then
    if [ ! -t 0 ]; then
      echo "Учётной записи ещё нет: запустите make up в терминале — он спросит логин и пароль."
      return 0
    fi
    ask_account "$(val LOCAL_GIT_EMAIL)"
  fi
  seed_admin ||
    die "учётная запись не заведена (причина — выше). Повторите make up: он снова спросит логин и пароль. Учётная запись у приложения одна: если она уже есть, логин — тот же, что при первом запуске, с другим бэкенд откажет."
  db "comment on database \"$(val POSTGRES_DB)\" is '$MARK'" ||
    die "учётная запись заведена, но база об этом не запомнила: make up спросит логин и пароль ещё раз — введите тот же логин."
  echo "Учётная запись заведена: $email."
}

up() {
  # dir — папка проектов; email и password живут только в памяти этого запуска.
  local dir="" email="" password=""
  check_machine
  if [ -f .env ]; then
    require_local
    chmod 600 .env
  else
    first_run
  fi
  bash scripts/preflight-env.sh
  echo "→ Поднимаю стек: в первый раз образы качаются несколько минут."
  start ||
    die "стек не поднялся (причина — выше). Состояние — make ps, логи — make logs SVC=<сервис>. Порт занят — другой LOCAL_PORT в .env и снова make up."
  account
  echo "Готово: http://localhost:$(val LOCAL_PORT). Остановить — make down, база останется."
}

# Установка в этой папке и живой Docker: down и вербы OPS.
installed() {
  [ -f .env ] || die "установки в этой папке нет: нет .env. Поставить — make up."
  require_local
  check_docker
}

down() {
  installed
  compose down
  echo "Остановлено, база осталась. Поднять снова — make up."
}

# Новый пароль взамен забытого — тот же seed_admin с прежним логином. Логин по умолчанию — почта git
# из .env: при первом запуске человек мог ввести другой. Пароль — только в памяти этого запуска.
new_password() {
  local email="" password="" mark
  installed
  [ -t 0 ] || die "новый пароль вводят в терминале: make password в папке установки."
  mark=$(db_mark) || die "база не отвечает: поднимите приложение — make up — и повторите make password."
  [ "$mark" = "$MARK" ] || die "учётной записи ещё нет: её заведёт make up в терминале."
  ask_account "$(val LOCAL_GIT_EMAIL)" "Новый пароль учётной записи. Логин — тот же, что при первом make up: с другим бэкенд откажет."
  seed_admin ||
    die "пароль не задан (причина — выше), прежний действует. Логин — тот же, что при первом make up: с другим бэкенд откажет."
  echo "Готово: пароль для $email задан заново, все входы закрыты. Войдите в кабинет с новым паролем, а за агента — снова make agent-login."
}

# Версия папки установки: тег выпуска или коммит.
version() { git describe --tags --always 2>/dev/null; }

# Новая версия — git pull в папке установки, затем make up уже новых скриптов: git кладёт новые файлы
# взамен прежних, а этот запуск дочитывает прежний. Правленые файлы репо, версия не на ветке (откат)
# и сбой git — отказ, установка остаётся прежней.
update() {
  local from to
  installed
  command -v git >/dev/null 2>&1 || die "нет git: новую версию скачивает git pull."
  git rev-parse --is-inside-work-tree >/dev/null 2>&1 ||
    die "папка установки — не клон git, обновить её нечем: поставьте приложение заново из клона (README, «Установка»)."
  [ -z "$(git status --porcelain --untracked-files=no)" ] ||
    die "в папке установки правлены файлы репо (git status): новая версия легла бы поверх правки. Верните файлы как в репо — что правлено, покажет git diff, — настройки держите в .env и повторите make update."
  git symbolic-ref -q HEAD >/dev/null ||
    die "папка установки стоит на версии $(version), а не на ветке: это откат. Вернуться к обновлениям — git checkout main, затем make update."
  from=$(version)
  echo "→ Скачиваю новую версию: git pull."
  git pull --ff-only || die "новая версия не скачалась (причина — выше), установка осталась прежней: $from."
  to=$(version)
  if [ "$from" = "$to" ]; then
    echo "Новой версии нет: $to."
  else
    echo "Версия $from → $to. Новая не поднимется — README, «Если обновление не поднялось»."
  fi
  exec bash scripts/local.sh up
}

# Сборка базы оборвалась: новая база уходит, прежняя возвращается из копии. Копии нет — база не менялась,
# стек только поднимается.
rebuilding=""
restore_db() {
  local db old
  db=$(val POSTGRES_DB) old=$(old_db)
  echo "→ Возвращаю прежнюю базу."
  compose stop backend >/dev/null 2>&1 || true
  if has_db "$old"; then
    { db_admin "drop database if exists \"$db\" with (force)" && db_admin "alter database \"$old\" rename to \"$db\""; } ||
      { echo "ERR: прежняя база не вернулась: она лежит в Postgres установки под именем $old. Повторите make rebuild." >&2; return 1; }
  fi
  start >/dev/null 2>&1 ||
    { echo "ERR: база прежняя, а стек не поднялся: make ps, make logs SVC=backend." >&2; return 1; }
  echo "База прежняя, приложение работает."
}

# База заново из файлов стратегий. Пока новая не готова, прежняя живёт копией (old_db): сбой и Ctrl-C
# её возвращают. Новая база — как у первого запуска: расширения init.sql, миграции, учётная запись;
# затем проекты подключаются снова и их карты грузятся из файлов (scripts/agent.py rebuild-connect).
# Отметка учётной записи ставится последней: у оборванной сборки рядом с копией — неотмеченная база, и
# следующий make rebuild вернёт копию.
rebuild() {
  local email="" password="" mark projects unwritten login db old
  installed
  [ -t 0 ] || die "базу собирают заново в терминале: make rebuild в папке установки."
  command -v python3 >/dev/null 2>&1 || die "make rebuild нужен python3: им проекты подключаются снова."
  db=$(val POSTGRES_DB) old=$(old_db)
  mark=$(db_mark) || die "база не отвечает: поднимите приложение — make up — и повторите make rebuild."
  if has_db "$old"; then
    if [ "$mark" = "$MARK" ]; then
      db_admin "drop database \"$old\"" || die "копия прошлой сборки $old не удаляется (причина — выше)."
    else
      echo "Прошлая сборка базы оборвалась."
      restore_db || exit 1
    fi
  fi
  projects=$(db_projects) ||
    { projects='[]'; echo "WARN: подключённых проектов не прочесть (причина — выше): новая база будет без них."; }
  unwritten=$(db_unwritten 2>/dev/null) || unwritten=""
  login=$(db_login 2>/dev/null) || login=""
  echo "Сборка базы заново из файлов стратегий."
  printf '%s\n' "$projects" | python3 -I scripts/agent.py rebuild-plan || exit 1
  if [ -n "$unwritten" ]; then
    echo "Правки, которых ещё нет в файлах, пропадут:"
    printf '%s\n' "$unwritten" | sed 's/^/  /'
    echo "Бэкенд дописывает файлы сам за несколько минут: нужны правки — подождите и повторите make rebuild."
  fi
  echo "Пропадут все входы — в кабинет войдите снова, за агента — make agent-login — и журнал входов и действий."
  confirm да "Собрать базу заново?" || die "отменено: база прежняя."
  ask_account "${login:-$(val LOCAL_GIT_EMAIL)}" "Учётная запись новой базы: логин и пароль — можно прежние."

  rebuilding=1
  trap '[ -z "$rebuilding" ] || restore_db' EXIT
  trap 'exit 130' INT TERM
  echo "→ Откладываю прежнюю базу: кабинет недоступен минуту-две."
  compose stop backend || die "бэкенд не остановился (причина — выше)."
  db_admin "alter database \"$db\" rename to \"$old\"" || die "прежнюю базу не отложить (причина — выше)."
  db_admin "create database \"$db\" owner \"$(val POSTGRES_USER)\"" || die "новая база не создана (причина — выше)."
  compose exec -T postgres psql -U "$(val POSTGRES_USER)" -d "$db" -X -q -v ON_ERROR_STOP=1 \
    -f /docker-entrypoint-initdb.d/00-init.sql || die "расширения новой базы не созданы (причина — выше)."
  echo "→ Поднимаю стек: миграции на новой базе."
  start || die "стек на новой базе не поднялся (причина — выше)."
  seed_admin || die "учётная запись не заведена (причина — выше)."
  echo "→ Подключаю проекты и гружу их карты из файлов."
  printf '%s\n%s\n%s\n' "$email" "$password" "$projects" | python3 -I scripts/agent.py rebuild-connect ||
    die "проекты не подключились (причина — выше)."
  db "comment on database \"$db\" is '$MARK'" || die "новая база не отмечена (причина — выше)."
  rebuilding=""
  trap - EXIT INT TERM
  db_admin "drop database \"$old\"" || echo "WARN: копия прежней базы $old не удалилась — её уберёт следующий make rebuild."
  # shellcheck disable=SC2086
  rm -f $SESSION_FILES
  echo "Готово: база собрана заново из файлов, учётная запись — $email. Войдите в кабинет снова, а за агента — make agent-login."
}

# Удалить установку: контейнеры, сети и тома модели (база, очередь событий), .env и файлы входа агента.
# Образы остаются: их берут и другие установки с тем же тегом, а собранные на этом компьютере из реестра
# не скачать. С IMAGES=1 уходят и образы модели, которые не берёт другой контейнер. Учебный проект (папка
# данных приложения) остаётся, как и файлы в папке проектов: в нём правки человека; с APP_DATA=1 уходит и
# он. Сама папка установки остаётся: команда удаления папки — в конце.
uninstall() {
  local with_images=$1 with_data=$2 unwritten images="" img kept=""
  case $with_images in
    "" | 1) ;;
    *) die "IMAGES=$with_images: образы удаляет только IMAGES=1." ;;
  esac
  case $with_data in
    "" | 1) ;;
    *) die "APP_DATA=$with_data: учебный проект удаляет только APP_DATA=1." ;;
  esac
  installed
  [ -t 0 ] || die "установку удаляют в терминале: make uninstall в папке установки."
  if [ -f "$MOUNTS" ]; then
    echo "Удаление установки: контейнеры, база, очередь событий, .env, вход агента и список подключённых стратегий ($MOUNTS)."
    echo "Сами стратегии остаются как есть."
  else
    echo "Удаление установки: контейнеры, база, очередь событий, .env и вход агента."
    echo "Файлы в папке проектов ($(val LOCAL_PROJECTS_DIR)) остаются как есть."
  fi
  if [ -n "$with_data" ]; then
    echo "С APP_DATA=1 уходит и учебный проект (папка $DATA_DIR) вместе с вашими правками учебных карт: они не вернутся."
  else
    echo "Учебный проект с вашими правками учебных карт (папка $DATA_DIR) остаётся. Удалить и его — make uninstall APP_DATA=1."
  fi
  if [ -n "$with_images" ]; then
    echo "С IMAGES=1 уходят и образы приложения. Их берут и другие установки с тем же тегом: из реестра они скачаются заново, а собранные на этом компьютере не вернутся."
  else
    echo "Образы приложения остаются: их берут и другие установки. Удалить и их — make uninstall IMAGES=1."
  fi
  if unwritten=$(db_unwritten 2>/dev/null); then
    if [ -n "$unwritten" ]; then
      echo "Правки, которых ещё нет в файлах, пропадут:"
      printf '%s\n' "$unwritten" | sed 's/^/  /'
      echo "Бэкенд дописывает файлы сам за несколько минут: нужны правки — подождите и повторите make uninstall."
    fi
  else
    echo "База не отвечает: все ли правки записаны в файлы, не проверить."
  fi
  echo "Вместе с базой пропадут учётная запись, подключения проектов и журнал входов и действий."
  confirm удалить "Удалить установку без возврата?" || die "отменено: ничего не удалено."
  [ -z "$with_images" ] || images=$(compose --profile '*' config --images | sort -u) || images=""
  compose down --volumes --remove-orphans || die "установка не удалена (причина — выше): повторите make uninstall."
  for img in $images; do
    docker image rm "$img" >/dev/null 2>&1 || kept="$kept $img"
  done
  [ -z "$with_data" ] || rm -rf -- "$DATA_DIR" || die "папка учебного проекта $DATA_DIR не удалилась (причина — выше): удалите её сами и повторите make uninstall."
  # shellcheck disable=SC2086
  rm -f .env "$MOUNTS" $SESSION_FILES
  [ -z "$kept" ] || echo "Образы оставлены — их берут другие контейнеры:$kept"
  echo "Установка удалена. Папка осталась: удалить её — rm -r \"$PWD\", поставить приложение заново — make up в ней."
}

# SVC= — имя сервиса одним словом, а не ключ compose.
service() {
  [[ $1 =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || die "SVC=$1 — не имя сервиса установки; сервисы — make ps."
}

# Миграции — init-контейнер <svc>-migrate разовым запуском, как у сервера (Makefile). Образ — тот,
# что закреплён в compose.local.yml: <SVC>_TAG модель установки не читает, и с TAG= миграции молча
# пошли бы образом закреплённой версии.
migrate() {
  local services
  if [ -n "$3" ]; then
    echo "ERR: TAG= у локальной установки не работает: образ миграций закреплён в compose.local.yml, migrate берёт его. Уберите TAG= из команды и из окружения." >&2
    exit 2
  fi
  service "$1"
  [ -n "$2" ] || die "нужна команда миграций: CMD=up, down или version."
  installed
  services=$(compose config --services)
  grep -qxF "$1-migrate" <<<"$services" || {
    echo "ERR: в стеке нет init-контейнера $1-migrate — сервис без миграций или профиль не в COMPOSE_PROFILES" >&2
    exit 2
  }
  compose run --rm "$1-migrate" "$2"
}

# Вербы OPS берут только свои аргументы: через сквозную команду compose прошло бы и удаление томов.
case "${1:-}" in
  up) up ;;
  down) down ;;
  password) new_password ;;
  update) update ;;
  rebuild) rebuild ;;
  uninstall) uninstall "${2:-}" "${3:-}" ;;
  ps) installed; compose ps ;;
  logs) [ -z "${2:-}" ] || service "$2"; installed; compose logs --tail=100 ${2:+"$2"} ;;
  restart) service "${2:-}"; installed; compose restart "$2" ;;
  recreate) service "${2:-}"; installed; compose up -d --no-deps --force-recreate "$2" ;;
  migrate) migrate "${2:-}" "${3:-}" "${4:-}" ;;
  is-local) is_local ;;
  files) files ;;
  config) env_file=${2:-.env}; mounts=${3:-$MOUNTS}; compose --profile '*' config --format json ;;
  sample-env) sample_env ;;
  empty-mounts) empty_mounts ;;
  # Опись утилиты слоя — из контейнера бэкенда: в образе distroless нет cat, а docker cp его не требует.
  manifest) [ -n "${2:-}" ] || die "manifest <файл>"; installed; compose cp backend:/opt/layer-tools/manifest.json "$2" >/dev/null 2>&1 ;;
  *) echo "usage: scripts/local.sh up|down|password|update|rebuild|uninstall [1] [1]|ps|logs [SVC]|restart SVC|recreate SVC|migrate SVC CMD|is-local|files|config|sample-env|empty-mounts|manifest FILE" >&2; exit 2 ;;
esac
