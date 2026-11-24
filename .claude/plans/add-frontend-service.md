---
status: in-progress
parent: frontend:audit-program
blocked-by: —
---

# add-frontend-service — кабинет и бэкенд на стеке шаблона: сервис `frontend`, один origin, канон API

## Цель
Фаза P9 программы `audit-program` в шаблоне инфры. Кабинет (`<org>/frontend`) и бэкенд (`<org>/backend`) поднимаются
вместе на стеке шаблона из коробки: кабинет живёт на `app.<домен>` и ходит на `/api` того же адреса, edge ведёт `/api`
на бэкенд, а `compose/backend.yml` исполняет контракт бэкенд-шаблона на его HEAD. Канон экосистемы и обвязка хаба
говорят о кабинете и API правдой: контракт API — `openapi.json` на теге бэкенда, весть об изменении API доходит до
потребителей. Итог — на стенде шаблона с настоящими образами проходят вход и раздел «Пользователи».

## Контекст
- **Пути.** `M` = `/home/mm/git/stit-core/local/spa-audit`, `S` = `/home/mm/git/stit-core`. Трек работает в worktree
  `M/wt-add-frontend-service` (ветка `audit/add-frontend-service` от `f2199c3`); материалы трека — `P` =
  `M/add-frontend-service`. Соседи — только чтение: `S/go-backend-template` (в его дереве ничего не запускается —
  исходники берёт `git archive`), `S/spa-frontend-template`, `S/business-strategy-template`.
- **Программа и метод** — `S/spa-frontend-template/.claude/plans/audit-program.md` (фаза P9; «Решения»: один origin,
  CSP ставит образ кабинета, остальные заголовки — edge, одна поверхность — один форк) и правила `M/prompts.md`: этап →
  исполнитель → независимый валидатор → фиксы; шаг — коммит, план — тем же коммитом; push и `make ship` в фазе нет.
- **Находки** — `M/reports/`: `backend.md` (BCK-06, BCK-07, BCK-11, BCK-12; «Соседям» — три пункта infra),
  `security.md` (SEC-02, SEC-03, SEC-04, SEC-07; «Соседям» — строка infra), `strategy.md` («Соседям» — строка infra),
  `harness.md` (HAR-07 — первый релиз кабинета; «Соседям» — строка infra), строки infra в «Соседям» `code.md`, `ui.md`,
  `stack.md`. Покрытие «пункт → шаг или „Не входит“» — `P/coverage.md` (S1).
- **Контракт бэкенда** — `template/v1.4.0` (`6e677e7`, golibinfra v1.8.1; стенд собран с ревизии `4a37eab` — HEAD
  на 24.11, контрактные файлы те же): `.env.example`, `Dockerfile`, `Dockerfile.migrate`,
  `docs/reference/release.md`, накопитель `.claude/plans/handoff.md`, `openapi.json`. Образы api и
  migrate — distroless без shell, UID 65532, здоровье — `/app healthcheck`. Старт требует `APP_ENV`, `PG_DSN`,
  `JWT_SECRET`, `HTTP_CORS_ORIGINS` (адрес кабинета: им сверяется `Origin` изменяющего запроса с cookie сессии),
  `AUDIT_RETENTION_DAYS`, NATS с JetStream и стримами `user`, `verification`, без коллектора — `OTEL_SDK_DISABLED`;
  вне dev — ещё `JWT_AUDIENCE` и Mailer форка (эталон с dev-заглушкой писем стартует только при `APP_ENV=dev`); за
  прокси — `HTTP_TRUST_PROXY_HOPS=1`; `OIDC_*` не читает. Migrate — до api; откат релиза с миграцией приложения —
  `migrate down` его же образом, затем прежний тег; с миграцией кита — только выкаткой вперёд.
- **Контракт образа кабинета** пишет трек `harden-runtime` — `docs/reference/deployment.md` SPA (шаги S1 и S6 его
  плана `M/wt-harden-runtime/.claude/plans/harden-runtime.md`); дирижёр принял его 24.11: nginx stable без root,
  порт 8080, `GET /healthz`, запись только в `/tmp`, запуск с `read_only`, `tmpfs /tmp`, `cap_drop: ALL`,
  `no-new-privileges`;
  ключи env — `SENTRY_DSN` и `SENTRY_ENVIRONMENT` (у хаба — `${ENV}`), значение вне формата — код 1; `RELEASE` —
  версия образа, хаб её не задаёт; `API_BASE_URL` ключом образа не является — адрес API всегда `/api` своего адреса;
  CSP — на каждом ответе, остальные заголовки безопасности — edge; ассеты сжимает образ; `/api/` и dot-пути в образе
  — 404. До принятого образа эти же свойства несёт прототип аудита `M/security/proto/` (SEC-02…04, SEC-07).
- **Исходная картина** (`f2199c3`): `compose/frontend.yml` нет; `compose/backend.yml` — healthcheck через `wget`,
  которого нет в образе, без обязательных env, без NATS и migrate; `make bump` пересоздаёт сервис без зависимостей;
  `make check` без `.env` compose не разбирает (`compose syntax SKIP`).
- **Стенд** — «VPS в контейнере» по образцу `S/stit-ssr-audit/p7/stand.sh`: `P/stand.sh` — dind без проброса
  портов, клон ветки трека (и поверх — рабочее дерево), `.env` от `make new-env` (`ENV=dev`, `DOMAIN=p9.test`).
  Прогон — одним вызовом `M/exclusive.sh P/stand.sh run <сценарий>` (сценарии — `P/scenarios/`): поднять, проверить,
  погасить; «на стенде `X`» — команда `X` внутри прогона, `scurl` — `curl -sk` с `--resolve` на edge стенда. Образы
  и контейнер стенда — с префиксом `spa-audit-add-frontend-service`: бэкенд (api, migrate, seed-admin) — локальной
  сборкой из `git archive` ревизии `P/backend.rev`; кабинет — образ по контракту. Registry у стенда нет: образы
  сервис-репо загружены в его dockerd под `127.0.0.1:5000/p9/<svc>:<тег>`, тег без образа получает отказ pull.
  Условия дирижёра: образы стека — те, что закреплены в compose шаблона; перед запуском — 3 ГБ свободной памяти;
  после прогона на машине нет ни контейнера, ни тома, ни сети стенда.
- **Гейт шага:** `M/heavy.sh M/exclusive.sh make check` → `✓ check clean` (гейт зовёт `docker compose config`) и
  проверка шага; поломки против гейта — `M/exclusive.sh P/mutate.sh <набор>` в worktree `M/wt-add-frontend-service-exp`.
  **Гейт этапа:** проверки его шагов и регресс прошлых на свежем стенде — `P/stage-<этап>.sh`; исполнитель и,
  независимо, валидатор.

## Не входит
- Живой VPS и домен: сертификаты Let's Encrypt, DNS-записи, pull из registry с PAT, ansible-bootstrap — первый деплой
  проекта.
- Правки соседних репо. Образ и документ контракта кабинета, строки `PROXY` и `API` handoff `/release`, раздел «Dev
  против бэкенда» (BCK-11) — P2, P3 и P7 SPA; словарь `WHO`, правило `infra-impact` и образ с `cmd/seed-admin` — P10
  бэкенда. Что хаб от них ждёт — «Handoff».
- Дополнительные origin ключом `.env` (BCK-11, dev-сервер против бэкенда среды): список `HTTP_CORS_ORIGINS` среды —
  адрес её кабинета; локальная разработка против удалённого бэкенда — решение P3 SPA.
- Имена команд и ворот SPA в строке `<org>/frontend` канона — `strategy:sync`, ворота `/release`, строка `STRATEGY`
  handoff («Соседям» strategy): их вводят P6 и P7 SPA — строка бэклога с триггером «закрыты P6 и P7 SPA».
- Общий скилл `/plan`: пример `/api/v1/…` в `plan-template.md` (BCK-12) и корень из cwd в `validate-plan.sh`
  («Соседям» harness) правятся во всех шаблонах разом — сверка общих скиллов после P7 (Handoff программы).
- Multi-host split с бэкендом: роль `edge` с профилем `backend` не разбирается и на `f2199c3` (`depends_on` на сервис
  вне набора файлов роли) — строка бэклога; новые фрагменты входят в набор роли `edge`.
- Вторая кабинетная поверхность на том же VPS (её заводит `/add-service` по образцу `compose/frontend.yml`); замок
  не-прод (`staging@file`) для кабинета; аутентификация NATS; коллектор телеметрии; compose-фрагмент бота.
- Вопросы владельцу из отчётов: ритм пересборки образа кабинета (security, вопрос 6); общий origin сайта и кабинета
  («Соседям» ui) — решение программы: кабинет на своём адресе.

## Критерии приёмки
- [x] **AC1** — Кабинет — сервис стека из коробки: при профиле `frontend` выкатка образа из registry даёт здоровый
  сервис на `app.<домен>` — `/` и глубокая ссылка — 200 HTML, ассет, которого нет, — 404, `POST /` — не 200, запрос с
  чужим `Host` до сервиса не доходит, порт контейнера не опубликован; контейнер работает с корнем только для чтения,
  без capabilities и новых привилегий, не от root; образ, который не стал healthy (env вне формата), и тег без образа —
  отказ `make bump` с возвратом прежнего тега. Проверка: на стенде `make bump SVC=frontend TAG=<тег>` → код 0,
  `make ps` → `frontend` healthy; `scurl`-строки по списку; `docker inspect frontend` → `ReadonlyRootfs=true`,
  `CapDrop=[ALL]`, `no-new-privileges`; `docker exec frontend id -u` → не 0; `docker port frontend` → пусто;
  `FRONTEND_SENTRY_DSN` вне формата и тег без образа → код ≠ 0, в `.env` прежний тег
  - Подтверждено: на прототипе образа `M/exclusive.sh P/stand.sh run s5` → ✓ 58, ✗ 0: bump — код 0, healthy; `/`
    и глубокая ссылка — 200 HTML, ассета нет — 404, `POST /` и чужой `Host` — 404 edge; корень только для чтения,
    `CapDrop=[ALL]`, `no-new-privileges`, uid 101, порт не опубликован; образ не healthy, тег без образа,
    `FRONTEND_SENTRY_DSN` вне формата — код ≠ 0, тег прежний. Настоящий образ — S11
- [x] **AC2** — Один origin: API кабинета — `/api` его адреса. `https://app.<домен>/api/…` и `/api` без хвоста
  отвечает бэкенд, а не кабинет; `https://api.<домен>/…` отвечает тот же бэкенд; изменяющий запрос с cookie сессии и
  `Origin` кабинета бэкенд принимает, с чужим `Origin` — `403 ORIGIN_NOT_ALLOWED`; cookie сессии — host-only, с
  `Secure`, `HttpOnly` и `SameSite=Strict`; CORS с credentials не включён; `make validate` отказывает, когда адрес
  кабинета в роутерах и в `HTTP_CORS_ORIGINS` бэкенда разошёлся. Проверка: на стенде
  `scurl https://app.p9.test/api/users/me` →
  401 `application/problem+json`; вход админа стенда `POST /api/auth/login` → 200, `Set-Cookie` без `Domain`;
  `POST /api/auth/refresh` с cookie: `Origin: https://app.p9.test` → 204, `Origin: https://evil.test` → 403; в ответах
  нет `Access-Control-Allow-Credentials`; правка адреса в одном из трёх мест → `make check` красный
  - Подтверждено: s5 — `/api/users/me` и `/api` адреса кабинета, `api.p9.test` — `application/problem+json`
    бэкенда; вход 200, cookie host-only, `Secure`, `HttpOnly`, `SameSite=Strict`; refresh с `Origin` кабинета — 204,
    с чужим — 403 `ORIGIN_NOT_ALLOWED`; CORS-заголовков нет; `P/mutations/s5.txt` — адрес в каждом из трёх мест →
    `FAIL: cabinet origin`
- [x] **AC3** — Заголовки безопасности — один список: у ответов кабинета через edge по одному разу стоят
  `Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy` (edge) и
  `Content-Security-Policy` образа с `frame-ancestors 'none'` и `connect-src 'self'`; `X-Frame-Options` и
  `X-XSS-Protection` не ставит никто; у ответов `/api` на адресе кабинета — те же четыре заголовка edge, а
  `Cache-Control: no-store` бэкенда не переписан; ассеты, которые сжал образ, доходят сжатыми и с его заголовками
  кеша. Проверка: на стенде `scurl -o /dev/null -D - -H 'Accept-Encoding: gzip' https://app.p9.test/`, ассет из
  `index.html` и `…/api/users/me` → счёт заголовков по списку, `content-encoding` и `cache-control` ассета
  - Подтверждено: s5 на прототипе — у `/` и `/api` четыре заголовка edge по одному разу, CSP образа у `/` с
    `frame-ancestors 'none'` и `connect-src 'self'`, `X-Frame-Options` и `X-XSS-Protection` нет, ассет — `gzip` и
    годовой кеш, `no-store` бэкенда цел. Прототип ставит и три заголовка edge — edge их заменяет; настоящий образ — S11
- [x] **AC4** — Бэкенд-шаблон на его HEAD поднимается стеком хаба без правок compose: при профилях `postgres,backend`
  миграции проходят init-контейнером до api, NATS с JetStream — в стеке, api healthy по своей проверке, `/ready` — 200;
  IP клиента в аудите бэкенда — адрес клиента edge, а не Traefik; остановка укладывается в `stop_grace_period`;
  access-токен несёт `aud` сервиса, а при `ENV=prod` эталон отказывает в старте из-за dev-заглушки писем; каждый
  required-ключ `.env.example` бэкенда и каждый блок его накопителя с адресатом «проект» исполнен compose,
  `.env.example` хаба или каноном — либо назван в «Handoff». Проверка: на стенде первый разворот по канону хаба →
  `make ps`: `postgres`, `nats`, `backend` healthy, `backend-migrate` — exited 0; `docker exec backend /app healthcheck`
  → 0; вход с временного клиента сети `proxy` → его адрес в `audit_log`; `docker stop backend` → код 0 быстрее 35 с;
  `ENV=prod` → лог отказа; таблица `P/coverage.md § Бэкенд` — без пустых строк
  - Подтверждено: `M/exclusive.sh P/stand.sh run s3` → ✓ 32, ✗ 0: первый разворот, миграции раньше api, вход админа,
    `aud` в токене, IP клиента в аудите, остановка за секунды; `P/coverage.md § Бэкенд` — 12 строк ключей и 30 блоков
- [x] **AC5** — Выкатка бэкенда ведёт миграции: `make bump SVC=backend TAG=<новый>` прогоняет migrate нового тега до
  замены api; отказ миграции — отказ верба, прежний тег в `.env`, прежний api продолжает отвечать; релиз с миграцией
  откатывается вербом хаба в порядке `release.md` бэкенда — `migrate down` образом откатываемого релиза, затем
  `make bump` на прежний тег. Проверка: на стенде образ `<с миграцией>` → `make bump` → код 0, в логе
  `backend-migrate` версия схемы выросла раньше старта api; образ `<битая миграция>` → код ≠ 0, `/health` прежнего
  api — 200; откат по runbook → версия схемы и тег прежние, api healthy
  - Подтверждено: `M/exclusive.sh P/stand.sh run s4` → ✓ 50, ✗ 0: `-mig` — migrate раньше пересоздания api, схема
    7 → 8; `-badmig` — код ≠ 0, тег и контейнер api прежние, `/health` 200; откат — `make migrate SVC=backend
    CMD=down TAG=v1.0.0-mig`, затем `make bump` на `v1.0.0` → схема 7, api healthy
- [x] **AC6** — Смок и приёмка кабинета — машиной: `make status` печатает блок `-- frontend --` (liveness, `/` через
  edge, API кабинета: отвечает бэкенд и принимает `Origin` кабинета) без `ATTENTION` на здоровом стенде;
  `make accept SVC=frontend` — код 0; каждая поломка набора `P/coverage.md § Поломки` (роутер `/api` снят, чужой
  адрес в `HTTP_CORS_ORIGINS`, бэкенд остановлен, `read_only` снят, образ без CSP и другие) даёт красный `make check`,
  `ATTENTION` или красную приёмку. Проверка: на стенде `make status` → блок без `ATTENTION`;
  `make accept SVC=frontend` → код 0; набор поломок → пойманы все
  - Подтверждено: `M/exclusive.sh P/stand.sh run s6` → ✓ 40, ✗ 0: блок `-- frontend --` без `ATTENTION`, приёмка —
    код 0 (25 проверок); 11 поломок набора на стенде и 8 статических (`P/mutations/s5.txt`) — пойманы все
- [x] **AC7** — Гейт разбирает compose и без `.env`: `make check` на рабочей станции собирает модель стека при всех
  профилях на образцовом env из `.env.example` и отказывает на зависимости от неизвестного сервиса, `${VAR}` без
  декларации и образе без закреплённой версии. Проверка: в свежем worktree `make check` → `compose syntax PASS`,
  `✓ check clean`; три поломки по одной → `FAIL` с именем проверки
  - Подтверждено: `make check` → `compose syntax PASS (образцовый env, профили: backend,frontend,postgres,site,
    storage)`, `image pins PASS`, `✓ check clean`; `M/exclusive.sh P/mutate.sh s2` в свежем worktree — 7 поломок
    (среди них `:latest`, образ без тега, тег без версии `nats:alpine`, `$VAR` без декларации), пойманы все
- [x] **AC8** — Канон и обвязка хаба — про кабинет и бэкенд правдой: `docs/reference/ecosystem.md` (контракт API —
  `openapi.json` на теге бэкенда, потребители держат копию с локом; блок handoff с адресатом «потребители API» — фаза
  во `frontend/` и `mobile/` до выкатки ломающего бэкенда и порядок выкатки; кабинет из коробки и его первый релиз на
  среде; строка `<org>/frontend` по контракту strategy; одна поверхность — один форк), правило сабдоменов с названным
  исключением «один origin для кабинета», `CLAUDE.md`, `README.md`, `docs/reference/{architecture,runbook}.md`,
  `docs/getting-started.md`, правила, `docs/project/`, скиллы `add-service`, `stack-deep-dive`, `service-deep-dive`,
  `init-project`, `de-template`, `bootstrap-vps`, `smartdev`, `triage` — без утверждений «frontend добавляет
  `/add-service`», «SPA — external на CDN», «NATS вне шаблона», `OIDC_*`, healthcheck бэкенда через `wget`.
  Проверка: grep-список `P/coverage.md § Проза` → «должно быть» найдено, «не должно быть» пусто; чтение
  валидатором; `make check` → `frontmatter PASS`
  - Подтверждено: `P/prose.py` — строки S4–S10 и по всему дереву (`OIDC_`, `NATS вне`, `CDN`, `wget` пробы бэкенда)
    ✓ 177, ✗ 0; `make check` → `frontmatter PASS (18)`, `✓ check clean`; файлы шагов прочитаны автором, независимое
    чтение — валидатор этапа A2
- [ ] **AC9** — Критерий фазы программы — «`make check` зелёный; стенд шаблона проходит вход»: настоящие образы
  кабинета (`main` SPA после P5) и бэкенд-шаблона разворачиваются на свежем стенде по канону хаба; в браузере проходят
  вход, обновление сессии, выход с очисткой и раздел «Пользователи»; `make status` — без `ATTENTION`,
  `make accept SVC=frontend` — код 0; `compose/frontend.yml`, смок и приёмка сверены с контрактом образа кабинета пункт
  за пунктом. Проверка: отчёт `P/acceptance.md` — сценарий в браузере против стенда зелёный,
  AC1–AC8 повторены на настоящих образах, расхождения названы; `make check` → `✓ check clean`

## Шаги
### Этап A1 — сервисы стека
- [x] **S1** — Стенд и покрытие: `P/stand.sh` поднимает «VPS в контейнере» с образами бэкенда с его HEAD;
  `P/coverage.md` — пункты аудита → шаги, таблица env и блоков накопителя бэкенда, ожидания к образу кабинета,
  набор поломок, grep-список прозы; исходная картина на `f2199c3` записана
  - Проверка: `M/exclusive.sh P/stand.sh run baseline f2199c3` → always-on healthy, бэкенд на стеке `f2199c3` не
    healthy (факты — `P/baseline.log`); после прогона в `docker ps -a` нет `spa-audit-add-frontend-service`
    · Зависит от: —
  - Сделано: `P/stand.sh` (`build` — бинари бэкенда из `git archive` `4a37eab` без сети; `images`; `run`),
    `P/scenarios/`, `P/coverage.md`. Исходная картина — ✓ 11, ✗ 0: always-on healthy; с профилями
    `postgres,backend` `make deploy` — отказ (`container backend is unhealthy`), бэкенд в петле рестартов на первом
    же недостающем env (телеметрия без `OTEL_SDK_DISABLED`), `wget` из healthcheck в образе нет; стенд снят
- [x] **S2** — Гейт разбирает compose без `.env`: `compose syntax` — на образцовом env из `.env.example` при всех
  профилях; образ без закреплённой версии — отказ; пункт бэклога `validate-latest` закрыт
  - Проверка: в worktree `make check` → `compose syntax PASS`; поломки (зависимость от неизвестного сервиса, `${VAR}`
    без декларации, `:latest`) → `FAIL` каждая · Закрывает: AC7 · Зависит от: —
  - Сделано: `scripts/tools/validate.sh` — без `.env` модель стека собирается на образцовом env при всех профилях,
    новая проверка `image pins` (у образа digest или тег с цифрой версии; тег из `.env` и образ своей сборки —
    вне проверки), `.env coverage` видит и `$VAR` без скобок (compose, `.tpl`); поломки `P/mutations/s2.txt` —
    7 из 7: `compose syntax` ×2, `.env coverage` ×2, `image pins` ×3 (`:latest`, без тега, `nats:alpine`); пункт
    бэклога `validate-latest` удалён
- [x] **S3** — Бэкенд по контракту бэкенд-шаблона («Соседям» backend п. 3, security — `HTTP_CORS_ORIGINS`):
  `compose/backend.yml` — проверка здоровья бинарём, env (в том числе адрес кабинета для `Origin`), init-контейнер
  `backend-migrate`, срок остановки; `compose/nats.yml` — JetStream в сети `backend-net`; секция `profile backend` в
  `.env.example` без `OIDC_*`; роль `edge`, подсказки `make new-env`; строки документов, которые шаг делает неправдой
  - Проверка: на стенде профили `postgres,backend`, `make deploy` → по AC4; `scurl https://api.p9.test/api/users/me` →
    401 `application/problem+json`; вход админа → 200 · Закрывает: AC4 · Зависит от: S1, S2
  - Сделано: `compose/backend.yml`, `compose/nats.yml` (nats 2.14.10), `.env.example` (`AUDIT_RETENTION_DAYS`, без
    `OIDC_*`), роль `edge`, `make new-env`; смок контейнеров не считает упавшим отработавший init-контейнер; правила
    `multi-env`, `secrets-and-env`, `compose-and-services`, `/de-template`, `CLAUDE.md`, `architecture.md`,
    `docs/project/` — по факту. Стенд (`P/scenarios/s3.sh`) → ✓ 32, ✗ 0; поломки гейта `P/mutations/s3.txt` — 4 из 4.
    Роль `edge` с бэкендом — строка бэклога `split-edge-backend`: наборы ролей гейт не собирает
- [x] **S4** — Выкатка бэкенда ведёт миграции: `make bump` прогоняет migrate нового тега до пересоздания api (отказ
  миграции api не трогает) и выкатывает сервис с зависимостями, возврат на прежний тег — без них; верб миграций
  `make migrate SVC=backend CMD=down|version`; runbook — откат релиза с миграцией
  - Проверка: на стенде `make bump SVC=backend` образами `<с миграцией>` и `<битая миграция>` и откат → по AC5;
    `make bump` сервиса без зависимостей — как прежде · Закрывает: AC5 · Зависит от: S3
  - Сделано: `make bump` гоняет `<svc>-migrate` нового тега разовым запуском до пересоздания сервиса (отказ — прежний
    тег, сервис не тронут), выкатывает с зависимостями, возвращается без них; верб `make migrate SVC= CMD= [TAG=]`;
    runbook — «Выкатка бэкенда: миграции и откат» (ремонт dirty, api не поднялся после миграций, откат релиза;
    релиз с миграцией кита — только выкаткой вперёд); словарь вербов, правила, канон — по факту. Стенд
    `P/scenarios/s4.sh` (образы `-mig`, `-badmig`, `-badapi`) → ✓ 50, ✗ 0; `make bump SVC=landing` — прежним путём
- [x] **S5** — Кабинет в стеке (BCK-06, SEC-02, SEC-03, SEC-04, SEC-07; «Соседям» backend п. 2, security, code,
  stack): `compose/frontend.yml` — сервис `frontend` на `app.${DOMAIN}` (профиль `frontend`, env по контракту образа,
  проверка здоровья, запуск только для чтения и без привилегий), роутеры `frontend` и `frontend-api` (`/api` адреса
  кабинета → сервис `backend`) с цепочками edge; секция `profile frontend` в `.env.example`, роль `edge`, `app` в
  DNS-preflight, запись `DOMAIN` — отказ и при профиле `frontend`, подсказки `make new-env`; `make validate` держит
  один адрес кабинета; строки документов, которые шаг делает неправдой
  - Проверка: на стенде `make bump SVC=frontend TAG=<тег>` → по AC1; `scurl`-строки AC2 и AC3; правка адреса кабинета
    в одном из трёх мест → `make check` красный · Закрывает: AC1, AC2, AC3 · Зависит от: S3
  - Сделано: `compose/frontend.yml` (env по контракту, проба — HEALTHCHECK образа, только чтение, без привилегий;
    роутеры `frontend` и `frontend-api` → `backend`), секция `profile frontend`, роль `edge`, `app` в DNS-preflight,
    `DOMAIN` — отказ при профиле `frontend`, `make new-env`; `make validate` — проверка `cabinet origin`; Docker
    Engine ≥ 25 (`start_interval`) — и при профиле `frontend` (runbook, `make doctor`); канон, правила,
    `docs/project/`, скиллы — по факту. Стенд `P/scenarios/s5.sh` на прототипе образа → ✓ 58, ✗ 0;
    поломки `P/mutations/s5.txt` — 8 из 8
- [x] **S6** — Смок и приёмка кабинета машиной: `smoke.d/90-frontend.sh`, `make accept SVC=frontend`; гейт этапа A1
  - Проверка: на стенде `make status` → `-- frontend --` без `ATTENTION`; `make accept SVC=frontend` → код 0; набор
    поломок → пойманы все; `P/stage-a1.sh` на свежем стенде → ✗ 0 · Закрывает: AC6 · Зависит от: S4, S5
  - Сделано: смок `-- frontend --` (здоровье по HEALTHCHECK образа, `/` через edge с CSP образа, `/api` — бэкенд,
    `Origin` кабинета бэкенд пропускает) и приёмка `scripts/tools/accept-frontend.sh` за `make accept SVC=frontend`
    (запуск, смок, адрес, заголовки, один origin); словарь вербов, `architecture.md` — по факту. Стенд
    `P/scenarios/s6.sh` → ✓ 40, ✗ 0; `P/coverage.md § Поломки` — пойман весь набор; гейт этапа `P/stage-a1.sh` → ✗ 0

### Этап A2 — канон и обвязка
- [x] **S7** — Канон экосистемы `docs/reference/ecosystem.md` (BCK-07; «Соседям» backend п. 1, strategy; HAR-07 —
  сторона хаба): контракт API — `openapi.json` на теге бэкенда, потребители держат копию с локом; шаг разбора блока
  handoff для потребителей API — фаза во `frontend/` и `mobile/` до выкатки ломающего бэкенда, порядок выкатки; кабинет
  из коробки и первый релиз кабинета на среде; строка `<org>/frontend` по контракту strategy; одна поверхность — один
  форк; строка бэклога о сверке строки после P6 и P7 SPA
  - Проверка: grep-список § Проза по файлу → ✗ 0; `make check` → зелёный · Закрывает: AC8 · Зависит от: S6
  - Сделано: канон — бэкенд и кабинет сервисами стека, строка `<org>/frontend` по контракту strategy, контракт образа
    и «одна поверхность — один форк», контракт API, шаг `WHO` с порядком ломающей выкатки, первый релиз кабинета,
    откат с миграцией приложения и кита; номер шага в runbook, фазы потребителей в `/plan` хаба (`program.md`),
    бэклог `frontend-strategy-line`. `P/prose.py S7` → ✓ 18, ✗ 0; `make check` → `✓ check clean`
- [x] **S8** — Документы хаба: `CLAUDE.md`, `README.md`, `docs/reference/architecture.md` (схема, сети, данные, роли,
  «что не в шаблоне»), `runbook.md` (сигналы `-- frontend --`, приёмка кабинета, сбои кабинета и бэкенда),
  `docs/getting-started.md`
  - Проверка: grep-список § Проза по этим файлам → ✗ 0; `make check` → зелёный · Закрывает: AC8 · Зависит от: S7
  - Сделано: `CLAUDE.md` и `README.md` — контракт API и блок потребителям, первый тег сервис-репо — `make bump`;
    `architecture.md` — схема с кабинетом и `app.D/api`, бэкенд, данные, роль `edge`, бот и следующая поверхность;
    runbook — «Кабинет не поднимается…», сбои старта бэкенда (env, Mailer вне dev, шина), DNS `app`, `нет пробы`,
    откат с миграцией приложения и кита; `getting-started.md` — DNS, профили движков и сервис-репо, бэкенд и кабинет.
    `P/prose.py S8` → ✓ 27, ✗ 0; `make check` → `✓ check clean`
- [x] **S9** — Правила и `docs/project/` (SEC-07; «Соседям» security — «не path-based», `read_only`): `traefik-routing`
  — исключение «один origin для кабинета»; `compose-and-services` — статика без root и только для чтения,
  init-контейнер, выкатка с зависимостями; `multi-env`, `secrets-and-env`, `make-first`; `docs/project/README.md` и
  шаблоны — кабинет строкой `frontend` (`hosting: here`, профиль `frontend`)
  - Проверка: grep-список § Проза по `.claude/rules/` и `docs/project/` → ✗ 0; `make check` → `frontmatter PASS`,
    зелёный · Закрывает: AC8 · Зависит от: S8
  - Сделано: `traefik-routing` — исключение с причиной (cookie host-only), следующая кабинетная поверхность;
    `compose-and-services` — «Статика без root», «Init-контейнер миграций», бамп с зависимостями, откат;
    `multi-env`, `secrets-and-env` — `FRONTEND_TAG`, первый тег сервис-репо; `make-first` и `Makefile` — откат с
    миграцией приложения и кита; `docs/project/` — `here` и у кода в своём репо, `external` — чужой хостинг, одна
    поверхность — один форк, кабинет и бэкенд в шаблонах; бэклог `cabinet-surfaces-gate`. `P/prose.py S9` → ✓ 33,
    ✗ 0; `make check` → `frontmatter PASS`, `✓ check clean`
- [x] **S10** — Скиллы хаба знают кабинет («Соседям» security — заготовка `/health`, harness — вводные `/add-service`):
  `add-service` (кабинет из коробки, вариант «следующая кабинетная поверхность», проверка здоровья — по контракту
  образа), `stack-deep-dive` (канон сабдоменов с исключением, сети, профили), `service-deep-dive`, `init-project`,
  `de-template` (профиль `frontend`, прунинг, next-steps), `bootstrap-vps`, `smartdev` и `triage` (блок
  `-- frontend --`); гейт этапа A2
  - Проверка: grep-список § Проза по `.claude/skills/` → ✗ 0; `make check` → `frontmatter PASS`, зелёный; регресс
    `P/stage-a1.sh` → ✗ 0 · Закрывает: AC8 · Зависит от: S9
  - Сделано: `add-service` — вводные из контракта сервис-репо, проба по контракту образа вместо `wget /health`,
    вариант «следующая кабинетная поверхность»; `stack-deep-dive`, `service-deep-dive` — `here` и у кода в своём репо,
    `app` с исключением `/api`, проба бэкенда — бинарь, кабинета — HEALTHCHECK образа; `init-project`, `de-template`,
    `bootstrap-vps` — сервис `frontend`, первый тег `make bump`, DNS `app`; `smartdev`, `triage`, `dr-restore` — блок
    `-- frontend --`, сбои кабинета и бэкенда. Гейт этапа: `P/prose.py` — весь список ✓ 177, ✗ 0; `make check` →
    `frontmatter PASS`, `✓ check clean`; `P/stage-a1.sh` на `8fd462d` с деревом шага — s3–s6 ✓ 32/50/58/40, поломки
    s2, s3, s5 — ✗ 0

### Этап B — сквозной стенд (после фазы P5 SPA)
- [ ] **S11** — Контракт образа кабинета сверён: `compose/frontend.yml`, смок, приёмка и канон — против
  `docs/reference/deployment.md` SPA пункт за пунктом; расхождения исправлены или названы в «Handoff»; образ без
  HEALTHCHECK `make bump` выкатывает с кодом 0 (ловят смок и приёмка) — решено, держит ли его `make bump`, и runbook
  это называет
  - Проверка: таблица `P/coverage.md § Образ кабинета` — без пустых строк; на стенде с образом `main` SPA
    `make accept SVC=frontend` → код 0 · Закрывает: AC1, AC3, AC9 · Зависит от: S10
- [ ] **S12** — Сквозной прогон на свежем стенде: образы кабинета и бэкенда из registry стенда, первый разворот по
  канону хаба, сценарий в браузере — вход, обновление сессии, выход с очисткой, раздел «Пользователи»; набор поломок;
  регресс этапов A1 и A2
  - Проверка: `P/stage-b.sh` → ✗ 0; сценарий в браузере против стенда → зелёный; отчёт
    `P/acceptance.md` · Закрывает: AC9 · Зависит от: S11
- [ ] **S13** — Закрытие: хвосты — строками в `backlog.md`, отчёт в программу (статус фазы, подтверждения критериев,
  «Handoff»), план удалён; гейт
  - Проверка: `make check` в свежем worktree → `✓ check clean` · Закрывает: AC9 · Зависит от: S12

## Решения
- Кабинет — сервис стека из коробки (профиль `frontend`), как сайт, а не образец в `/add-service`: первый релиз
  кабинета не начинается со сборки compose руками; `/add-service` остаётся следующей кабинетной поверхности.
- Роутер `/api` адреса кабинета живёт в `compose/frontend.yml` и ссылается на сервис `backend`: всё про адрес
  кабинета — в одном файле, `/de-template` прунит его целиком, а бэкенд знает о кабинете одно — `HTTP_CORS_ORIGINS`.
  Ссылку на сервис другого контейнера подтвердил стенд S5.
- Адрес кабинета — литерал `app.${DOMAIN}` в роутерах и в `HTTP_CORS_ORIGINS`, без ключа `.env`: один канонический
  адрес; согласие трёх мест держит `make validate`, по смыслу — проба `Origin` в смоке и приёмке.
- NATS — свой файл в профиле `backend`: без шины эталон бэкенда не стартует, секретов у неё нет — отдельный профиль
  был бы лишней ручкой. Версия образа — 2.14.10: минор, на котором проверен кит (`testkit` golibinfra v1.8.1 —
  2.14.6), последний патч ветки на 24.11.2026 (github.com/nats-io/nats-server/releases; 2.14.9 закрывает
  CVE-2026-111943).
  Аутентификации нет: шина слушает только `backend-net` (internal), в сети — сервисы стека; пересмотр — вынос шины на
  другой хост или чужой сервис в этой сети.
- Миграции — init-контейнером `backend-migrate` (имя — как у образа `<репо>-migrate` релиза бэкенда): `backend` ждёт
  его (`service_completed_successfully`), и `make deploy` ведёт миграции сам. `make bump` прогоняет migrate нового
  тега отдельным запуском до пересоздания api, затем выкатывает сервис с зависимостями — недостающие postgres и nats
  поднимаются; возврат на прежний тег — без зависимостей: прежний migrate на новой схеме падает. Проба compose v5.5
  (24.11): при отказе зависимости `up --force-recreate <svc>` оставляет сервис пересозданным и не запущенным, а
  `compose run` init-контейнера сервис не трогает и сам поднимает его зависимости.
- Init-контейнер для `make bump` и `make migrate` — сервис `<svc>-migrate` в стеке (`compose config --services`): имя
  образа migrate релиза бэкенда, один способ найти. `make migrate` отдаёт `CMD` образу как есть, `TAG=` — образ другого
  релиза без правки `.env`: после возврата `make bump` схему нового релиза откатывает только его migrate.
- Ремонт dirty — без верба: runbook даёт общий способ (прежняя версия без флага, `make migrate CMD=up`) и отсылает к
  блоку INFRA-HANDOFF релиза — что оставила миграция, разбирают руками.
- `HTTP_SHUTDOWN_DRAIN_DELAY` не задаётся: экземпляр один, пауза только продлевает простой выкатки;
  `stop_grace_period` — 35 с по блоку накопителя бэкенда.
- Гейт разбирает compose на образцовом env (S2) раньше правок compose: без него поломка зависимости или отступа
  доезжала бы до стенда, а валидатор в свежем worktree проверял бы только YAML.
- Этап A1 принимается на образе кабинета по контракту — прототипе аудита `M/security/proto/`, если образ
  `harden-runtime` к S5 не принят: хаб не ждёт соседний трек; этап B повторяет приёмку на настоящем образе.
- Образы бэкенда стенда — локальной сборкой из `git archive` (как `test/stack` бэкенда), рантайм-стадия — релизного
  `Dockerfile`: в дереве бэкенда ничего не запускается, SSH-ключ оператора не нужен.
- Стенд — `ENV=dev`: вне dev эталон бэкенда не стартует с dev-заглушкой писем, и её отказ идёт раньше проверки
  небезопасных настроек (контроль на стенде: без `JWT_AUDIENCE` отказ при `ENV=prod` тот же). Ключи «вне dev»
  проверены там, где их видно в dev, — `aud` в access-токене; остальное — чтением блоков накопителя.
- IP клиента AC4 сверяется по `audit_log.ip`, а не по журналу бэкенда: журнал запросов бэкенда IP клиента не несёт,
  адрес с учётом `HTTP_TRUST_PROXY_HOPS` пишет аудит входа (факты S3 — `P/coverage.md § Бэкенд`).
- Смок контейнеров не считает упавшим одноразовый контейнер (`restart: "no"`), завершившийся с кодом 0: иначе
  init-контейнер миграций давал бы `ATTENTION` на каждом `make status`.
- Роутер `frontend` — как у сайта: только `GET` и `HEAD`, с `retry`; без `compress` — ассеты сжимает образ (решение
  `harden-runtime`), у сжатия один участник. Env образа хаб задаёт по его контракту: `SENTRY_DSN` из ключа `.env` и
  `SENTRY_ENVIRONMENT=${ENV}`; адреса API и версии выпуска среди ключей нет.
- Свойства запуска кабинета (только чтение, без привилегий) статикой `make validate` не проверяются: это свойства
  запущенного контейнера — их держит `make accept SVC=frontend`.
- Проба здоровья кабинета — HEALTHCHECK образа, compose задаёт только частоту: контракт обещает пробу на `/healthz`,
  а не инструмент для неё в образе. `cabinet origin` сверяет записи хоста, а не литерал `app.`: форк вправе назвать
  кабинет иначе — одинаково в трёх местах. `DOMAIN` не той записи при профиле `frontend` — отказ preflight: бэкенд
  сверяет `Origin` с `https://app.<DOMAIN>` буквально, и изменяющие запросы кабинета с cookie получили бы 403.
- Сразу после `make bump` edge до ~2 с отвечает 500, пока Traefik не перечитал контейнеры (`providersThrottleDuration`,
  static-конфиг — «Сначала спросить»): свойство стека, а не кабинета — смок и приёмка S6 ждут ответа адреса.
- Пробы API у смока и приёмки — без учётных данных: `POST` на несуществующий путь `/api/…` с cookie сессии
  (`access_token` — имя из контракта API) данных не меняет. Пробу с чужим `Origin` делает только приёмка: каждая
  оставляет у бэкенда WARN и счёт в `http_origin_rejections_total`, а смок зовут часто. Процессы кабинета приёмка
  смотрит `docker top` с хоста: инструментов в образе контракт не обещает.
- Приёмка кабинета — свой файл `scripts/tools/accept-frontend.sh`, `accept.sh` передаёт ему `SVC=frontend`: приёмка
  сайта не тронута — стенд трека сайт не поднимает и её регресс не проверил бы.
- Слово дирижёра (24.11). Контракт образа кабинета принят: перед S5 сверяется таблица `deployment.md` ветки
  `audit/harden-runtime`; пока образ не принят, S5 идёт на прототипе, расхождения — в «Handoff» для S11. Этап B идёт
  сценариями SPA из P5 против адреса стенда, второго набора сценариев нет. Роль `edge` с бэкендом чинится в S3, если
  правка лежит в файлах шага и её ловит гейт после S2, иначе — строка бэклога с триггером.
- Блок для потребителей API — шаг `WHO` перед `ACTION`: стеком его не применить, а порядок важен до бампа. Ломающая
  правка: кабинет, понимающий оба контракта, — до бэкенда, иначе сразу после; приложение — в магазины до бэкенда, а
  правку, которую не переживут его прежние версии, решает фаза бэкенда: их у пользователей не выкатить.
- Строка `<org>/frontend` — состав контракта strategy, без команд кабинета: снимок, ворота и строки handoff вводят
  P3, P6, P7 SPA (бэклог `frontend-strategy-line`). «Одна поверхность — один форк» у кабинета — правило канона хаба по
  решению программы: раздел правил `<org>/frontend` в strategy заводит P8.
- Список § Проза прогоняет `P/prose.py`: шаблон — code span, обратная кавычка внутри — `.`; строки S5 переписаны
  так, смысл тот же.
- Первый тег бэкенда, кабинета и сайта в путях онбординга — `make bump` сразу после профиля, движки — `make ship`:
  профиль сервис-репо без тега роняет `make deploy`, а тег руками в `.env` — второй способ выкатки.
- `hosting: external` — сервис на чужом хостинге; код в своём репо (бэкенд, кабинет, сайт, бот) — `here`: его образ
  выкатывает хаб. Вторую кабинетную поверхность гейт, смок и приёмка не сверяют — правило это называет, машина —
  бэклог `cabinet-surfaces-gate` с триггером.
- Заготовка пробы в `/add-service` — команда из контракта образа, а не `wget …/health`: у distroless-бэкенда `wget`
  нет, а статика кабинета на любой путь отвечает 200 запасной страницей — такая проба врёт в обе стороны.

## Handoff
- SPA (`harden-runtime`, P7): ожидания хаба к образу кабинета — `P/coverage.md § Образ кабинета`; в `deployment.md`
  и в порядке первого выпуска handoff — адрес `app.<домен>` и маршрут `/api` → `backend`; из заголовков безопасности
  образ ставит только CSP; имя сервиса хаба (`infra-svc`) у форка кабинета. Хаб берёт тест пробы здоровья из
  HEALTHCHECK образа и задаёт только частоту: образ без HEALTHCHECK выкатился бы без проверки здоровья (сверка — S11).
- Бэкенд (P10): образ с `cmd/seed-admin` не выпускается — первого администратора среды завести нечем; `WHO` — словарь
  адресатов, по которому хаб разбирает блок; хаб гоняет migrate тега при каждом `make bump` — откат релиза с миграцией
  кита идёт выкаткой вперёд; вне dev эталон не стартует, и отказ заглушки писем заслоняет проверку настроек — ветку
  «вне dev» стенд шаблона не проверяет.
- Оператору форка, у которого бэкенд уже в стеке: в `.env` — `AUDIT_RETENTION_DAYS`, `OIDC_*` не читаются; профиль
  `backend` поднимает ещё `nats` и `backend-migrate`; вне `ENV=dev` бэкенду нужен Mailer форка.
- Соседям — канон хаба (короткие `ecosystem.md`: SPA — P7, strategy — P8 S16, бэкенд — P10, mobile — «Handoff»
  программы): контракт API — `openapi.json` на теге бэкенда, копия с локом у кабинета и приложения (у SPA строка
  «OpenAPI — референс для рукописных zod-схем», mobile ждёт спеку по пути, которого у бэкенда нет); блок с адресатом
  «потребители API» хаб ведёт фазами потребителей до выкатки ломающего бэкенда; кабинет — сервис `frontend` стека на
  `app.<домен>`; одна кабинетная поверхность — один форк.

## Где мы сейчас
План принят дирижёром 24.11. Этап A1 (S1–S6) принят: перепроверка валидатора на `98a0079` — PASS
(`M/validation-add-frontend-service-A1.md`). Этап A2 (S7–S10) сделан: канон экосистемы про кабинет, контракт API и
блок для его потребителей, документы хаба, правила и `docs/project/`, скиллы; AC8 подтверждён, гейт этапа — `P/prose.py`
по всему списку и регресс `P/stage-a1.sh` — ✗ 0. Дальше — независимая проверка этапа A2 валидатором; этап B (S11) —
после фазы P5 SPA.
