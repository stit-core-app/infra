---
id: project.frontend
kind: service
subtype: frontend
hosting: here
name: frontend
status: draft
---

# Service — frontend

## Hosting

here — контейнер в этом репо, код — `stit-core-app/frontend` (форк spa-frontend-template,
`../frontend`). Кабинет карт — поверхность `web` рода `app` из `stit-core-app/strategy`. Профиль
`frontend` (`compose/frontend.yml`), образ — из registry сервис-репо.

## Identity

- Образ `${REGISTRY_HOST}/${PROJECT_NAME}/frontend:${FRONTEND_TAG}`; registry — GHCR
  (`ghcr.io/stit-core-app/frontend`), образы amd64 и arm64. Тег — в `.env`, выкатка —
  `make bump SVC=frontend TAG=<tag>`.
- `container_name: frontend`, порт 8080, проба — HEALTHCHECK образа (`GET /healthz`).
- Корень только для чтения, запись — в `tmpfs` `/tmp`, без привилегий (`cap_drop: ALL`,
  `no-new-privileges`).
- Сеть — только `proxy`.

## Secrets

Секретов нет. Ключи env — по контракту образа: `FRONTEND_SENTRY_DSN` (необязательный) и `ENV`.

## Route

`app.${DOMAIN}`, порт 8080:

- роутер `frontend` — `GET` и `HEAD`, middleware `crowdsec@file`, `rate-limit@file`,
  `secure-headers@file`, `retry@file`;
- роутер `frontend-api` — `/api` и его подпути на сервис `backend` (один origin, без CORS), middleware
  `crowdsec@file`, `secure-headers@file`, `rate-limit@file`; адрес — и в `HTTP_CORS_ORIGINS` бэкенда.

## Generates

- `COMPOSE_PROFILES += frontend` (кабинет `stit-core-app/frontend`, род `app`).
- `compose/frontend.yml` — keep; переменные кабинета в `.env.example` (`FRONTEND_TAG`,
  `FRONTEND_SENTRY_DSN`) — keep.
- Образ сервис-репо: cross-repo next-step — форк `stit-core-app/frontend` в `../frontend`, его
  `/release` (образ в GHCR, amd64 и arm64), здесь первый тег `make bump SVC=frontend TAG=<tag>` после
  бэкенда, затем приёмка `make accept SVC=frontend`.
