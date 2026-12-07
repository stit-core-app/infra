# Architecture

Single-VPS docker-compose стек одного проекта (дефолт). Все сервисы — контейнеры на одной машине с явными лимитами памяти (`mem_limit`) поверх сжатого swap `zram` (`zstd`), сетевая изоляция — через docker networks. Опционально Postgres / MinIO / edge разносятся по 3–4 хостам — см. «Multi-host split (opt-in)»; single-host не меняется, пока split не выбран явно.

## Слои

```text
                         Internet
                            │
                       ┌────┴─────┐
                       │ Traefik  │ ──── HTTP-01 LE → Let's Encrypt
                       │+CrowdSec │ ──── журнал доступа /var/log/traefik
                       └────┬─────┘
                            │ proxy network
         ┌──────────────────┼──────────────────┐
         │                  │                  │
   ┌─────┴─────┐      ┌─────┴─────┐     ┌──────┴──────┐
   │   Site    │      │  Cabinet  │     │   Backend   │
   │ (D, www.D)│      │  (app.D)  │     │ (api.D и    │
   └───────────┘      └───────────┘     │  app.D/api) │
                                        └──────┬──────┘
                                               │ backend-net
                                               ↓
                                      ┌─────────────────┐
                                      │ Postgres, NATS  │
                                      └─────────────────┘
```

Дополнительно:
- **Backend** (`compose/backend.yml`, профиль `backend`): API на `api.${DOMAIN}` и на `/api` адреса кабинета; образ
  distroless — здоровье проверяет сам бинарь (`/app healthcheck`); корень только для чтения, запись — в tmpfs `/tmp`,
  без привилегий; env — по контракту бэкенда (его `.env.example` и handoff релиза). Контракт API — `openapi.json` на
  теге бэкенда (`docs/reference/ecosystem.md`).
- **Site** (`compose/site.yml`, профиль `site`): корень `${DOMAIN}`; `www.${DOMAIN}` — 301 на корень роутером,
  который не проксирует (`noop@internal`); форма `POST /api/contact` — свой роутер с лимитами частоты и тела;
  `/_image` — 403 на edge. Пока сайта нет, корень держит заглушка `landing` — с ней выпускается сертификат
  корня; при сайте на корне её прунит `/de-template`.
- **Frontend** (`compose/frontend.yml`, профиль `frontend`): кабинет на `app.${DOMAIN}` — статика nginx без root, с
  корнем только для чтения. Его API — `/api` того же адреса: роутер `frontend-api` ведёт его на сервис `backend`
  (один origin, без CORS); `HTTP_CORS_ORIGINS` бэкенда — тот же адрес, согласие держит `make validate`. CSP ставит
  образ, остальные заголовки безопасности — edge; контракт образа — `docs/reference/deployment.md` в
  `<org>/frontend`.
- **Backup** (restic, in-container crond): сидит сбоку, ежедневно делает `pg_dumpall | gzip | restic backup --stdin` (один файл-снапшот, не volume tree). `RESTIC_REPOSITORY` задаётся в `.env` без local-default'а — чтобы исключить случайный указатель на проектный minio (host failure уносит и postgres-data, и репо).
- **NATS** (`compose/nats.yml`, профиль `backend`): шина событий бэкенда с JetStream — без неё и стримов своих
  доменов бэкенд не стартует. Слушает только `backend-net`, порт наружу не публикуется; аутентификации нет — в сети
  только сервисы стека. Пересмотр — вынос шины на другой хост или чужой сервис в `backend-net`.
- **Миграции бэкенда** — init-контейнер `backend-migrate` того же тега, что api: api стартует после него, а
  `make bump` гоняет его нового тега раньше замены api; разовый запуск — `make migrate SVC=backend CMD=…`.
- **MinIO** (образ Silo — форк MinIO, клиент `mcli`): S3-storage на `s3.${DOMAIN}` / console `minio.${DOMAIN}`; bucket `app-uploads` для backend, `backups` для restic; service-accounts создаёт `minio-init`.

## Сети

| Network | Тип | Кто в ней |
|---|---|---|
| `proxy` | bridge (наружу через traefik) | Traefik (edge), CrowdSec, landing, site, frontend и backend (входящий HTTPS), minio (S3 + Console), backup (исходящий к внешнему S3) |
| `backend-net` | bridge, **internal** | postgres, nats, backend, backend-migrate, minio, minio-init, backup |

Postgres НЕ в `proxy` — он недоступен извне. Backend стучится в Postgres по hostname `postgres` через `backend-net`.
Сайту и кабинету данные стека не нужны — они только в `proxy`. Порты наружу публикует один Traefik (80, 443).

## Edge: журнал доступа и CrowdSec

- **Журнал доступа** — файл `/var/log/traefik/access.log` в каталоге хоста (`700`, только root): JSON-строка
  на каждый ответ, с `request_User-Agent` и `X-Request-Id`. Файл, а не docker-источник: сокет демона второму
  контейнеру — права тому, кто разбирает чужой ввод.
- **CrowdSec** читает журнал (`configs/crowdsec/acquis.yaml`) и банит по сценариям обхода и проб; бан bouncer
  Traefik отдаёт ответом 429, как и лимит частоты. Поисковиков бережёт rDNS (постоверфлоу `rdns` и
  `seo-bots-whitelist`), ИИ-ботов — allowlist сетей их вендоров: `configs/crowdsec/ai-bots.sources` (печать
  реестра ботов сайта, `make bots-sources`) против именных групп `robots.txt` сервиса `site`.
- **Расписание edge** — crond в контейнере `crowdsec` (`configs/crowdsec/crontab`): ротация журнала (раз в
  сутки и при 256 МиБ) и allowlist раз в неделю; allowlist обновляют ещё `make deploy` и `make bump SVC=site`
  (недостающие списки и те, что старше шести дней) и `make allowlist`.
- **Не-прод контур** — `ROBOTS_POLICY=noindex` у сайта и цепочка `staging@file` (`X-Robots-Tag` и basicAuth)
  хвостом его роутеров, пока задан `STAGING_BASIC_AUTH_USERS`.

Нормы — rule `traefik-routing`, сбои и сигналы смоука — `docs/reference/runbook.md`.

## Данные и persistence

| Volume | Что | Backup |
|---|---|---|
| `postgres-data` | PG datadir | да — `pg_dumpall` из `containers/backup` |
| `traefik-acme` | LE cert storage | нет (восстанавливается через ACME) |
| `crowdsec-data` / `-config` | bouncer state, ban-lists | опционально (mostly self-rebuilds) |
| `minio-data` | S3-объекты (uploads; в rehearsal — ещё restic-bucket `backups`) | нет (см. ниже) |
| `nats-data` | хранилище JetStream: события, которые шина приняла, а подписчики не дочитали | нет: до публикации событие держит outbox бэкенда в Postgres |
| `/var/log/traefik` (каталог хоста) | журнал доступа и его 14 сжатых копий | нет |

Секреты в volume'ах не живут: сервисы получают их через `environment:` (интерполяция из `.env`), rendered-конфиги (`configs/traefik/traefik.yml`) пересобираются render-configs.sh на каждом deploy.
Сайт и кабинет состояния не держат — томов у них нет: всё в образе тега, кабинет пишет только в `tmpfs` `/tmp`.

## Внешние зависимости

| Что | Где | Задаётся |
|---|---|---|
| Git-хостинг + container registry | Gitea `git.stit.tech` | `REGISTRY_HOST` в `.env` (дефолт `git.stit.tech`); git-хост — из `project_repo_url` ansible-inventory |
| Restic-репозиторий бэкапа | внешний S3-совместимый endpoint | `RESTIC_REPOSITORY` + `BACKUP_AWS_*` в `.env` |

Образы сервис-репо compose тянет как `${REGISTRY_HOST:-git.stit.tech}/${PROJECT_NAME}/<svc>:${<SVC>_TAG}`; выкатка тега — `make bump SVC= TAG=`.

Backup может писать в любой restic-совместимый endpoint (`RESTIC_REPOSITORY` в `.env`). Local-default отсутствует by design — на single-VPS он не даёт DR, host failure уносит и репо. Рекомендация: external managed S3 / bare-IP S3 на другом хосте. App-uploads bucket (`minio-data`) — **не** покрыт backup'ом; если нужен — настрой `mcli mirror` job в external storage отдельно.

Один VPS = одна среда. Подробно — `.claude/rules/multi-env.md`. Карта репо экосистемы, флоу и контракт с сервис-репо — `docs/reference/ecosystem.md`.

## Поток секретов

1. Все секреты и конфиг-значения среды оператор держит в `.env` на VPS (chmod 600, gitignored; контракт с комментариями — `.env.example`, откуда оператор берёт набор переменных профиля и заполняет их сам).
2. На `make deploy`:
   - `scripts/render-configs.sh` рендерит envsubst'ом `configs/**/*.tpl` из `.env` (traefik static с `ACME_*`, middlewares с `CROWDSEC_BOUNCER_API_KEY` и замком не-прод `STAGING_BASIC_AUTH_USERS`, landing); конфиги Traefik — `600`, только root.
   - compose интерполирует `${VAR}` из `.env` в `environment:` сервисов при `up`.
3. На rotation секрета: правка значения в `.env` + `make deploy` — compose сравнивает интерполированный конфиг и пересоздаёт затронутые сервисы сам (`environment` фиксируется при container CREATE, поэтому `restart` недостаточно; точечно — `make recreate SVC=`). Bind-mounted конфиги compose не отслеживает — `deploy.sh` рестартует traefik/crowdsec/postgres по git-diff'у `configs/` от последнего удачного деплоя (`refs/deploy/ok`), смена `ACME_*` без коммита требует `make restart SVC=traefik` руками.

## Deploy-флоу

```text
laptop оператора                          VPS
   │                                        │
   │  make ship MSG="..."                    │
   │  ├─ git add -A && git commit -m "..."   │
   │  ├─ make check (красный → стоп)         │
   │  ├─ git push origin main                │
   │  └─ ssh root@vps 'cd /opt/<p>-infra && bash scripts/deploy.sh'
   ↓                                        ↓
                                       scripts/deploy.sh:
                                         форма .env (preflight-env)
                                         git pull --ff-only
                                         render-configs (envsubst .tpl)
                                         crowdsec, затем compose up -d --wait
                                         (пересоздаёт сервисы с изменённым environment сам)
                                         рестарт по дифу configs/ от refs/deploy/ok
                                         allowlist ботов (при профиле site)
```

Никаких runner'ов, push-trigger'ов, gitea-CI. Образы сервисов собирает и пушит в registry сервис-репо своим `/release`, затем здесь `make bump SVC=<svc> TAG=<tag>` — правит `<SVC>_TAG` в `.env` на VPS, гоняет init-контейнер миграций нового тега, force-recreate'ит сервис и ждёт healthy (отказ — возврат на прежний тег). Image-теги живут строго в `.env` (конвенция `<SVC>_TAG`). Сайт и кабинет после выкатки принимают `make accept SVC=site` и `make accept SVC=frontend`; handoff-блок релиза — `docs/reference/ecosystem.md`.

## Cockpit-сводка и серверный смоук

`make status` — единая сводка для агента (skill `smartdev`), оркестратор из двух источников:

- **Локально** (`scripts/tools/status.sh`, pure-local — без docker и SSH): git-состояние,
  `== Critical ==` (upstream/deploy-drift), активные планы из `.claude/plans/` (`validate-plan.sh --summary`).
- **Серверный смоук** (`== Server ==`): host-витали (load / RAM / swap / disk / OOM) + здоровье
  контейнеров (unhealthy / exited / restart-loop, автодискавери из `docker ps`) + edge (журнал доступа,
  его разбор CrowdSec, allowlist и баны ботов) + кабинет (liveness, `/` через edge, API кабинета: отвечает
  бэкенд и принимает `Origin` кабинета) + сайт (liveness, ответ `/` по среде, `robots.txt`, `sitemap.xml`).
  Бежит **на хосте** — `scripts/tools/smoke-run.sh` гоняет drop-in `scripts/tools/smoke.d/*.sh` по порядку
  (`10-host`, `20-containers`, `30-edge`, `90-frontend`, `90-site`; `90-<svc>` — bespoke-сигнал сервиса).

`.env`-sentinel (как у ops-вербов): на VPS (есть `.env`) смоук бежит локально; с workstation
(`.env.local`) — через `scripts/tools/ssh.sh smoke`; нет connection / VPS недоступен → `== Server == SKIP`.
Каждый смоук-чек read-only и self-`exit 0`; проблема — строкой `ATTENTION:` в колонке 0 (её ловит
smartdev → чейн в `triage`). Смоук расширяется добавлением файла в `smoke.d/` — растёт вместе с инфрой
(skill `add-service`).

`make accept SVC=site` — приёмка сайта после выкатки машиной (по контракту сайта, `infra-handoff.md`): смоук
edge и сайта, форма адреса, записи `Host`, методы, заголовки, лимит формы, UA-проба по `ai-bots.sources`,
запись журнала, отказ WAF. Профиль среды (прод или не-прод за замком) приёмка берёт у контейнера, `.env` не
читает; код 0 — всё зелёное. `make accept SVC=frontend` — приёмка кабинета по контракту его образа и канону хаба:
запуск без привилегий, смоук кабинета, адрес, заголовки, один origin с API; адреса — у запущенных контейнеров.

## Multi-host split (opt-in)

Дефолт — single-host (`HOST_ROLE=all`, весь стек на одном VPS). **Split** — opt-in:
Postgres / MinIO+backup / edge+app на отдельных VPS (несколько серверов на одну
среду). Шаблон даёт **только швы**; cross-host сеть, TLS между хостами,
репликация/HA — **дело потребителя** (граница ниже). Включается без изменения
дефолта.

**Швы:**

- **Эндпоинты бэкендов — в `.env`** (не в compose): Postgres — `PG_HOST`/`PG_PORT`
  (дефолт `postgres:5432` через compose-интерполяцию); restic — `RESTIC_REPOSITORY`.
  При split наводятся на целевые хосты, compose не трогается.
- **Таргетинг compose по ролям** (`HOST_ROLE` в `.env`, карта в `scripts/deploy.sh`):

  | Роль | сервисы | профиль |
  |---|---|---|
  | `all` | весь стек (single-host, дефолт) | как в `.env` |
  | `edge` | traefik, crowdsec, landing, backend (с миграциями и nats), frontend, site | `backend`, `frontend`, `site` |
  | `db` | postgres | `postgres` |
  | `storage` | minio, backup | `storage` |

  Project name = имя директории; split-хосты — физически разные VPS, коллизий
  томов нет; каждый держит свой `.env` (identity + секреты сервисов его роли).
  Сайт — в роли `edge`: CrowdSec читает журнал Traefik и `robots.txt` сайта по сети `proxy`. Кабинет — там же, рядом
  с бэкендом: его `/api` edge ведёт на сервис `backend` того же хоста.
- **Per-host backup**: при split backup (роль `storage`) делает `pg_dumpall` к
  Postgres на db-хосте по сети; co-location-проверка `storage⇒postgres` активна
  только при `HOST_ROLE=all`.

Раскладку `host → services` ведёт `/stack-deep-dive` (`§ Networks` → single-host vs
split), фиксирует в `state/stack.md § Host layout`. Полная карта швов —
`.claude/skills/stack-deep-dive/references/multi-host.md`.

**Граница (дело потребителя, не шаблона):** docker service-name DNS работает только
внутри одного хоста — при split backend (edge) ходит в Postgres (db) и MinIO
(storage) по адресам из `.env`, нужна private LAN / wireguard / overlay между VPS;
TLS/шифрование cross-host трафика; репликация / HA / failover; `.env` per-host
раскладывает оператор. Это present-state policy: split-шаблон останавливается
на швах, не навязывая HA-топологию.

## Что НЕ в шаблоне (overlay-services)

Если проекту нужно — добавляешь fragment в `compose/` (skill `add-service`):

- **Бот** (`<org>/<bot>`) — `compose/<bot>.yml` по карте сервисов, образ сервис-репо.
- **Следующая кабинетная поверхность** — свой форк `<org>/frontend` и свой сервис на своём адресе по образцу
  `compose/frontend.yml`.
- **Redis** (cache) — `compose/redis.yml` + backend-net.
- **Worker** (отдельный binary) — `compose/worker.yml`, обычно тот же image, что backend, но `command: /app/worker`.

Коллектора телеметрии в стеке нет: бэкенд идёт с `OTEL_SDK_DISABLED=true`, метрики и трейсы — стек проекта.

Принцип: один файл = один сервис. Makefile собирает `-f` аргументы автоматически.
