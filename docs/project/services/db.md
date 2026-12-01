---
id: project.db
kind: service
subtype: datastore
hosting: here
name: db
status: stable
---

# Service — db

## Hosting

here — движок в этом репо: Postgres, профиль `postgres` (`compose/postgres.yml`). База бэкенда:
карты и разборы методов, подготовка к встречам, общий контекст, учётная запись и подключения
проектов.

## Identity

- Образ — движок с закреплённой версией `postgres:17.9-alpine`.
- `container_name: postgres` (локально — `stit-core-app-postgres`), healthcheck — `pg_isready` по
  `POSTGRES_USER` и `POSTGRES_DB`.
- Том `postgres-data` (локально — `stit-core-app_postgres-data`); конфиг `configs/postgres/postgresql.conf`, первичная инициализация —
  `configs/postgres/init.sql`.
- Сеть — только `backend-net`, порт наружу не публикуется.

## Secrets

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` — секция профиля `postgres` в `.env.example`;
значения — в `.env` среды, в git не попадают. У локальной установки их создаёт первый `make up`;
пароль записан и в самой базе, правка одного `.env` его не меняет.

## Route

_internal_ — только `backend-net`, порт 5432; клиенты — `backend`, `backend-migrate` и разовый
`backend-seed-admin` локальной установки (`PG_DSN`).

## Generates

- `COMPOSE_PROFILES += postgres` (datastore postgres).
- `compose/postgres.yml`, `configs/postgres/` и секция `postgres` в `.env.example` — keep.
- Бэкап: у локальной установки его нет — база собирается из git стратегии. Профиль `storage` с restic
  остаётся в форке для сервера (политика — `stack § Backup`).
