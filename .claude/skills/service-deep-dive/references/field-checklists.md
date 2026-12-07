# Чек-листы секций паспорта сервиса

`docs/project/services/<name>.md` несёт 5 обязательных H2: Hosting /
Identity / Secrets / Route / Generates. По разделу на каждую секция:

- **Что фиксируем** — поля, которые должны попасть в текст.
- **Опции опрашиваются как** — enum / anti-pattern / Other.
- **Что НЕ** — anti-patterns с примерами.
- **Тест-критерий** — ✅/❌ образцы.
- **Порядок копания** — последовательность вопросов в режиме A/C.

Полный канон — `docs/project/README.md`. Здесь — выжимка для скилла.

---

## Hosting

**Что фиксируем**:

- `hosting`: `here` (контейнер в этом репо — и у кода в своём репо: бэкенд, кабинет, сайт, бот) / `external`
  (чужой хостинг: SaaS, соседний проект — паспорт сервиса НЕ заводим).
- Какой `COMPOSE_PROFILES`-профиль активирует этот сервис:
  - `backend` → `backend`,
  - `datastore` postgres → `postgres`,
  - `datastore` minio → `storage`,
  - `frontend` — сайт `<org>/site` (поверхность strategy рода `landing` или `site`) → профиль `site`:
    Node-сервис на корне `${DOMAIN}`, заглушка `landing` при нём прунится,
  - `frontend` — кабинет `<org>/frontend` (поверхность strategy рода `app`) с `hosting: here` →
    профиль `frontend`: `compose/frontend.yml` на `app.${DOMAIN}`, `/api` его адреса — бэкенду,
  - следующая кабинетная поверхность — свой сервис, его заводит `/add-service` по образцу
    `compose/frontend.yml`,
  - `infra` → обычно always-on, не профильное.
- Источник: для бэкенда, кабинета и сайта — свой source-репо (`<org>/backend`, `<org>/frontend`, `<org>/site`),
  но контейнер `here`; для движков — публичный образ (postgres — official,
  minio — `pgsty/silo`); для образа сервис-репо —
  `${REGISTRY_HOST:-git.stit.tech}/${PROJECT_NAME}/<name>` с тегом
  `${<NAME>_TAG}` из `.env`.

**Опции опрашиваются как**:

- `hosting`: enum (`here`/`external`) — 2 опции.
- Профиль: enum существующих профилей.
- Источник: 2 опции «свой образ» / «public engine», далее Other.

**Что НЕ**:

- Не дублировать весь `COMPOSE_PROFILES` целиком — здесь только какой
  профиль активирует ЭТОТ сервис.
- Не путать `here` с «образ собирается в этом репо» — бэкенд, кабинет и сайт хостятся
  here, а код у них — в своих репо (это разные оси).

**Тест-критерий**:

- ✅ «Сервис `here`, профиль `postgres`, образ движок `postgres:17.X`».
- ✅ «Сервис `here`, профиль `backend`, образ `git.stit.tech/<org>/backend:v1.2.0`».
- ✅ «Сервис `here`, профиль `frontend`, образ `git.stit.tech/<org>/frontend:v1.2.0` — кабинет на `app.${DOMAIN}`».
- ✅ «Сервис `here`, профиль `site`, образ `git.stit.tech/<org>/site:v1.2.0` — сайт на корне».
- ❌ «Сервис `external` с паспортом сервиса» (это рассинхрон, такого быть не должно).
- ❌ «Кабинет или бэкенд — `external`, раз код в своём репо» — их образ выкатывает хаб: `here`.
- ❌ «Дублирован полный набор `COMPOSE_PROFILES=postgres,storage,backend`».

**Порядок копания**:

1. `hosting` (если ещё не во frontmatter).
2. Какой профиль активирует (из карты subtype).
3. Источник (свой образ или engine).

---

## Identity

**Что фиксируем**:

- Образ: `<registry>/<image>:<tag>` **pinned** (semver / sha-prefix /
  date-tag — не `:latest`). У образа сервис-репо тег живёт в `.env`
  (`<SVC>_TAG`, выкатка `make bump`), в compose — `${<SVC>_TAG}`.
- `container_name` (обычно `<name>`, иногда суффикс) и явный `mem_limit` (согласованный с лимитами рантайма и бюджетом VPS с `zram` `zstd`).
- `healthcheck`: команда или path. Для postgres — `pg_isready`; для бэкенда на golibinfra — сам бинарь
  `["CMD", "/app", "healthcheck"]` (образ distroless, без shell и `wget`; `/health` — liveness, `/ready` — с
  пробами); для кабинета — HEALTHCHECK образа (`/healthz` по контракту), compose задаёт только частоту; для сайта —
  `/healthz` (у контейнера и у сервиса Traefik); для minio — `curl` по `/minio/health/ready`; другому HTTP-сервису —
  проба инструментом, который есть в его образе.
- Сети: `proxy` (наружу — если public) и/или `backend-net` (internal).

**Опции опрашиваются как**:

- Образ: Other (конкретный tag — архитектор называет).
- `container_name`: 2 опции «дефолт == name» / «другой» (Other).
- Сети: multiSelect (`proxy` / `backend-net` / «обе»).
- Healthcheck: 4 опции «команда в образе (бинарь, `pg_isready`)» / «HEALTHCHECK образа по его контракту» /
  «HTTP path инструментом образа» / «нет (TBD)», далее Other для конкретики.

**Что НЕ**:

- `image: <registry>/<image>:latest` — anti-pattern (ловится
  `make validate`).
- Контейнер в `proxy`-сети, но без traefik labels — лишняя поверхность.
- Контейнер public, но не в `proxy` — traefik не достучится.
- `healthcheck` отсутствует — обязательная конвенция шаблона.
- `container_name` совпадает с другим сервисом на shared VPS — конфликт.

**Тест-критерий**:

- ✅ «`image: postgres:17.4`, `container_name: db`, healthcheck
  `pg_isready -U postgres`, сеть `backend-net`».
- ✅ «`image: …/backend:${BACKEND_TAG}`, healthcheck `["CMD", "/app", "healthcheck"]`, init-контейнер
  `backend-migrate` того же тега, сети `proxy + backend-net`».
- ✅ «`image: …/frontend:${FRONTEND_TAG}`, проба — HEALTHCHECK образа, `read_only` + `tmpfs /tmp`,
  `cap_drop: [ALL]`, `no-new-privileges`, сеть `proxy`».
- ✅ «`image: …/site:${SITE_TAG}`, healthcheck `wget -qO- http://127.0.0.1:3000/healthz`,
  сеть `proxy` — данных стека сайту не нужно».
- ❌ «`image: pgsty/silo:latest`» — pinned обязательно.
- ❌ «public сервис без сети `proxy`».
- ❌ «healthcheck бэкенда через `wget`» — в distroless-образе его нет, и контейнер не станет healthy.

**Порядок копания**:

1. Образ + tag (Other).
2. `container_name` (Other если не дефолт).
3. Healthcheck (Other).
4. Сети (multiSelect).
5. Anti-patterns: «`:latest`?» / «healthcheck есть?» / «сеть `proxy` при
   public?».

---

## Secrets

**Что фиксируем**:

- Какие `${VAR}` нужны сервису: секция `.env.example` ∈
  {`postgres`, `storage`, `backend`, project-specific}.
- Имена переменных (`POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB`
  для db; `MINIO_ROOT_*`/`*_S3_*` для minio; project-specific для
  backend) + комментарий как сгенерировать / откуда взять.
- Как сервис их получает — `${VAR}`-интерполяция в `environment:`
  compose-фрагмента (значения — из `.env` на VPS).
- Если секретов нет — `N/A` явной строкой.

**Опции опрашиваются как**:

- Секция: enum существующих + «нужны новые `${VAR}`» (Other →
  «оператор дописывает в `.env` по `.env.example`» next-step).
- Имена переменных: Other (свободный список — архитектор называет).

**Что НЕ**:

- Inline-значение секрета в compose/`configs/` — только `${VAR}`
  с декларацией в `.env.example`.
- Прямое чтение `/run/secrets/` из приложения — anti-pattern
  (только environment через compose-интерполяцию).
- Хардкодить креды в образ — никогда.

**Тест-критерий**:

- ✅ «`POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB` в `.env`
  (секция profile postgres), backend получает `PG_DSN` интерполяцией
  в `environment:`».
- ✅ «`N/A` — сервис не читает секретов».
- ❌ «postgres-пароль захардкожен в compose» — только `${VAR}`.
- ❌ «`${VAR}` без декларации в `.env.example`».

**Порядок копания**:

1. Есть ли вообще секреты? (если нет — `N/A`, секция готова).
2. Секция/набор (enum + Other).
3. Имена переменных (Other).
4. Anti-patterns: «${VAR} задекларирован?» / «нет inline-значений?».

---

## Route

**Что фиксируем**:

- Public или internal:
  - Public → сабдомен (`<sub>.${DOMAIN}` или корень `${DOMAIN}`),
    traefik router, обязательный middleware `crowdsec@file`, порт
    контейнера, путь LE-сертификата.
  - Internal → `_internal_` явной строкой (доступ только из
    `backend-net`).
- Если public: какой именно сабдомен.

**Опции опрашиваются как**:

- Public/internal: 2 опции.
- Сабдомен: Other (архитектор называет — это стратегия проекта).
- Middleware: 2 опции «`crowdsec@file` (дефолт)» / «без middleware»
  (anti-pattern, спросить почему).

**Что НЕ**:

- Public сервис без `crowdsec@file` middleware — anti-pattern на
  публичной поверхности.
- `_internal_`, но в сети `proxy` — лишняя поверхность.
- Сабдомен, не упомянутый в `stack § Domains`, — рассинхрон (stub).
- Корень `${DOMAIN}` не для сайта — конфликт с сайтом (профиль `site`; до его
  первого деплоя корень держит заглушка `landing`).

**Тест-критерий**:

- ✅ «public, `api.${DOMAIN}`, traefik router + `crowdsec@file`, порт
  8080, LE через резолвер `letsencrypt` (ACME-значения — `.env`)».
- ✅ «`_internal_` — backend-net only».
- ✅ «public, корень `${DOMAIN}` и `www` (301 на корень, `noop@internal`), порт
  3000, роутеры `site`, `site-form`, `site-image`, `site-www` — сайт».
- ✅ «public, `app.${DOMAIN}`, порт 8080, роутеры `frontend` (`GET`, `HEAD`) и `frontend-api` (`/api` адреса
  кабинета → сервис `backend`) — кабинет; адрес — и в `HTTP_CORS_ORIGINS` бэкенда».
- ❌ «`api.example.com` без middleware» — публичная поверхность без
  щита.
- ❌ «`${DOMAIN}` для backend» — корень занимает сайт.
- ❌ «path-маршрут на другой сервис» — кроме `/api` кабинета (rule `traefik-routing`) сервис живёт на своём
  сабдомене.

**Порядок копания**:

1. Public или internal?
2. Если public: сабдомен (Other) + порт.
3. Middleware (дефолт).
4. Сверить с `stack § Domains` — если нет, stub-next-step.
5. Anti-patterns: «без middleware?» / «лишняя сеть?».

---

## Generates

**Что фиксируем** — контракт для `/de-template`:

- `COMPOSE_PROFILES += <profile>` (или «always-on» для infra).
- `compose/<name>.yml` — keep (при `hosting: here`).
- Секция переменных сервиса в `.env.example` — keep (если секреты).
- traefik labels или dynamic route (если public).
- Для образа сервис-репо — cross-repo next-step: форк `<org>/<repo>`, его `/release`, здесь первый тег
  `make bump SVC=<name> TAG=…`. Строки `hosting: external` паспорта сервиса не имеют — их next-step несёт
  `stack § Generates`.

**Опции опрашиваются как** — обычно Other (имена переменных/файлов —
архитектор называет по реальным файлам), enum только для да/нет «нужен
этот pull-up».

**Что НЕ**:

- Пустой `Generates` — движку `/de-template` не из чего разворачивать.
- Дублировать полный `COMPOSE_PROFILES` — здесь только `+=` для **этого**
  сервиса.
- Описывать always-on сервисы (traefik/crowdsec/...) — они
  фундамент шаблона, не из паспорта сервиса.

**Тест-критерий**:

- ✅ «`COMPOSE_PROFILES += postgres`; `compose/postgres.yml` keep;
  секция `profile postgres` в `.env.example` keep».
- ✅ «`COMPOSE_PROFILES += site`; `compose/site.yml` keep, `compose/landing.yml`
  с `configs/landing/` — pruned; секция `profile site` в `.env.example` keep;
  DNS `www.<DOMAIN>`».
- ✅ «`COMPOSE_PROFILES += frontend`; `compose/frontend.yml` keep; секция `profile frontend` в `.env.example`
  keep; DNS `app.<DOMAIN>`; next-step — форк `<org>/frontend`, первый тег `make bump SVC=frontend`».
- ❌ «`Generates` пуст».
- ❌ «`COMPOSE_PROFILES=postgres,storage,backend`» — целый набор не отсюда.

**Порядок копания**:

1. Какой профиль `+=` (или always-on)?
2. Compose-фрагмент keep?
3. Секция переменных в `.env.example` keep (если есть Secrets)?
4. Traefik labels / dynamic route (если public)?
5. Для образа сервис-репо — cross-repo next-step текстом.

---

## Глобальные Anti-patterns kind=service

Кросс-секционные ошибки, ловятся в режиме C прохода:

| anti-pattern | где смотреть | вопрос |
|---|---|---|
| `:latest` тег | Identity | «образ pinned (semver/sha) — или `:latest`?» |
| Public без middleware | Route | «`crowdsec@file` есть?» |
| Inline-значение секрета в compose | Secrets | «только `${VAR}` из `.env`?» |
| паспорт сервиса для `external` | frontmatter + Hosting | «`hosting: external` → файл вообще должен быть?» (нет → каскад) |
| Пустой `Generates` | Generates | «что родит de-template?» |
| Сабдомен не в `stack § Domains` | Route | «допилить stack — или это уже в нём?» |
| Дублирован `COMPOSE_PROFILES` | Hosting / Generates | «только профиль этого сервиса — да?» |

## Глобальный Тест-критерий kind=service

Через `AskUserQuestion` 1 раунд, 2 опции:

- ✅ «Этот файл описывает один hosted-сервис целиком: хостинг,
  идентичность, секреты, роут и контракт для движка — без пропусков и
  без дублирования соседних артефактов».
- ❌ «Это часть описания (некоторые секции пусты или `<...>`), или
  пересекается со `stack` (cross-cutting/карта), или описывает несколько
  сервисов в одном файле».

При ❌ — выйти в C-режим по конкретной дыре. При ✅ — пункт 5
чек-листа `draft-stable.md` пройден.
