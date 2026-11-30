---
id: project.backend
kind: service
subtype: backend
hosting: here
name: backend
status: draft
---

# Service — backend

## Hosting

here — контейнер в этом репо, код — `stit-core-app/backend` (форк go-backend-template, `../backend`).
Профиль `backend` (`compose/backend.yml`): с ним идут init-контейнер миграций `backend-migrate` и шина
`nats` (`compose/nats.yml`). Образ — из registry сервис-репо.

## Identity

- Образ `${REGISTRY_HOST}/${PROJECT_NAME}/backend:${BACKEND_TAG}` и `backend-migrate` того же тега;
  registry — GHCR (`ghcr.io/stit-core-app/backend`), образы amd64 и arm64. Тег — в `.env`, выкатка —
  `make bump SVC=backend TAG=<tag>`.
- В образе рядом с бинарём — утилиты слоёв методов и печать PDF подготовки: Python 3.11+ с PyYAML и
  jsonschema, git и Chromium. Образ не distroless.
- `container_name: backend`, порт 8080, healthcheck — сам бинарь (`/app healthcheck`, `GET /health`).
- Сети `proxy` и `backend-net`; зависит от `postgres` (сервис `db`), `nats` (JetStream) и успешного
  `backend-migrate`.
- Пользователь кабинета один (`analyst`): вход по логину и паролю, учётную запись заводит команда
  `seed-admin` образа.

## Secrets

- `JWT_SECRET` и `AUDIT_RETENTION_DAYS` — по `.env.example`, значения — в `.env` среды.
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — общие с сервисом `db`, из них собирается
  `PG_DSN`.
- Остальные ключи — по `.env.example` форка бэкенда и handoff его релиза (project-specific `${VAR}`,
  стримы `NATS_JS_STREAM_NAMES`). Логин и пароль аналитика в `.env` и git не попадают: их принимает
  `seed-admin`.

## Route

- `api.${DOMAIN}` — роутер `backend`, middleware `crowdsec@file`, `secure-headers@file`,
  `rate-limit@file`, порт 8080: API для агента (поверхность `agent-api`) и других клиентов.
- `/api` адреса кабинета `app.${DOMAIN}` — роутер `frontend-api` в `compose/frontend.yml` (один
  origin); тот же адрес — в `HTTP_CORS_ORIGINS`.

## Generates

- `COMPOSE_PROFILES += backend` (выводится из subtype).
- `compose/backend.yml` и `compose/nats.yml` — keep; секция `backend` в `.env.example` — keep.
- `environment:` бэкенда — по `.env.example` форка и handoff его релиза: стримы доменов методов в
  `NATS_JS_STREAM_NAMES`, project-specific `${VAR}` с декларацией в `.env.example`.
- Образ сервис-репо: cross-repo next-step — форк `stit-core-app/backend` в `../backend`, его `/release`
  (образ в GHCR, amd64 и arm64), здесь первый тег `make bump SVC=backend TAG=<tag>` — раньше кабинета.
