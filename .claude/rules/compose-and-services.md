---
name: compose-and-services
description: "Инварианты compose-фрагментов и ресурсная гигиена — один сервис на файл, закреплённые образы, обязательные restart/healthcheck/container_name/mem_limit/networks, секреты через .env, проверка живого рантайма и логов без тихих WARN/ERROR. Грузится при правке compose/ и docker-compose.yml."
paths:
  - "compose/*.yml"
  - "docker-compose.yml"
---

# Compose, сервисы и ресурсная гигиена

## Топология и сети

Корневой `docker-compose.yml` задаёт только сети и общие тома. Сервисы живут в отдельных файлах
`compose/<service>.yml` (один сервис или тесная пара «сервис + init-контейнер» на файл) и собираются
в `Makefile` через `COMPOSE_ARGS`.

| Сеть | `internal` | Кто подключён |
|---|---|---|
| `proxy` | нет | `traefik`, `crowdsec`, публичные сервисы (`backend`, `frontend`, `site`, `landing`, `minio`) и `backup` (выход во внешний S3) |
| `backend-net` | **да** | `postgres`, `nats`, `backend`, `backend-migrate`, `minio`, `minio-init`, `backup` |

Внутренний сервис без внешнего трафика подключается только к `backend-net`. Публичный сервис с
доступом к БД — к `proxy` и `backend-net`; публичный сервис без данных стека (`site`, `frontend`,
`landing`) — только к `proxy`.

Сеть `backend-net` помечена `internal: true` (входящий NAT для `ports:` в ней не работает). При этом
любой сервис с включённым Traefik-роутером **не публикует `ports:`** и не использует
`network_mode: host` — иначе трафик пойдёт мимо `crowdsec@file` и лимитов edge (`make validate`
отклонит такой конфиг).

## Обязательные поля каждого сервиса

- `image` с **закреплённой версией** или digest (`:latest` и теги без версии запрещены).
- `container_name`, совпадающий с ключом сервиса.
- `restart: unless-stopped` (у одноразового init-контейнера — `restart: "no"`).
- `mem_limit` — **явный лимит памяти у каждого контейнера** (и постоянного сервиса, и одноразового
  init-контейнера), согласованный с внутренними лимитами рантайма (`shared_buffers` в
  `postgresql.conf`, `--max-old-space-size` у Node, кеш `restic`), без бесконтрольного спавна
  тяжёлых фоновых процессов. Секция `deploy.resources` не используется (`replicas` несовместимы с
  `container_name`); лимиты задаются ключами `mem_limit` и при необходимости `cpus`.
- `healthcheck` — команда внутри контейнера по контракту образа либо `HEALTHCHECK` самого образа (в
  этом случае в `compose` задаются только интервалы; у одноразовых init-контейнеров пробы нет).
  Ключ `healthcheck.start_interval` требует Docker Engine ≥ 25 (`make doctor`, строка `docker engine`).
- `networks` — явный список сетей; при использовании именованных томов — объявление в `volumes:`.

## Профили контейнеров по ролям

- **Статика без привилегий (`compose/frontend.yml`, кабинет):** `read_only: true`, `tmpfs: [/tmp]`,
  `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, процесс в образе не от `root`; проба
  берётся из `HEALTHCHECK` образа (`GET /healthz`), `compose` задаёт частоту (`start_interval: 1s`);
  свойства живого контейнера проверяет `make accept SVC=frontend`.
- **Одноразовый init-контейнер миграций (`backend-migrate` в `compose/backend.yml`):** имя строго
  `<svc>-migrate`, тот же тег `${<SVC>_TAG}`, `restart: "no"`, без `healthcheck`. Основной сервис
  ждёт его через `depends_on` с `condition: service_completed_successfully`; `make bump` запускает
  его до пересоздания основного контейнера, а смоук не считает завершившийся с кодом `0`
  init-контейнер аварийным.
- **Node-сервис со штамповкой origin (`compose/site.yml`, сайт):** `init: true`, без `read_only` и
  без `user:` (entrypoint при старте пишет `SITE_URL` в `/app/dist/client`), `stop_grace_period`
  выше таймаута дренажа образа (20 с > 15 с), `NODE_OPTIONS: --max-old-space-size` ≈ 75 % от
  `mem_limit` (384 при `512m`), `healthcheck` и на контейнере, и на `loadbalancer.healthcheck`
  Traefik. Опциональные ключи профиля задаются с пустым умолчанием `${VAR:-}`, чтобы выключенный
  профиль не ломал `docker compose config`.

## Секреты, пересоздание и бэкапы

- Все секреты передаются через `${VAR}` в `environment:` из серверного `.env` и обязательно
  декларируются в `.env.example` (`.claude/rules/secrets-and-env.md`).
- Docker фиксирует `environment` в момент **создания** контейнера: после смены `.env` используй
  `make deploy` или `make recreate SVC=<svc>` (`make restart` окружение не обновляет). Изменения
  смонтированных конфигов `configs/{traefik,crowdsec,postgres}/` `deploy.sh` отслеживает по git-дифу
  от `refs/deploy/ok` и перезапускает нужный сервис сам.
- Контейнер `backup` архивирует только PostgreSQL (`pg_dumpall` → `restic`). Именованные тома других
  сервисов в бэкап автоматически не входят — при необходимости расширяй `containers/backup/backup-now`.

## Выкатка образов и дотошная проверка рантайма

- **Инфра-образы** (Traefik, CrowdSec, Postgres, Silo, NATS) закреплены литеральной версией в
  `compose/<svc>.yml` и обновляются отдельным коммитом после согласования.
- **Образы сервисных репо** (`${REGISTRY_HOST:-git.stit.tech}/${PROJECT_NAME}/<svc>:${<SVC>_TAG}`)
  обновляются строго через `make bump SVC=<svc> TAG=<tag>`: команда правит `.env` на VPS, гоняет
  `<svc>-migrate`, пересоздаёт сервис с зависимостями и ждёт `healthy` (при отказе возвращает старый
  тег). Порядок отката с миграциями — в `docs/reference/runbook.md`.
- **Дотошность после правки и выкатки:** прогони `make validate` / `make check` локально, а на живом
  стенде или VPS проверь реальный старт и рестарт контейнера (`make ps`), граничные режимы (пустой
  необязательный ключ, приёмку `make accept SVC=site|frontend`) и логи `make logs SVC=<svc>` — в них
  не должно оставаться тихих `WARN`, `ERROR` или циклов повторных подключений.
