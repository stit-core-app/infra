# stit-core-app/infra — гайд для агентов

Инфра stit-core-app — приложения для карт методов stit: стек Docker Compose из входа (Traefik v3),
Postgres, NATS, бэкенда и кабинета. Основная среда — локальная установка на компьютере человека
(`make up`); серверная — свой VPS, там ещё CrowdSec, MinIO и бэкап.

Этот файл — **always-on ядро + роутер**: здесь только то, что должно быть в контексте всегда
(точка входа, где запускается, жёсткие границы) и карта, куда идти за остальным. Система слоится так:

| Слой | Что держит | Когда грузится |
|---|---|---|
| **`CLAUDE.md`** (этот файл) | ядро + роутер | всегда |
| **`.claude/rules/<topic>.md`** | инварианты по теме | path-scoped (`paths:`) — когда matching-файл в контексте |
| **`.claude/skills/<name>/`** | процедуры (`/smartdev`, `/plan`, `/triage`, …) | при вызове скилла |
| **`.claude/plans/`** | активные планы `<slug>.md` (в том числе программы сквозных задач) и `backlog.md` | по запросу; переживает `/clear` |
| **`docs/`** | reference для людей (`README.md` — обзор) | по ссылке |

За деталью — не дублируй здесь, иди по «Карте: где что» ниже.

## Точка входа

- **`/smartdev`** — cockpit сессии: за один проход гоняет `make status`, поднимает активный план и
  сам переключает в нужный режим (init-project / triage / plan / add-service / dr-restore /
  bootstrap-vps / задача сиблингу). Запускай в начале сессии и после `/clear`.
- **Planning-first.** Содержательное изменение идёт через план — файл в `.claude/plans/` (skill
  `/plan`); сквозная задача — программа с фазами по репо. Прямая правка — только truly-atomic и
  багфиксы (skill `triage`, RED-first).
- **Дефолтная петля любой правки — RED→GREEN:** `make validate` / `make doctor` красный →
  fix → зелёный.

## Где это запускается

**Локальная установка** — отдельный клон у человека (обычно `~/stit-app`), одна на компьютер. Её
`.env` с `ENV=local` создаёт первый `make up`; `ps`, `logs`, `restart`, `recreate` и `migrate` работают
там с её стеком, вербы сервера отказывают. Как ставить — `README.md`, как устроена —
`.claude/rules/multi-env.md § Локальная установка`.

**Хаб** — этот репо на **рабочей станции оператора** в корне проекта (`~/git/<org>/infra`): authoring /
validate / plan / ship. `make up` в нём не запускаем, стека здесь нет. Серверный стек — на удалённом VPS
(один VPS = одна среда). `make ship` пушит и триггерит remote `deploy.sh` по SSH. Ops на VPS
(`ps`/`logs`/`deploy`/`restart`) — через `scripts/tools/ssh.sh` (connection из `.env.local`, fallback
`ansible/inventory.ini`). Локально `make validate` собирает модель стека на образцовом env из `.env.example` при
всех профилях; SKIP live-проверок `make doctor` без `.env` — норма, не падение.

## Где это в экосистеме

**Роль:** runtime проекта и его **хаб**: здесь живут программы сквозных задач и отсюда идёт выкатка
тегов. Один форк (`<org>/infra`) — один проект, один VPS на среду (dev/staging/prod). Работа ведётся из
корня проекта `~/git/<org>/` (он заводится из шаблона корня `harness-template`): все репо проекта — его
папки (этот — `infra/`, соседи — sibling-checkout'ы `../<name>`), карта проекта — корневой `CLAUDE.md`
(`docs/reference/project-root.md`). Карта репо, флоу и контракты — канон `docs/reference/ecosystem.md`.
**Образы сервисов** — из registry `REGISTRY_HOST` (дефолт `git.stit.tech`); теги — строго в `.env`
(`<SVC>_TAG`), выкатка — `make bump SVC=<svc> TAG=<tag>`; у локальной установки образы с тегом — в
`compose.local.yml`. В стеке — `compose/backend.yml` и `compose/frontend.yml` (кабинет на `app.${DOMAIN}`,
его `/api` — бэкенду). Handoff-блок релиза сервис-репо хаб применяет по шагам
`docs/reference/ecosystem.md § Handoff-блок релиза`.
Контракт API — `openapi.json` на теге бэкенда: блок бэкенда для потребителей API хаб ведёт фазами в
`frontend/` и `mobile/` — до выкатки, если правка ломающая.
**Читает:** `<org>/strategy` (форк `business-strategy-template`) — продуктовый контекст (vision,
surfaces), read-only; резолв пути — `docs/reference/ecosystem.md`.

## Оркестрация: флоу проекта

1. **Сначала strategy.** Проект проектируется в `<org>/strategy` её скиллами (`/entrypoint`, клиент —
   `/entrypoint-for-business`) до кода и инфры: от продукта и облика через макет и FSD-карту к
   доменам, сервисам и ИТ-периметру — порядок `docs/reference/ecosystem.md § Операционный флоу`;
   здесь продукт не авторится.
2. **Реализация — из корня проекта, через хаб.** `/init-project` читает strategy и проектирует инфру.
   Сквозная задача — программа здесь (`/plan`, фаза на репо) → фазы в репо проекта, у каждой свой план
   (их ведёт сессия корня — сама или фоновыми агентами) → выкатка здесь.
3. **В соседнем репо работа идёт обвязкой того репо** — сначала его CLAUDE.md, дальше его вербы,
   скиллы и гейты: контракты соседа живут там, поэтому его код в обход них не правим.

| Сосед | Что там | Итог работы агента |
|---|---|---|
| `../strategy` | design SoT: продукт, домены, UX, FSD-карта, ИТ-периметр | правка дизайна скиллами strategy |
| `../backend` | Go-сервис | `/release` → образ в registry; здесь `make bump SVC=backend` |
| `../frontend` | React SPA (кабинет) | `/release` → образ; здесь `make bump SVC=frontend` |
| `../site` | Astro SEO-сайт | `/release` → образ; здесь `make bump SVC=site` |
| `../<bot>` | Telegram-бот | `/release` → образ; здесь `make bump SVC=bot` |
| `../mobile` | KMP-приложение | только задачи: релиз в магазины — его `/release`, деплой хаба его не касается |

Прямой заход человека в сервис-репо — нормальный режим: репо работает своей обвязкой, последствия
для хаба приходят INFRA-HANDOFF-блоком. Резолв сиблингов (`<NAME>_REPO_PATH` из `.env.local`,
иначе `../<name>`), что каждый читает из strategy и детали контракта — `docs/reference/ecosystem.md`.

## Стек

| Слой | Что | Где |
|---|---|---|
| Edge | Traefik v3 + CrowdSec: журнал доступа, allowlist ботов, расписание edge | `compose/traefik.yml`, `compose/crowdsec.yml`, `configs/crowdsec/` |
| DB | Postgres 17 | `compose/postgres.yml` |
| App | Backend (`${REGISTRY_HOST}/${PROJECT_NAME}/backend`) и init-контейнер его миграций | `compose/backend.yml` |
| Bus | NATS с JetStream — шина событий бэкенда, идёт его профилем | `compose/nats.yml` |
| Cabinet | Кабинет (`${REGISTRY_HOST}/${PROJECT_NAME}/frontend`) на `app.${DOMAIN}`, `/api` того же адреса — бэкенду | `compose/frontend.yml` |
| Storage | Silo — форк MinIO (S3 + Console) на `s3.${DOMAIN}` / `minio.${DOMAIN}` | `compose/minio.yml` |
| Backup | restic + pg_dumpall + crond в alpine, пишет в `$RESTIC_REPOSITORY` | `compose/backup.yml`, `containers/backup/` |
| Local | Локальная установка: модель, вход на `127.0.0.1` и первый запуск | `compose.local.yml`, `configs/traefik/local/`, `scripts/local.sh` |

На сервере always-on (traefik / crowdsec / landing — заглушка корня) поднимается на identity + ACME из
`.env`. `postgres` / `storage` (minio + backup) / `backend` / `frontend` — opt-in через
`COMPOSE_PROFILES`, активируются после заполнения их секций секретов в `.env` (единственный источник
секретов среды); `backend` и `frontend` — ещё и первым тегом: `make bump`.
Сети: `proxy` (наружу), `backend-net` (internal). См. `.claude/rules/multi-env.md` +
`docs/reference/architecture.md`.

## Команды

Единый словарь `make <verb>`, сгруппирован в `make help`. Concise-by-default; `FORMAT=detailed` —
полный разбор. Канонический gate перед claim «готово» / push — **`make check`** (validate + doctor + plan-check + project-check).

| Группа | Верб | Что |
|---|---|---|
| LOCAL | `up` / `down` | локальная установка: первый `make up` спрашивает логин и пароль, создаёт `.env`, пустой список стратегий `projects.local.yml` и учётную запись, дальше поднимает стек / остановить, база остаётся |
| | `strategies [DIRS=]` / `strategy-add DIR=` / `strategy-remove DIR=` / `strategy-connect DIR= ORG= NAME= DESC=` | скилл `connect-strategies`: подключённые стратегии или поиск форков в папках `DIRS` — список до подключения / форк в список монтирования установки и из него (действует после `make up`; установку с одной папкой проектов переводит только `SWITCH=1`) / connectProject и loadProject входом агента |
| | `password` | новый пароль учётной записи установки — человек в терминале: логин тот же (по умолчанию — почта git из `.env`), пароль скрытым вводом; разовый `backend-seed-admin` закрывает все входы, и вход агента тоже. На сервере — и первая учётная запись (`scripts/account.sh`, там, где бэкенд); с рабочей станции — через `ssh -t` |
| | `update` / `rebuild` / `uninstall` | новая версия: `git pull` в папке установки и `make up` / база заново из файлов стратегий — человек в терминале: проекты подключаются снова, сбой возвращает прежнюю базу / удалить установку — человек в терминале: контейнеры, тома, `.env`; образы — только с `IMAGES=1`, учебный проект (`app-data`) — с `APP_DATA=1`; файлы стратегий остаются |
| | `agent-login` / `api M= P= BODY=` / `agent-logout` | вход агента: человек в терминале вводит логин и пароль, в `.agent-session` (600) — вход, не пароль / запрос агента в API установки этим входом / закрыть вход агента. Из хаба — в сервер по HTTPS: адрес кабинета `APP_URL` в `.env.local` |
| LOOP | `validate` / `doctor` / `check` | syntax+tpl+.env coverage / live preflight / validate+doctor+plan-check+project-check |
| SHIP | `ship MSG="..."` | commit + check + push + (на main) ssh-deploy. Канон |
| | `deploy` / `render` | server-side: git pull → render → compose up --wait / envsubst для `*.tpl` |
| OPS | `ps` / `logs SVC=` / `restart SVC=` / `recreate SVC=` / `build SVC=` | статус / логи / рестарт / пересоздать (подхват нового значения `.env` или тега) / сборка образа сервиса |
| | `bump SVC= TAG=` | бамп image-тега: правит `<SVC>_TAG` в `.env` на VPS, миграции init-контейнером `<svc>-migrate` нового тега, force-recreate с зависимостями, ждёт healthy; отказ — возврат на прежний тег; `site` — и allowlist ботов. Единственный канон бампа |
| | `migrate SVC= CMD=` | миграции init-контейнером `<svc>-migrate` разовым запуском: `CMD` — `version`, `up` или `down`, `TAG=` — образ другого релиза; откат релиза с миграцией приложения — `down`, затем `bump` на прежний тег |
| | `backup` / `restore-pg SNAPSHOT=` | one-shot backup / restore postgres из restic |
| | `allowlist` | allowlist ботов в CrowdSec: сети вендоров по `ai-bots.sources` и `robots.txt` сайта |
| | `accept SVC=site` / `accept SVC=frontend` | приёмка после деплоя машиной. Сайт: смок edge и сайта, адрес, методы, заголовки, форма, UA-проба, журнал, отказ WAF; профиль среды — у контейнера. Кабинет: запуск без привилегий, смок `-- frontend --`, адрес, заголовки, один origin с API |
| INTEL | `status` / `search Q= [P=]` | cockpit-сводка / поиск по compose+configs+scripts+docs |
| PROVISION | `new-env` | bootstrap `.env` на чистом VPS |
| SETUP | `setup` | git-хуки (commit-msg + pre-commit) + PyYAML для frontmatter-проверки |
| META | `plan-check` / `project-check` | структура планов / инфра-слой `docs/project/` (stack + сервисы) |
| | `bots-sources` | печать реестра ботов соседа `<org>/site` → `configs/crowdsec/ai-bots.sources` |

Произвольная команда на VPS — `bash scripts/tools/ssh.sh exec '<command>'` (одной строкой в
кавычках; задокументированное исключение make-first — make-слой ломает вложенные кавычки,
см. rule `.claude/rules/make-first.md § SSH`).

## Карта: где что

| Тема | Где |
|---|---|
| Архитектура, сети, профили, non-goals | `docs/reference/architecture.md` |
| Инфра-слой проекта (stack + карта сервисов + service-doc'и) | `docs/project/README.md` (вход для `/init-project` + `/de-template`) |
| Экосистема: карта репо, флоу, резолв сиблингов, контракт сервис-репо ↔ хаб, handoff-блок релиза | `docs/reference/ecosystem.md` |
| Корень проекта из шаблона `harness-template`: карта проекта `CLAUDE.md`, общие настройки сессии, `local/`; как сессия корня видит репо | `docs/reference/project-root.md` |
| Продуктовый контекст (vision/surfaces) | соседний `<org>/strategy` (форк `business-strategy-template`), читается cross-repo |
| Per-env `.env`-контракт, multi-env, профили | `.claude/rules/multi-env.md` |
| Compose-инварианты сервиса | `.claude/rules/compose-and-services.md` |
| Edge: роутеры и middleware Traefik, журнал доступа, CrowdSec | `.claude/rules/traefik-routing.md` + `docs/reference/architecture.md` |
| Секреты и `.env` | `.claude/rules/secrets-and-env.md` |
| Онбординг / путь потребителя | `docs/getting-started.md` |
| Runbook / инциденты | `docs/reference/runbook.md` |

## Стиль

- **make-first.** Все операции — через `make <verb>` (`make help`); скрипты за таргетами напрямую
  не дёргаем. Raw-`docker` — только legit-исключения (restic/cscli/mcli/ls через `docker exec`,
  throwaway в DR, explanatory deploy.sh-внутренности). Канон и список исключений — rule `.claude/rules/make-first.md`.
- **YAML 2-space indent**, без табов.
- **Image закреплён конкретной версией.** `:latest` запрещён — конвенция, ловится `make validate`.
  Бампаемые теги параметризуются `${<SVC>_TAG}` из `.env` и меняются **только** через
  `make bump`.
- **Каждый сервис имеет** `restart`, `healthcheck`, `container_name`, явный `networks`.
- **Public сервисы** в `proxy` сети + Traefik labels с `crowdsec@file` middleware.
- **Comments — только когда WHY неочевидно.** Не пересказывай YAML.
- **Любой `${VAR}`** в compose/configs обязан быть в `.env.example` с комментарием как сгенерировать,
  а `${VAR}` модели локальной установки — ключом в `render_env` (`scripts/local.sh`).

## Git workflow

- **Conventional Commits** — git-хук `commit-msg` блокирует невалидные. Типы: `feat`, `fix`,
  `refactor`, `docs`, `test`, `chore`, `meta`, `perf`.
- Линейная история, push в main напрямую (solo-flow) — или в ветку → PR в Gitea → merge.
- `make ship MSG="..."` — единственный канон: commit + `make check` (красный → пуш отменён) +
  push + (на main) ssh-deploy. На чистом дереве MSG необязателен.
- Хуки ставятся `make setup`.

## Границы

### Делать всегда
- Перед claim «готово» — `make check` (validate + doctor + plan-check + project-check); после деплоя — `make ps`.
- После выкатки сайта — `make accept SVC=site`. Другая версия реестра в строке `AI-BOTS` его handoff —
  `make bots-sources` и `make allowlist`; allowlist первого релиза и новой политики `robots.txt` строит сам
  `make bump SVC=site` (порядок — `docs/reference/ecosystem.md § Handoff-блок релиза`).
- После выкатки кабинета — `make accept SVC=frontend`.
- Любая новая `${VAR}` в compose/configs — в `.env.example` сразу, а у модели локальной установки — и в
  `render_env` (`scripts/local.sh`): её держит `make validate` (`local model`), `.env` — `make doctor`.
- Бамп инфра-образа (литеральная версия в `compose/<svc>.yml`) — отдельным коммитом после явного OK;
  тег образа сервис-репо — `make bump`.

### Сначала спросить
- Traefik static-конфиг (`configs/traefik/traefik.yml.tpl` → рендерится в
  `configs/traefik/traefik.yml`) — глобальные изменения требуют рестарта Traefik.
- Вход локальной установки (`configs/traefik/local/`, порт в `compose.local.yml`): адрес шире
  `127.0.0.1` или `Host` кроме `localhost` открывают приложение другим устройствам и чужим страницам.
- `containers/backup/` или `compose/backup.yml` — риск потери restore-points.

### Не делать никогда
- `--no-verify` / `--no-gpg-sign`, `git push --force`, `docker volume rm` / `down -v` —
  блокирует `permissions.deny` в `.claude/settings.json`.
- Commit `.env*`, rendered-конфигов, `*.pem`, `*.key`. Image-теги `:latest`.
- Inline-значения секретов в compose/`configs/` — только `${VAR}` из `.env`.

## Auto-memory

Автопамять Claude в проекте **отключена**: всё, что должно пережить сессию, фиксируется в репо
под git — видно команде, ревьюится, воспроизводимо.

| Что | Куда |
|---|---|
| Постоянные правила/предпочтения для агента | `CLAUDE.md` или `.claude/rules/<topic>.md` |
| Архитектурные решения / «почему» | `docs/reference/architecture.md` (inline, present-state) |
| Активные задачи / план работ | `.claude/plans/` (`<slug>.md` + `backlog.md`) |
| Reference на внешние системы | `docs/reference/{architecture,ecosystem,runbook}.md`, `docs/getting-started.md` |
| Креды | вне git: `.env` на VPS, `.env.local` на рабочей станции (rule `env-local`) |

Технически: `autoMemoryEnabled: false` + `permissions.deny` на `Edit(**/.claude/projects/**/memory/**)`
в `.claude/settings.json`. Если правила «забываются» между сессиями — значит недо-зафиксированы в
репо; перенеси в `CLAUDE.md` / `.claude/rules/`.

## Forward-only

Любой текст в репо описывает **только текущее состояние / намерение** — не «было/стало».
История — в `git log` + Conventional Commits. Полное правило — `.claude/rules/forward-only.md`.
