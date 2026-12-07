---
name: multi-env
description: "Проектная сторона multi-env контракта — один VPS на серверную среду со своим .env, таблица профилей COMPOSE_PROFILES, порядок их активации и модель локальной установки ENV=local. Грузится при работе с .env*, compose/*.yml, compose.local.yml, scripts/local.sh и ansible-онбордингом."
paths:
  - ".env*"
  - "compose/*.yml"
  - "compose.local.yml"
  - "scripts/local.sh"
  - "ansible/roles/stit-onboard/**"
---

# Multi-environment и локальная установка

Каждая серверная среда проекта (`dev`, `staging`, `prod`) разворачивается на **отдельном физическом
VPS** из репозитория `stit-core-app/infra`, со своим значением `ENV` и собственным файлом `.env`.
Среда не конвертируется на месте: добавление среды — подготовка нового сервера через `/bootstrap-vps`.
Механика хранения секретов, форма строк `.env`, рендер `*.tpl` и ротация описаны в
`.claude/rules/secrets-and-env.md`.

## Базовый стек на VPS (всегда включён)

На новом VPS достаточно сгенерировать базовый `.env` и выкатить стек:

```bash
make new-env   # PROJECT_NAME, ENV, DOMAIN, ACME_EMAIL (+ ROBOTS_POLICY по ENV, HOST_ROLE=all)
make ship      # поднимает traefik + crowdsec + landing
```

Ключ `CROWDSEC_BOUNCER_API_KEY` регистрируется автоматически при первом старте. Остальные сервисы
закрыты профилями `compose` и не запускаются, пока оператор не заполнит их переменные в `.env` и не
добавит профиль в `COMPOSE_PROFILES`.

## Профили `COMPOSE_PROFILES` на VPS

| Профиль | Сервисы | Что заполнить в `.env` (по `.env.example`) |
|---|---|---|
| *(всегда включён)* | `traefik`, `crowdsec`, `landing` | identity (`PROJECT_NAME`, `ENV`, `DOMAIN`) и `ACME_*` |
| `postgres` | `postgres` | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` |
| `storage` | `minio`, `minio-init`, `backup` | `MINIO_*`, `APP_S3_*`, `BACKUP_S3_*`, `RESTIC_*`, `BACKUP_AWS_*` (на одном хосте требует `postgres`) |
| `backend` | `backend`, `backend-migrate`, `nats` | `JWT_SECRET`, `AUDIT_RETENTION_DAYS`, `BACKEND_TAG` (требует `postgres`) |
| `frontend` | `frontend` (кабинет на `app.${DOMAIN}`) | `FRONTEND_TAG` (`FRONTEND_SENTRY_DSN` — по желанию; API кабинета требует `backend`) |

При использовании внешнего реестра образов дополнительно задаётся `REGISTRY_HOST` (по умолчанию
`git.stit.tech`; для публичных образов `stit-core-app` в GHCR — `ghcr.io`).

## Порядок активации профилей на VPS

1. Оператор переносит секцию профиля из `.env.example` в `.env` на VPS, генерирует секреты
   (`openssl rand`) и добавляет имя профиля в `COMPOSE_PROFILES`.
2. **Движки (`postgres`, `storage`)** поднимаются командой `make ship` (или `make deploy` на VPS).
3. **Сервисы кода (`backend`, `frontend`)** включаются первым тегом сразу после добавления профиля в
   `COMPOSE_PROFILES`: `make bump SVC=<svc> TAG=vX.Y.Z`, после чего для кабинета выполняется приёмка
   `make accept SVC=frontend` и проверяются логи `make logs SVC=<svc>` на отсутствие тихих
   `WARN`/`ERROR`. Полный чеклист первого релиза — в `docs/reference/ecosystem.md § Handoff-блок релиза`.

## Локальная установка — `ENV=local`

Приложение на компьютере человека, одна установка на компьютер (`make up` и `make down`):

- **Имя среды занято.** По `ENV=local` вербы и проверки узнают локальную установку (`make new-env` с
  ним отказывает). Серверные вербы (`deploy`, `render`, `build`, `bump`, `backup`, `allowlist`,
  `accept`, `restore-pg`) на установке отказывают; `ps`, `logs`, `restart`, `recreate` и `migrate`
  работают с её моделью. Бэкенду передаётся `APP_ENV=prod`.
- **Модель стека** — фрагменты из `scripts/local.sh` (`FRAGMENTS`), поверх них `compose.local.yml` и
  последним файл папки проектов: вход строго на `127.0.0.1` по HTTP (`Host: localhost`), без Let's
  Encrypt, CrowdSec, заглушки корня, хранилища, бэкапа и docker-сокета. Маршруты заданы файлом
  `configs/traefik/local/`. Бэкенд работает от `LOCAL_UID:LOCAL_GID` человека; встроенный проект
  хранится в `./app-data` (`0750`). Инварианты модели удерживает `local rules` в `make validate`.
- **Папка проектов** — два режима в `scripts/local.sh files` по наличию `projects.local.yml`:
  - **стратегии по одной** (`projects.local.yml` есть, создаётся пустым первым `make up`): каждый
    подключённый форк монтируется отдельно по своему пути на запись (`make strategy-add` /
    `make strategy-remove`, скилл `connect-strategies`, `scripts/strategies.py`);
  - **папка целиком** (`projects.local.yml` нет): `compose.local.folder.yml` монтирует
    `LOCAL_PROJECTS_DIR`; перевод на стратегии по одной — `make strategy-add … SWITCH=1`.
- **Имена и версии образов.** Контейнеры, сети и тома несут префикс `PROJECT_NAME`. Публичные образы
  GHCR (`ghcr.io/stit-core-app/*`) закреплены с тегом прямо в `compose.local.yml` (у `backend`,
  `backend-migrate` и `backend-seed-admin` тег един). Ключи `.env` задаёт `render_env` в
  `scripts/local.sh` (контролируют `local model` и `make doctor`).
- **Жизненный цикл и агент.** Первый `make up` запрашивает логин и пароль и создаёт учётную запись
  разовым `backend-seed-admin` (`make password` меняет пароль и отзывает сессии). `make update`
  выполняет `git pull --ff-only` и `make up`; `make rebuild` пересобирает базу из файлов стратегий с
  резервной копией `<POSTGRES_DB>_before_rebuild`; `make uninstall` удаляет контейнеры, тома, `.env`,
  `projects.local.yml` и `.agent-session` (образы — только с `IMAGES=1`, `app-data` — с `APP_DATA=1`).
  Сессию агента открывает `make agent-login` (`.agent-session`, права `600`, вне папок проектов),
  запросы — `make api`, отзыв — `make agent-logout`.
