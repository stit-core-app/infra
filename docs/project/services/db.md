---
id: project.db
kind: service
subtype: datastore
hosting: here
name: db
status: draft
---

# Service — db

## Hosting

here — движок в этом репо: Postgres, профиль `postgres` (`compose/postgres.yml`). База бэкенда:
карты и разборы методов, подготовка к встречам, общий контекст, учётная запись и подключения
проектов.

## Identity

- Образ — движок с закреплённой версией `postgres:17.9-alpine`.
- `container_name: postgres`, healthcheck — `pg_isready` по `POSTGRES_USER` и `POSTGRES_DB`.
- Том `postgres-data`; конфиг `configs/postgres/postgresql.conf`, первичная инициализация —
  `configs/postgres/init.sql`.
- Сеть — только `backend-net`, порт наружу не публикуется.

## Secrets

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — секция профиля `postgres` в `.env.example`;
значения — в `.env` среды, в git не попадают.

## Route

_internal_ — только `backend-net`, порт 5432; клиент — `backend` и `backend-migrate` (`PG_DSN`).

## Generates

- `COMPOSE_PROFILES += postgres` (datastore postgres).
- `compose/postgres.yml`, `configs/postgres/` и секция `postgres` в `.env.example` — keep.
- Бэкап базы не включается: профиль `storage` с restic не выводится (политика — `stack § Backup`).
