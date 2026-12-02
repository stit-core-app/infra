---
id: project.backend
kind: service
subtype: backend
hosting: here
name: backend
status: stable
---

# Service — backend

## Hosting

here — контейнер в этом репо, код — `stit-core-app/backend` (форк go-backend-template, `../backend`).
Профиль `backend` (`compose/backend.yml`): с ним идут init-контейнер миграций `backend-migrate` и шина
`nats` (`compose/nats.yml`). Образ — из registry сервис-репо. Отличия локальной установки —
`compose.local.yml`.

## Identity

- Образ `${REGISTRY_HOST}/${PROJECT_NAME}/backend:${BACKEND_TAG}` и `backend-migrate` того же тега;
  registry — GHCR (`ghcr.io/stit-core-app/backend`), образы linux/amd64 (arm64 — бэклог бэкенда
  `ghcr-images`). На сервере тег — в `.env`, выкатка — `make bump SVC=backend TAG=<tag>`; у локальной
  установки образы с тегом закреплены в `compose.local.yml`.
- Образ — distroless python3 (Debian 13, Python 3.13) без shell, pip, git и Chromium: в нём `/app`,
  `/seed-admin` и утилита слоя КПО `/opt/layer-tools` с PyYAML и jsonschema. Пользователь образа —
  65532:65532, другой `user` — с группой не 0. PDF подготовки печатает кабинет браузером.
- `container_name: backend` (локально — `stit-core-app-backend`), порт 8080, healthcheck — сам бинарь
  (`/app healthcheck`, `GET /health`).
- Корень только для чтения, запись — в `tmpfs` `/tmp`, без привилегий (`cap_drop: ALL`,
  `no-new-privileges`).
- Локально процесс работает от UID и GID человека, домашняя папка — `/tmp`. Папка проектов
  (`PROJECTS_DIR`) смонтирована только на чтение по тому же пути, что у человека: файлов карт бэкенд не
  пишет. Коммиты в стратегии делает человек или его агент; git и хуки проекта бэкенд не запускает.
- Сети `proxy` и `backend-net`; зависит от `postgres` (сервис `db`), `nats` (JetStream) и успешного
  `backend-migrate`.
- Пользователь кабинета один (`analyst`): вход по логину (почта) и паролю. Регистрация закрыта,
  подтверждения почты нет — почтовый сервер не нужен. Учётную запись заводит `make up` разовым
  контейнером `backend-seed-admin`: образ бэкенда, команда `/seed-admin`. Повторный запуск с тем же
  логином задаёт пароль заново, снимает блокировку и закрывает все сессии, с другим логином — отказ.
- `APP_ENV` — не `dev`: cookie входа — с `Secure`, и на `http://localhost` тоже (Chrome и Firefox;
  Safari не проверен). `JWT_AUDIENCE` — `backend`, `HTTP_TRUST_PROXY_HOPS` — `1`: перед бэкендом
  один Traefik.

## Secrets

- `JWT_SECRET` и `AUDIT_RETENTION_DAYS` — по `.env.example`, значения — в `.env` среды.
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — общие с сервисом `db`, из них собирается
  `PG_DSN`.
- Остальные ключи — по `.env.example` форка бэкенда и handoff его релиза (project-specific `${VAR}`,
  стримы `NATS_JS_STREAM_NAMES`). Логин и пароль аналитика в `.env` и git не попадают: разовый
  контейнер получает их из окружения `make up`, в базе остаётся хэш пароля.

## Route

- `api.${DOMAIN}` — роутер `backend`, middleware `crowdsec@file`, `secure-headers@file`,
  `rate-limit@file`, порт 8080: API для агента (поверхность `agent-api`) и других клиентов.
- `/api` адреса кабинета `app.${DOMAIN}` — роутер `frontend-api` в `compose/frontend.yml` (один
  origin); тот же адрес — в `HTTP_CORS_ORIGINS`.
- Локально адрес один — `http://localhost:${LOCAL_PORT}`: `/api` — роутер `frontend-api` в
  `configs/traefik/local/`, агент ходит туда же; этот же адрес — в `HTTP_CORS_ORIGINS`.

## Generates

- `COMPOSE_PROFILES += backend` (выводится из subtype).
- `compose/backend.yml` и `compose/nats.yml` — keep; секция `backend` в `.env.example` — keep.
- `environment:` бэкенда — по `.env.example` форка и handoff его релиза: стримы доменов методов в
  `NATS_JS_STREAM_NAMES`, project-specific `${VAR}` с декларацией в `.env.example`.
- Образ сервис-репо: cross-repo next-step — форк `stit-core-app/backend` в `../backend`, его `/release`
  (образ в GHCR, linux/amd64; в нём `/app` и `/seed-admin`). На сервере первый тег —
  `make bump SVC=backend TAG=<tag>`, раньше кабинета; для локальной установки — тег в
  `compose.local.yml`, один у `backend`, `backend-migrate` и `backend-seed-admin`.
