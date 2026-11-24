# Phase A — детерминированная механика и Phase B

5 шагов Phase A (A.1..A.5), каждый — отдельный reviewable diff. После
A — Phase B (печать cross-repo next-steps).

Каждое удаление чего-либо в A.2/A.3 идёт **после показа каскада** (см.
`gate-and-cascades.md`).

## A.1. Вывести `COMPOSE_PROFILES` из `stack § Service map`

### Маппинг (канон — `docs/project/README.md`)

| service-doc | subtype | hosting | профиль |
|---|---|---|---|
| postgres | `datastore` | `here` | `postgres` |
| minio | `datastore` | `here` | `storage` |
| backend | `backend` | `here` | `backend` |
| site (репо `<org>/site`) | `frontend` | `here` | `site` |
| frontend (репо `<org>/frontend`) | `frontend` | `here` | `frontend` |
| сервис на чужом хостинге (SaaS, соседний проект) | любой | `external` | — (cross-repo next-step) |
| `infra` | `infra` | `here` | обычно always-on (см. service-doc) |

### Шаги

1. Прочитать `stack.md § Service map`.
2. Для каждой строки с `hosting: here` → определить профиль по таблице.
3. Собрать множество профилей в детерминированном порядке (алфавит:
   `backend,frontend,postgres,site,storage`).
4. Найти в `.env.example` строку `COMPOSE_PROFILES=...`:
   - если есть и значение совпадает — пропустить (идемпотентность);
   - если есть с другим значением — Edit на новое значение;
   - если нет — Write строки сразу после `# COMPOSE_PROFILES`-комментария.
5. Напомнить в чате:

   ```
   Дефолт записан в .env.example: COMPOSE_PROFILES=<набор>.
   В рантайме на VPS — выставь тот же набор в .env после bootstrap
   (профиль включается после заполнения его секции секретов в .env;
   backend, frontend и site — ещё первым тегом: make bump сразу после профиля).
   ```

### Anti-patterns

- Записать всё подряд (`backend,postgres,storage` всегда) — без оглядки
  на карту. Маппинг определяется картой, не «дефолтом шаблона».
- Записать `latest`-варианты, лишние профили `traefik`/`crowdsec` (это
  always-on, без профиля).

## A.2. Прунить неиспользуемые `compose/*.yml`

### Always-on (никогда не прунятся)

- `traefik.yml`
- `crowdsec.yml`
- `landing.yml` — пока в карте нет сайта на корне (ниже)

### Profiled — таблица прунинга

| `compose/<name>.yml` | сохранить если |
|---|---|
| `postgres.yml` | в карте есть `datastore` postgres |
| `minio.yml` | в карте есть `datastore` minio |
| `backup.yml` | в карте есть `datastore` minio (storage профиль) |
| `backend.yml`, `nats.yml` | в карте есть `backend` с `hosting: here` (шина событий идёт его профилем) |
| `frontend.yml` | в карте есть кабинет `<org>/frontend` с `hosting: here`; при прунинге — и `compose/frontend.yml` в `ROLE_FILES[edge]`; кабинет без `backend` в карте — открытый вопрос оператору: API кабинета — бэкенд стека |
| `site.yml` | в карте есть сайт `<org>/site` с `hosting: here` |
| `landing.yml` + `configs/landing/` | в карте **нет** сайта на корне; при сайте прунятся и строка `configs/landing/index.html` в `.gitignore`, и `compose/landing.yml` в `ROLE_FILES[edge]` |

### Шаги

1. Прочитать список `compose/*.yml`.
2. Из карты определить, какие profiled-фрагменты нужны.
3. Собрать список «к удалению»: profiled, которых нет в карте.
4. **Показать каскад** через `AskUserQuestion`:
   ```
   Удалю:
   - compose/minio.yml
   - compose/backup.yml
   В репо ссылки на эти файлы:
     - Makefile глобит compose/*.yml через wildcard — само исключит;
     - scripts/deploy.sh: ROLE_FILES[storage] называет оба — строку
       роли правлю тем же шагом;
     - scripts/render-configs.sh не упоминает по имени;
     - docs/ — упоминают как «опциональный профиль storage», не
       блокируют.
   Подтверждаешь?
   ```
5. По «Да» — `git rm compose/<name>.yml ...`.
6. Записать в `state/de-template.md § Применённые шаги`: «A.2 done».

### Anti-patterns

- Удалить always-on (`compose/traefik.yml` etc.); `landing.yml` при
  карте без сайта на корне — тоже always-on.
- Удалить файл без проверки ссылок (вдруг в `Makefile` хардкод на
  старый набор).
- Удалить файлы без каскада.

## A.3. Прунить неиспользуемые секции `.env.example`

### Сохраняются всегда

Identity (`PROJECT_NAME`/`ENV`/`DOMAIN`), `ACME_*`,
`CROWDSEC_BOUNCER_API_KEY`, `HOST_ROLE`, `REGISTRY_HOST`.

### Per profile — таблица прунинга

| секция `.env.example` | сохранить если |
|---|---|
| `profile postgres` (`POSTGRES_*`) | профиль `postgres` |
| `profile storage` (`MINIO_*`, `*_S3_*`, `RESTIC_*`, `BACKUP_AWS_*`) | профиль `storage` |
| `profile backend` (`JWT_SECRET`, `AUDIT_RETENTION_DAYS`, `BACKEND_TAG`) | профиль `backend` |
| `profile frontend` (`FRONTEND_TAG`, `FRONTEND_SENTRY_DSN`) | профиль `frontend` |
| `profile site` (`SITE_*`, `ROBOTS_POLICY`) | профиль `site`; `STAGING_BASIC_AUTH_USERS` остаётся — его читает `middlewares.yml.tpl` (цепочка `staging`) |

### Шаги

1. Из A.1 определить активный набор профилей.
2. Собрать список секций «к удалению».
3. Дополнительная проверка: `grep` по compose/configs — `${VAR}` из
   удаляемых секций не должны остаться (их compose-фрагменты уже
   удалены в A.2).
4. **Показать каскад**:
   ```
   Удалю секции .env.example:
   - profile storage (MINIO_*, *_S3_*, RESTIC_*, BACKUP_AWS_*)
   ${VAR} этих секций в compose/configs не осталось (A.2 удалил
   minio.yml/backup.yml). Подтверждаешь?
   ```
5. По «Да» — Edit.
6. Записать в state «A.3 done». `make validate` § .env coverage
   подтвердит, что не удалено лишнего.

### Anti-patterns

- Удалить identity/ACME (фундамент).
- Удалить секцию, чей `${VAR}` ещё используется в compose/configs
  (`make validate` упадёт).

## A.4. Кастомить идентичность

### Файлы и правки

| файл | что меняется | что НЕ трогать |
|---|---|---|
| `CLAUDE.md` | шапка/стек под имя проекта; убрать «шаблон stit», «копируется в `<client-org>/infra`», секцию «Что менять при копировании» | Карта где-что, оркестрация, rules, форвард-only |
| `README.md` (корневой) | проектная шапка вместо «шаблон проектной инфры»; убрать «форкни»; короткое описание из продуктового `<org>/strategy/.../vision.md § Problem` (cross-repo) | reference-ссылки |
| `docs/reference/*` | НЕ трогать (общие reference-доки) | всё |
| `docs/contributing.md` | НЕ трогать | всё |

### Шаги

1. Прочитать продуктовый контекст cross-repo из `<org>/strategy`
   (резолв пути — `docs/reference/ecosystem.md`; дефолт `../strategy`):
   `docs/projects/<slug>/vision.md § Problem` (одна-две фразы — основа
   шапки) + `surface.md` (контекст). Sibling-репо нет — спросить имя/
   описание проекта у оператора через `AskUserQuestion`.
2. Прочитать текущий `CLAUDE.md` — найти и заменить шаблонные блоки на
   проектные. Маркеры шаблона:
   - «Шаблон проектной инфры stit»;
   - «Копируется в `<client-org>/infra`»;
   - «Что менять при копировании в `<org>/infra`».
3. Прочитать `README.md` — заменить «шаблон проектной инфры» на
   проектное описание; убрать инструкцию «форкни»; оставить «Где
   живёт» и команды.
4. Дифф через Edit — каждый файл отдельно (reviewable).
5. Записать в state «A.4 done».

### Anti-patterns

- Удалить секцию «Стек» / «Команды» / «Оркестрация» — это рабочий
  справочник, не шаблонный нарратив.
- Перевести «правила Git» и «Auto-memory» на проектные — они общие.
- Переписать `docs/reference/*` (это общий справочник архитектуры,
  одинаков по форкам).

## A.5. Strip scaffolding

### Действия

1. **Удалить** `docs/getting-started.md` — [META] «как форкнуть
   шаблон»; форку не нужен. `git rm`.
2. **Сбросить** `.claude/plans/` к fork-start:
   - удалить файлы планов `<slug>.md`, унаследованные от шаблона;
   - `backlog.md` — заголовок, строка-пояснение и `_пусто_`.
3. **Оставить** `docs/project/{services/*, stack}.md` — это инфра-доки
   проекта (карта + cross-cutting). Продуктовые доки — в `<org>/strategy`.
4. **Оставить** `docs/project/_templates/` — система наследуется
   (`/add-service` использует).
5. **Оставить** deep-dive/init-project скилы (`.claude/skills/`) —
   тоже наследуются.

### Шаги

1. Через `AskUserQuestion`: «удалить `docs/getting-started.md` и
   сбросить `.claude/plans/`? Оба относятся к шаблонному
   scaffolding'у». Опции «Да» / «Только getting-started» / «Только
   планы» / «Отмена».
2. По «Да»:
   - `git rm docs/getting-started.md`;
   - удалить файлы планов шаблона, `backlog.md` — `_пусто_`.
3. Записать в state «A.5 done».

## Phase B — cross-repo next-steps

Печатать в чат, не выполнять: это действия в чужих репо и на сервере.

### Источники накопления

1. `state/journey.md § ## Cross-repo next-steps` (если /init-project
   запускал → передал контекст).
2. State'ы deep-dive скиллов (`state/services/*.md`,
   `state/stack.md` — секция `## Что копать дальше`).
3. Анализ артефактов `de-template`-ом:
   - в карте есть сервис с образом сервис-репо (бэкенд, кабинет, сайт, бот) → форкнуть
     `<org>/<repo>`; tag живёт в `.env` (`<SVC>_TAG`), первый и следующие ставит `make bump`;
   - в карте есть `hosting: external` → что завести на чужом хостинге;
   - в `services/*/Secrets` упоминаются переменные, не заполненные в
     `.env` на VPS → оператор дописывает их по `.env.example`;
   - в `stack/Domains` — сабдомены, нужны A-записи под LE-HTTP-01;
     ACME-значения (`ACME_EMAIL`/`ACME_CASERVER`) — в `.env` на VPS.

### Формат чеклиста в чат

```
## Cross-repo next-steps (де-темплейт завершён)

### 1. Сервисы из сиблинг-репо
- [ ] Форкнуть `<org>/backend` из `go-backend-template` — дальше его
      ведёт агент в `../backend`; образ пушит его `/release`.
- [ ] Форкнуть `<org>/frontend` из `spa-frontend-template` (кабинет в карте) — так же, агент в
      `../frontend`; одна кабинетная поверхность — один форк.

### 2. Секреты профилей в .env на VPS (оператор дописывает по .env.example)
- [ ] `POSTGRES_*` — для postgres профиля.
- [ ] `MINIO_*` / `*_S3_*` / `RESTIC_*` / `BACKUP_AWS_*` — для
      storage профиля.
- [ ] `JWT_SECRET` / `AUDIT_RETENTION_DAYS` — для backend профиля.
- [ ] Секция `profile frontend` (`FRONTEND_SENTRY_DSN` — по желанию) — для frontend профиля.
- [ ] Секция `profile site` (канал формы; на не-прод — замок) — для site
      профиля; первый релиз сайта — `docs/reference/ecosystem.md`.

### 3. DNS
- [ ] LE-HTTP-01 A-записи для сабдоменов:
      api.<DOMAIN>, app.<DOMAIN> (кабинет), minio.<DOMAIN>, s3.<DOMAIN>, www.<DOMAIN> (сайт).

### 4. Первые теги сервис-репо — make bump сразу после профиля
- [ ] После `/release` backend: `make bump SVC=backend TAG=<vX.Y.Z>`
      (правит `BACKEND_TAG` в `.env` на VPS, миграции нового тега, затем force-recreate).
- [ ] После `/release` кабинета (бэкенд уже в стеке): профиль `frontend` и сразу
      `make bump SVC=frontend TAG=<vX.Y.Z>`, затем `make accept SVC=frontend`.
- [ ] После `/release` сайта: профиль `site` и сразу
      `make bump SVC=site TAG=<vX.Y.Z>`, затем `make accept SVC=site`.
Порядок первого релиза кабинета и сайта на среде — `docs/reference/ecosystem.md § Handoff-блок релиза`.
```

### После печати

- Записать в `state/de-template.md § Применённые шаги`: «phase-b done».
- Перейти к Verify.

## После Verify

1. `make validate` зелёный.
2. `make check` зелёный.
3. Удалить `state/de-template.md` (онбординг закрыт).
4. Сообщить оператору: онбординг закрыт; следующий шаг — VPS среды ещё
   нет → `/bootstrap-vps`, уже поднят → `make ship` выкатывает
   развёрнутую инфру.
