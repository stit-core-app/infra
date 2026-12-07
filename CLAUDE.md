# stit-core-app/infra — гайд для агентов

Инфраструктура и хаб `stit-core-app` — единого stateless-приложения для четырёх авторских методов stit:
стек Docker Compose из Traefik v3, PostgreSQL 17, NATS JetStream, бэкенда и веб-кабинета (на основе
шаблона `stit-core/project-infra-template-compose`, версия обвязки — `.template/version`). Основная
пользовательская среда — локальная установка на компьютере (`ENV=local`, `make up`) из публичных образов
в GHCR; серверная среда — отдельный VPS с Let's Encrypt, CrowdSec, Silo (MinIO) и restic-бэкапом.

Этот файл (`CLAUDE.md`, симлинк `AGENTS.md -> CLAUDE.md`) — **постоянное ядро и маршрутизатор** для
ИИ-агентов (`Claude Code, Codex, Antigravity`):

| Слой | Что хранит | Когда загружается |
|---|---|---|
| **`CLAUDE.md` / `AGENTS.md`** | ядро, инварианты, маршрутизация | всегда на старте сессии |
| **`.claude/rules/*.md`** (`.agents/rules/`) | узкие инварианты по темам (`paths:`) | когда профильный файл в работе (`forward-only` — всегда) |
| **`.claude/skills/<name>/`** (`.agents/skills/`) | процедуры (`/smartdev`, `/plan`, `/triage`, `/connect-strategies`, `/upgrade`, …) | при вызове скилла |
| **`.claude/plans/`** | активные планы `<slug>.md` (включая сквозные программы) и `backlog.md` | по задаче; переживает сброс контекста |
| **`docs/`** | проектный стек `docs/project/` и каноны `docs/reference/` (`docs/README.md`) | по ссылке из карты ниже |

## Точка входа

- **`/smartdev`** — ведущий режим сессии: запускает `make status`, поднимает активный план и выбирает
  нужный скилл (`plan` / `triage` / `connect-strategies` / `upgrade` / `add-service` / `bootstrap-vps` /
  `dr-restore` / задача в соседнем репо). Вызывай на старте и после `/clear`.
- **Planning-first (`/plan`).** Содержательное изменение ведётся через `.claude/plans/<slug>.md`;
  сквозная задача на несколько репо `stit-core-app` оформляется здесь программой с фазами по репо
  (`parent: infra:<slug>`). Прямая правка допустима только для атомарных изменений и разбора сбоев
  (`/triage`, петля `RED → GREEN`: `make validate` / `make doctor` → исправление первопричины → `make check`).

## Два контура запуска

- **Хаб разработки** — эта папка в корне проекта `~/git/stit-core-app/infra`: проектирование, валидация,
  сквозные программы и выкатка через хаб на VPS (`make ship`, `make bump`). Локальный стек `make up`
  внутри хаба не запускаем: `make validate` проверяет обе модели (серверную и локальную) статически и
  на изолированных автотестах, а `SKIP` серверных проверок `make doctor` без `.env` — штатная норма.
- **Локальная установка пользователя** — отдельный клон репозитория (обычно `~/stit-app`), где первый
  `make up` создаёт `.env` с `ENV=local`, пустой `projects.local.yml` и учётную запись. Там работают
  `up`, `down`, `strategies*`, `agent-login`, `api`, `agent-logout`, `password`, `update`, `rebuild`,
  `uninstall`, а также `ps`, `logs`, `restart`, `recreate` и `migrate`; чисто серверные вербы (`deploy`,
  `render`, `build`, `bump`, `backup`, `allowlist`, `accept`, `restore-pg`) блокируются (`server-only`).

## Роль в проекте `stit-core-app` и соседи

Все репозитории проекта лежат вложенными папками в корне проекта `~/git/stit-core-app/`
(`stit-core-app/harness`, см. `docs/reference/{project-root,ecosystem}.md`):

| Сосед | Назначение | Выпуск и стык с хабом |
|---|---|---|
| `../strategy` | design-time источник истины (`docs/projects/app/`): продукт, КРИ, экраны, тексты, ДС, макет, FSD-карта, домены, ИТ-периметр | только чтение; продуктовые решения вносятся скиллами `strategy` |
| `../backend` | Go-сервис (проекты и карты, детерминированный обмен со `strategy/`, REST API `openapi.json`) | `/release` → `INFRA HANDOFF`; пин в `compose.local.yml` (GHCR) и `make bump SVC=backend` на VPS |
| `../frontend` | React SPA (единая тёмная оболочка и холст карт на одном origin с `/api`) | `/release` → `INFRA HANDOFF`; пин в `compose.local.yml` (GHCR) и `make bump SVC=frontend` + `make accept SVC=frontend` на VPS |
| `../.github`, `../.profile` | публичные витрины организации `stit-core-app` на GitHub и в Gitea | синхронизация статуса при смене этапа проекта |

В соседнем репо всегда работаем его обвязкой: сначала читаем его `CLAUDE.md` (`AGENTS.md`), затем
действуем его скиллами и гейтами.

## Стек

| Слой | Состав | Файлы |
|---|---|---|
| Local (`ENV=local`) | локальная установка на `127.0.0.1:${LOCAL_PORT}` (`Host: localhost`), публичные образы из `ghcr.io/stit-core-app/*` | `compose.local.yml`, `compose.local.folder.yml`, `configs/traefik/local/`, `scripts/{local.sh,agent.py,strategies.py}` |
| Edge (VPS) | Traefik v3 + CrowdSec (WAF, журнал доступа, расписание) + заглушка корня `landing` | `compose/{traefik,crowdsec,landing}.yml`, `configs/{traefik,crowdsec,landing}/` |
| App & Bus | `backend`, init-миграции `backend-migrate`, шина событий NATS JetStream | `compose/{backend,nats}.yml` |
| Cabinet | `frontend` на `app.${DOMAIN}` (VPS) или `localhost:${LOCAL_PORT}` (локально), `/api` → `backend` | `compose/frontend.yml` |
| DB & Storage | PostgreSQL 17; на VPS опционально профиль `storage` (Silo/MinIO + restic `backup`) | `compose/{postgres,minio,backup}.yml`, `configs/postgres/`, `containers/backup/` |

## Команды (`make <verb>`)

Полный словарь — `make help`, правила вызова — `.claude/rules/make-first.md`. Канонический гейт перед
коммитом, пушем и отчётом о готовности — **`make check`** (`validate + doctor + plan-check + project-check`).

| Группа | Команды | Назначение |
|---|---|---|
| LOCAL | `up`, `down`, `password`, `update`, `rebuild`, `uninstall` | жизненный цикл локальной установки из образов GHCR |
| LOCAL (стратегии и API) | `strategies`, `strategy-add`, `strategy-remove`, `strategy-connect`, `agent-login`, `api`, `agent-logout` | подключение форков стратегий (`connect-strategies`) и запросы внешнего агента в REST API |
| LOOP | `validate`, `doctor`, `check` | статика серверной/локальной моделей, пины, `mem_limit`, `.tpl`, `.env.example`, frontmatter/`.agents/`, автотесты локальных вербов (`FORMAT=detailed`), preflight, сводный гейт |
| SHIP / OPS | `ship MSG="…"`, `deploy`, `render`, `ps`, `logs`, `restart`, `recreate`, `build` | доставка на VPS и управление контейнерами (`SVC=<name>`) |
| OPS (релизы и DR) | `bump`, `migrate`, `accept`, `allowlist`, `backup`, `restore-pg` | выкатка через хаб (`SVC= TAG=`), миграции, приёмка (`SVC=frontend`), списки ботов, бэкап и восстановление (`SNAPSHOT=`) |
| INTEL / META | `status`, `search Q=`, `new-env`, `setup`, `plan-check`, `project-check`, `template-update` | сводка сессии, поиск, `.env` на чистом VPS, git-хуки, валидаторы планов/доков и обновление обвязки из шаблона (`/upgrade`) |

Произвольная диагностическая команда на VPS — `bash scripts/tools/ssh.sh exec '<command>'` одной строкой в кавычках.

## Карта: где что

| Тема | Где |
|---|---|
| Инструкция установки из GHCR, подключения стратегий, входа агента и выкатки на VPS | `README.md` |
| Карта документации репозитория | `docs/README.md` |
| Проектный слой инфры (`stack.md` + паспорта сервисов `services/{backend,db,frontend}.md`) | `docs/project/README.md` |
| Архитектура серверного стека, сети, тома, секреты, multi-host split | `docs/reference/architecture.md` |
| Экосистема `stit-core`, карта репо, флоу от корня до кода, `INFRA HANDOFF` | `docs/reference/ecosystem.md` |
| Корень проекта (`harness-template`), работа из корня и синк шаблонов | `docs/reference/project-root.md` |
| Диагностика сигналов смоука и приёмки, откат миграций, DR | `docs/reference/runbook.md` |
| Устройство обвязки `.claude/` и `.agents/`, версионирование `.template/` | `docs/contributing.md`, `CONTRIBUTING.md` |
| Узкие правила (`make-first`, `multi-env`, `secrets-and-env`, `compose-and-services`, `traefik-routing`, `env-local`, `ansible-style`, `forward-only`) | `.claude/rules/` (`.agents/rules/`) |

## Дотошность и гигиена

- **Глубокое многошаговое мышление до действий:** краткость относится только к ответам человеку, никогда —
  к внутреннему размышлению (`thinking`). Перед планом, правкой конфигов и скриптов, запуском команд,
  делегированием субагентам и выводами прокручивай систему целиком: обе модели (`ENV=local` и VPS),
  альтернативы, контрпримеры, гонки, права файлов и краевые режимы до полной непротиворечивости.
- **Живой рантайм и граничные режимы:** никогда не ограничивайся первой гипотезой или формально зелёным
  синтаксисом. Проверяй реальное поведение контейнеров и скриптов, холодный старт `make up`, повторный
  запуск, откат миграций и `make rebuild` при сбое, пустые и невалидные строки `.env`, права
  `.agent-session`, задания `crond` и ответы за edge.
- **Сверка сквозь все слои до первопричины:** при расхождении сверяй весь контур (`../strategy/` ↔
  контракт образа и `openapi.json` ↔ `.env.example` / `render_env` ↔ `compose/*.yml`,
  `compose.local.yml` и `configs/*.tpl` ↔ живой контейнер и логи), устраняй корневую причину и
  перепроверяй эффект полным `make check`.
- **Чистая архитектура без хвостов и SSH-хотфиксов:** не оставляй мёртвые конфиги, дубли прозы и
  закрытые планы — удаляй их тем же коммитом. Отслеживаемые файлы в `/opt/<project>-infra/` никогда не
  правятся вручную по SSH мимо Git (на VPS руками редактируется только `.env`).
- **Ресурсная дисциплина, чистота логов и уборка:** на VPS стандарт памяти — `zram` (`zstd`), у каждого
  контейнера в `compose/*.yml` и `compose.local.yml` обязателен явный `mem_limit`. После любого деплоя и
  перед отчётом проверяй `make logs SVC=<svc>` на отсутствие тихих `WARN`, `ERROR` и ретраев; временные
  файлы, пробные стенды, контейнеры и отработанные `git worktree` гарантированно убирай за собой.

## Стиль и границы

- **make-first и YAML 2 пробела** без табов; комментарии — только там, где неочевидно «почему».
- **Закреплённые образы.** `:latest` и плавающие теги без версии запрещены (`make validate`). На VPS
  теги сервисных репо задаются через `${<SVC>_TAG}` в `.env` и меняются строго командой `make bump`; в
  `compose.local.yml` закрепляются только реально опубликованные в `ghcr.io/stit-core-app/*` теги.
- **Инварианты сервиса:** `restart`, `healthcheck` (кроме одноразовых init-контейнеров),
  `container_name`, явный `mem_limit`, явный `networks`; публичные сервисы на VPS — в сети `proxy` с
  `crowdsec@file` первым в цепочке Traefik и без публикации `ports:`.
- **Секреты и переменные:** ни одного литерального секрета в Git; каждый `${VAR}` серверной модели
  задекларирован в `.env.example`, а ключ локальной модели — в `render_env` (`scripts/local.sh`).
- **Сначала спросить:** правка `configs/traefik/traefik.yml.tpl` (рестарт edge), вход локальной
  установки (`configs/traefik/local/`, привязка к `127.0.0.1` и `Host: localhost`), `compose/backup.yml`
  и `containers/backup/`, бамп версий инфра-образов.
- **Никогда:** обход хуков (`--no-verify`), `push --force`, `reset --hard`, `rm -rf`,
  `docker volume rm`, `down -v`, чтение или правка `.env*`, `.agent-session*`, `*.pem`, `*.key` и
  `.git/hooks/*` (заблокировано в `.claude/settings.json`).

## Память и Forward-only

- **Auto-memory отключена** (`autoMemoryEnabled: false` и запрет записи в `.claude/settings.json`):
  постоянные правила живут в `CLAUDE.md` и `.claude/rules/`, архитектурные решения — в
  `docs/reference/architecture.md` и `docs/project/`, задачи — в `.claude/plans/`, секреты — вне Git.
- **Forward-only** (`.claude/rules/forward-only.md`): все тексты описывают только текущее устройство и
  намерение, без «было/стало» — история изменений хранится в `git log`.
