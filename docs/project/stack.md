---
id: project.stack
kind: stack
name: stack
status: draft
---

# Stack — инфра stit-core-app

Cross-cutting инфры stit-core-app + **карта сервисов** (авторитетный инвентарь, из которого
`de-template` выводит `COMPOSE_PROFILES`) + среды. Продуктовый контекст (Problem / Users / surfaces)
живёт в соседнем `stit-core-app/strategy` (`docs/projects/xpm-app/`) — здесь не дублируется,
читается cross-repo.

## Service map

Одно приложение на все методы stit: кабинет карт и API для агента — один бэкенд, его база и один
кабинет. Сайта, бота и мобильного приложения у продукта нет, объектное хранилище не нужно: материалы
заказчика лежат в его стратегии.

| name | subtype | hosting | repo / source | назначение |
|---|---|---|---|---|
| backend | backend | here | `stit-core-app/backend` (форк go-backend-template, `../backend`) | API кабинета и агента (поверхность `agent-api`): карты методов, подготовка к встречам, общий контекст, выгрузка слоёв в стратегию заказчика |
| db | datastore | here | — (postgres в этом репо) | Postgres 17 — база бэкенда; собирается из выгрузки слоёв в стратегии заказчика |
| frontend | frontend | here | `stit-core-app/frontend` (форк spa-frontend-template, `../frontend`) | кабинет карт (поверхность `web` рода `app`) на `app.<домен>`, его `/api` — бэкенду |

## Domains

Корневой `DOMAIN` задаёт `.env` на VPS серверной среды (`make new-env`), в git значение не
попадает; серверной среды и домена у проекта нет. Имена на сервере:

- `app.${DOMAIN}` — кабинет (`frontend`), `/api` того же адреса — `backend` (один origin);
- `api.${DOMAIN}` — `backend` для агента и других клиентов API;
- корень `${DOMAIN}` — заглушка `landing` фундамента: сайта у продукта нет.

`s3.` и `minio.` не нужны — хранилища в карте нет. Сертификаты — Let's Encrypt HTTP-01:
`ACME_EMAIL` и `ACME_CASERVER` — в `.env` на VPS, A-записи `app.` и `api.` — на IP VPS среды.
Локальная установка домена и сертификатов не имеет (см. Environments).

## Edge

Traefik v3 + CrowdSec — фундамент шаблона без кастомных роутеров и middleware:

- `app.${DOMAIN}` — `crowdsec@file`, `rate-limit@file`, `secure-headers@file`, `retry@file`; только
  `GET` и `HEAD` — кабинету;
- `/api` адреса кабинета — `crowdsec@file`, `secure-headers@file`, `rate-limit@file`, сервис `backend`;
- `api.${DOMAIN}` — `crowdsec@file`, `secure-headers@file`, `rate-limit@file`.

Allowlist ИИ-ботов (`ai-bots.sources`) не нужен: индексируемого сайта нет, кабинет и API — за входом.

## Networks

Single-host: всё на одном хосте. Сети шаблона — `proxy` (наружу через Traefik) и `backend-net`
(internal):

- `traefik`, `frontend` — `proxy`;
- `backend` — `proxy` и `backend-net`;
- `postgres`, `nats`, `backend-migrate` — только `backend-net`, без портов наружу.

## Backup

Бэкап базы не включаем: профиль `storage` (restic + MinIO) в карте не нужен. Источник истины данных
приложения — выгрузка слоёв в репо стратегии заказчика (git): база собирается из неё заново. С базой
теряются подключения проектов, учётная запись, отметки последней записи и машинные находки без
решения — их возвращают повторный вход и проверка утилитой слоя. Пересмотр — когда в базе появятся
данные, которых нет в выгрузке, или приложение встанет на сервер для нескольких пользователей.

## Observability

Сверх фундамента ничего: логи — `docker logs`, журнал доступа Traefik — `/var/log/traefik/access.log`
(его читает CrowdSec). Смок `make status` — хост, контейнеры, edge, кабинет (liveness, `/` через edge,
API кабинета). Метрик и трейсов нет: телеметрия бэкенда выключена (`OTEL_SDK_DISABLED`), коллектора
в стеке нет.

## Environments

- **Локальная установка** — основная среда: одна на компьютер аналитика, один пользователь, те же
  образы и compose-файлы. Вход слушает только 127.0.0.1, без Let's Encrypt, CrowdSec и заглушки
  корня; `/api` — бэкенду, остальное — кабинету. Первый `make up` спрашивает папку проектов, логин и
  пароль и сам создаёт секреты. Это отход от фундамента шаблона: стек шаблона живёт на VPS.
- **Серверная среда** — когда проект разворачивают на сервере студии или заказчика: свой VPS на
  `ENV`, домен и сертификаты — по Domains, секреты профилей — в `.env` на VPS.

## Generates

- `COMPOSE_PROFILES` — выводится из Service map (subtype + hosting); фрагменты и секции
  `.env.example` профилей без строки в карте (`site`, `storage` с бэкапом) прунит `/de-template`.
- `configs/traefik/dynamic/*` — без изменений: роутеров и middleware сверх шаблона нет.
- `DOMAIN` в `.env.example` — образцовое значение шаблона; значение среды — `make new-env` на VPS.
- ACME next-step: `ACME_EMAIL` / `ACME_CASERVER` в `.env` на VPS серверной среды.
- `REGISTRY_HOST` — реестр образов GitHub (GHCR), образы amd64 и arm64: `ghcr.io/stit-core-app/<svc>`
  при `PROJECT_NAME=stit-core-app`.
- Строки с образом сервис-репо (`backend`, `frontend`): cross-repo next-step — форки
  `stit-core-app/backend` и `stit-core-app/frontend`, их `/release`, первый тег — `make bump`,
  бэкенд раньше кабинета.
