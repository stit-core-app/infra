---
id: project.<name>
kind: service
subtype: <backend|frontend|datastore|infra>
hosting: <here|external>
name: <name>
status: draft
---

# Service — <name>

## Hosting
<here — контейнер в этом репо (compose/<name>.yml, профиль), даже когда код живёт в своём репо: бэкенд
`<org>/backend` (профиль `backend`, `compose/backend.yml`), кабинет `<org>/frontend` (профиль `frontend`,
`compose/frontend.yml`) и сайт `<org>/site` (Node-сервис на корневом домене, профиль `site`, `compose/site.yml`) —
here, образ из registry. external — чужой хостинг (SaaS, соседний проект), здесь только роут/контекст. Какой
профиль COMPOSE_PROFILES активирует.>

## Identity
<Что это: образ сервис-репо (`${REGISTRY_HOST:-git.stit.tech}/${PROJECT_NAME}/<name>:${<NAME>_TAG}`,
тег — в `.env`, выкатка `make bump`) или движок с закреплённой версией (postgres 17 / minio).
container_name, mem_limit (согласованный с внутренним потолком памяти рантайма), healthcheck (path/команда), сети (proxy / backend-net). Бэкенд: порт 8080, healthcheck —
`/app healthcheck` (образ distroless), init-контейнер миграций `<name>-migrate`, `proxy` + `backend-net`. Кабинет:
порт 8080, проба — HEALTHCHECK образа (`/healthz`), корень только для чтения и без привилегий, только `proxy`.
Сайт: порт 3000, healthcheck `/healthz` (контейнер и сервис Traefik), только `proxy`.>

## Secrets
<Какие `${VAR}` нужны в .env: секция .env.example (postgres: POSTGRES_*;
storage: MINIO_*/...) или project-specific имена. `N/A` если секретов нет.>

## Route
<Публичный ли: сабдомен (`<name>.${DOMAIN}`), traefik router + crowdsec@file middleware. Или
internal (только backend-net) → `_internal_`. Порт. Сайт: корень `${DOMAIN}`, `www` — 301 на корень
(роутер с сервисом `noop@internal`), форма и `/_image` — свои роутеры (rule `traefik-routing`). Кабинет:
`app.${DOMAIN}`, `/api` его адреса — роутер на сервис `backend` (один origin, адрес — и в `HTTP_CORS_ORIGINS`).>

## Generates
<Что de-template родит/изменит в инфре из этого артефакта:
- COMPOSE_PROFILES += <profile> (выводится из subtype)
- compose/<name>.yml — keep, остальные неиспользуемые pruned
- секция переменных сервиса в .env.example — keep
- traefik labels / dynamic route (если public)
- образ сервис-репо: cross-repo next-step — форк `<org>/<repo>`, его `/release`, здесь первый тег
  `make bump SVC=<name> TAG=<tag>`
- для external: cross-repo next-step (что завести на чужом хостинге)>
