---
id: project.stack
kind: stack
name: stack
status: stable
---

# Stack — инфра stit-core-app

Cross-cutting инфры stit-core-app + **карта сервисов** (авторитетный инвентарь, из которого
`de-template` выводит `COMPOSE_PROFILES`) + среды. Продуктовый контекст (Problem / Users / surfaces)
живёт в соседнем `stit-core-app/strategy` (`docs/projects/app/`) — здесь не дублируется,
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

Сервер — Traefik v3 + CrowdSec, фундамент шаблона без кастомных роутеров и middleware:

- `app.${DOMAIN}` — `crowdsec@file`, `rate-limit@file`, `secure-headers@file`, `retry@file`; только
  `GET` и `HEAD` — кабинету;
- `/api` адреса кабинета — `crowdsec@file`, `secure-headers@file`, `rate-limit@file`, сервис `backend`;
- `api.${DOMAIN}` — `crowdsec@file`, `secure-headers@file`, `rate-limit@file`.

Локальная установка — тот же Traefik со своим конфигом `configs/traefik/local/`: один вход `web` по
http, порт публикуется только на `127.0.0.1:${LOCAL_PORT}`; Let's Encrypt, CrowdSec, плагин bouncer,
журнал доступа и docker-сокет не нужны — роутеры описаны файлом. Правило — ``Host(`localhost`)``:
`/api` и его подпути — бэкенду, `GET` и `HEAD` остального — кабинету; заголовки — `local-headers`
(без HSTS: вход без TLS).

Allowlist ИИ-ботов (`ai-bots.sources`) не нужен: индексируемого сайта нет, кабинет и API — за входом.

## Networks

Single-host: всё на одном хосте. Сети шаблона — `proxy` (наружу через Traefik) и `backend-net`
(internal):

- `traefik`, `frontend` — `proxy`;
- `backend` — `proxy` и `backend-net`;
- `postgres`, `nats`, `backend-migrate` и разовый `backend-seed-admin` локальной установки — только
  `backend-net`, без портов наружу.

На сервере имена сетей — шаблона: `proxy` и `backend-net`, один проект на VPS. У локальной установки
компьютер общий с другими стеками: сети, контейнеры и проект compose названы по `PROJECT_NAME` —
`stit-core-app-proxy`, `stit-core-app-backend-net`, `stit-core-app-<сервис>` (`compose.local.yml`).

## Backup

- **Локальная установка — без бэкапа базы.** Источник истины данных приложения — выгрузка слоёв в
  репо стратегии заказчика (git): база собирается из неё заново. С базой теряются подключения
  проектов и отметки последней записи (проекты подключают заново), учётная запись (её заводит
  `make up`) и машинные находки без решения (их возвращает проверка утилитой слоя). Пересмотр —
  когда в базе появятся данные, которых нет в выгрузке.
- **Сервер — бэкап шаблона.** Профиль `storage` (restic + pg_dumpall, репо restic в MinIO или
  внешнем S3; роль `storage` в `scripts/deploy.sh`) остаётся в форке для пути на сервер: серверов
  может быть несколько по ролям, в том числе под бэкапы. Включается с серверной средой: секция
  `storage` в `.env` на VPS, `RESTIC_PASSWORD` — копией вне сервера.

## Observability

Сверх фундамента ничего: логи — `docker logs` (`make logs SVC=<сервис>`). Сервер — журнал доступа
Traefik `/var/log/traefik/access.log` (его читает CrowdSec) и смок `make status`: хост, контейнеры,
edge, кабинет. Локальная установка журнала доступа не пишет, её состояние — `make ps` и `make doctor`.
Метрик и трейсов нет: телеметрия бэкенда выключена (`OTEL_SDK_DISABLED`), коллектора в стеке нет.

## Environments

- **Локальная установка (`ENV=local`)** — основная среда: одна на компьютер, один пользователь, те же
  образы и фрагменты `compose/` плюс `compose.local.yml`. Сервисы — `traefik`, `postgres`, `nats`,
  `backend` с `backend-migrate`, `frontend`; CrowdSec и заглушки корня нет. Адрес —
  `http://localhost:${LOCAL_PORT}`, его же бэкенд сверяет с `Origin` (`HTTP_CORS_ORIGINS`); браузеры —
  Chrome и Firefox: cookie входа с `Secure` они принимают и на localhost, Safari не проверен.
  `ENV=local` — имя среды для compose и проверок этого репо, бэкенду идёт `APP_ENV=prod`.
  `make up` при первом запуске спрашивает логин и пароль, создаёт `.env` (права 600) с секретами,
  именем и почтой git человека, пустой список стратегий `projects.local.yml` и заводит учётную запись
  (`seed-admin` бэкенда); дальше только поднимает стек. Пароль не хранится: в базе — его хэш.
  `make down` останавливает, база остаётся. Стратегии подключает агент (скилл `connect-strategies`):
  каждый форк монтируется в бэкенд отдельно, по тому же пути, что у человека; установка без списка
  видит папку проектов `LOCAL_PROJECTS_DIR` целиком. Бэкенд работает от UID и GID человека. Образы — версии установки: теги закреплены в `compose.local.yml`, обновление —
  новая версия репо и `make up`.
- **Серверная среда** — когда проект разворачивают на сервере студии или заказчика: свой VPS на
  `ENV`, домен и сертификаты — по Domains, секреты профилей — в `.env` на VPS, теги — `make bump`.

## Generates

- `COMPOSE_PROFILES` — выводится из Service map (subtype + hosting). Сайта в карте нет, и его фрагмента
  в `compose/` тоже; `storage` с бэкапом остаётся для пути на сервер (Backup).
- `configs/traefik/dynamic/*` — без изменений: роутеров и middleware сверх шаблона на сервере нет.
- Локальная установка: `compose.local.yml`, `configs/traefik/local/` (вход), `scripts/local.sh`
  (`make up`, `make down`); её ключи `.env` (`LOCAL_*`, секреты, `ENV=local`) пишет первый запуск.
- `DOMAIN` в `.env.example` — пустой ключ; значение среды — `make new-env` на VPS,
  у локальной установки — `localhost`.
- ACME next-step: `ACME_EMAIL` / `ACME_CASERVER` в `.env` на VPS серверной среды.
- `REGISTRY_HOST` — реестр образов GitHub (GHCR), образы linux/amd64: `ghcr.io/stit-core-app/<svc>`
  при `PROJECT_NAME=stit-core-app`.
- Строки с образом сервис-репо (`backend`, `frontend`): cross-repo next-step — форки
  `stit-core-app/backend` и `stit-core-app/frontend`, их `/release`, первый тег — `make bump` на
  сервере и строка образа в `compose.local.yml` у локальной установки, бэкенд раньше кабинета.
