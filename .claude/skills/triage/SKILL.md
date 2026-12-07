---
name: triage
description: Red-арм cockpit'а — структурированный разбор инфра-падения (compose не стартует, сервис unhealthy / exited / в restart-loop, cert не выписан, render fail, deploy.sh упал, образ не пуллится, on-server drift). Найти корневую причину, не замазать симптом. smartdev чейнит сюда на `== Critical ==` ≠ none или ATTENTION в `== Server ==`; вызывай и когда юзер сообщает о поломке или присылает лог/трейс. Багфикс ведётся здесь, а не через plan.
---

# Skill: triage

Дисциплинированный разбор инфра-падения. Цель — **корневая причина**, не
«рестартни и авось пройдёт».

**Red-арм cockpit'а:** `smartdev` переключает сюда, когда `make status` дал
`== Critical ==` ≠ none (upstream-drift) или ATTENTION в `== Server ==` (unhealthy / exited /
restart-loop / host-pressure / edge / кабинет / сайт), либо задача = «сломалось». Багфикс ведётся здесь, а не через
`plan`: у фикса своя короткая RED→GREEN петля, план её только замедляет. Исключение —
research-spike, когда причина неясна после ≥2 попыток.

## Когда применять

- `make status` / `make ps` → unhealthy / restarting / exited
- `make ship`/`make deploy` упал
- сервис стартует с пустыми секретами; cert не выписывается; landing/сайт/кабинет не открывается; `make accept SVC=site`
  или `make accept SVC=frontend` красный
- Юзер кидает лог / трейс / «почему X не работает»

## Когда не применять

- Новая фича / новый сервис — это `add-service` или `plan`, не triage
- Опечатка, которую видно с первой строки, — просто чини

## Категории падений

| Тип | Признаки | Где смотреть |
|---|---|---|
| **compose не стартует** | `docker compose up` error, сервис не создаётся | `make validate` → `make doctor` → `docker compose config` (raw — debug-исключение make-first) |
| **healthcheck red** | `make ps` unhealthy / restarting | `make logs SVC=<svc>` — последние строки перед рестартом |
| **пустые секреты** | сервис падает на auth/DSN; env-значения пустые | `make doctor` (.env identity/coverage) — переменные профиля не заполнены в `.env` (оператор дописывает по `.env.example`) |
| **cert не выписан** | HTTPS не открывается, traefik спамит acme | `make logs SVC=traefik` + `grep -i acme` — DNS NXDOMAIN / LE rate-limit / HTTP-01 |
| **render fail** | `make render`/deploy падает на envsubst | `scripts/render-configs.sh` — отсутствующий `${VAR}` в `.env`, .tpl-синтаксис, профиль |
| **deploy.sh fail** | `make ship`/`make deploy` non-zero | где упал: `git pull --ff-only` (drift) / render-configs / compose `--wait` timeout |
| **pull образа** | `compose up` / `make bump` падает на pull (`manifest unknown`, `unauthorized`) | тег есть в registry? VPS залогинен в `REGISTRY_HOST`? путь `${REGISTRY_HOST}/${PROJECT_NAME}/<svc>` совпадает с тем, куда пушит `/release` сервис-репо? |
| **edge / сайт** | `ATTENTION` блоков `-- edge --`, `-- site --`; ✗ `make accept SVC=site`; боты получают 429 | `docs/reference/runbook.md`: таблицы `ATTENTION` и приёмки ведут в раздел сбоя |
| **кабинет** | `ATTENTION` блока `-- frontend --`; ✗ `make accept SVC=frontend`; обновление сессии и выход — 403 `ORIGIN_NOT_ALLOWED` | runbook: таблица `ATTENTION`, «Приёмка кабинета», «Кабинет не поднимается…»; `/api` не бэкенд — «Backend в restart-loop» |
| **бэкенд не стартует** | `backend` в restart-loop, `backend-migrate` — `exited (1)` | runbook: «Backend в restart-loop» (`"msg":"start failed"` в логе), «Выкатка бэкенда: миграции и откат» |
| **on-server drift** | на VPS вручную изменены отслеживаемые файлы (запрещено стандартом) | перенести нужное в Git, вернуть чистую рабочую копию на VPS и прогнать `make ship` |

## Шаги

### 1. Воспроизвести минимально

- Что именно красное? `make ps`, `make doctor`, `make logs SVC=<svc>`.
- Когда последний раз работало? `git log --oneline -10` — что изменил последний deploy; `git log refs/deploy/ok..HEAD`
  на VPS — коммиты, конфиги которых сервисы ещё не подхватили (деплой отказал после pull).
- Локально или только на VPS? (cert/healthcheck/.env — обычно VPS-only.)

Не гоняй весь стек — точечно тот сервис, что упал.

### 2. Прочитать сообщение целиком

Не первую строку — **целиком**. В compose/traefik выводе главное
часто в середине (после длинного wait-стека или списка ретраев). Читай до конца.

### 3. Сформулировать гипотезу и сверить сквозь слои

Не экономь на внутреннем размышлении (`thinking`) и не останавливайся на первой правдоподобной догадке: прокрути контрпримеры и гонки, сверь контракт сквозь все слои (`../strategy` ↔
код/образ сервиса ↔ `.env` и `.env.example` ↔ `compose/*.yml` (`mem_limit`, сети, пробы) и
`configs/*.tpl` ↔ живой процесс и логи) и проверь граничные режимы (холодный старт, рестарт, пустые
ключи, фоновые задания `crond`, лимиты памяти и `zram`). Одно проверяемое предложение: «X падает потому что Y».
- «postgres в restart-loop потому что `POSTGRES_PASSWORD` пуст в `.env` при активном `COMPOSE_PROFILES=postgres`»
- «backend unhealthy потому что контейнер создан до заполнения `.env` — нужен `make recreate SVC=backend`»
- «cert не выписан потому что `s3.$DOMAIN` → NXDOMAIN, HTTP-01 не проходит»

Несколько гипотез — выбирай самую дешёвую в проверке (`make doctor` секции часто сразу указывают) и раскручивай до первопричины, не маскируя симптом.

### 4. Фикс (минимальный, корневой)

Инфра ≠ TDD (нет unit-тестов). Но:
- Баг в скрипте (`deploy.sh`/`render-configs.sh`/`scripts/tools/*`) → добавь
  guard/проверку, чтобы не повторилось молча; верификация — `make check`.
- Баг в compose/configs → правь декларативно, не хот-фиксь на хосте.
- Причина вне этого репо → здесь она не чинится, назови её и владельца: нет образа/тега в
  registry — `/release` в сервис-репо (его обвязкой, из сессии корня проекта); VPS не залогинен
  в registry (`docker login` с PAT) или DNS-запись не указывает на VPS — оператор. Обходы (подмена тега,
  `:latest`) не делаем — они прячут причину до следующего деплоя.

### 5. Re-verify зелёный и чистота логов

```bash
make check               # полный локальный гейт (validate + doctor + plan-check + project-check)
make ps                  # healthchecks живых контейнеров (на VPS / через ssh.sh)
make logs SVC=<svc>      # убедись, что нет тихих WARN, ERROR и циклов ретраев
```
Для сайта и кабинета дополнительно прогони `make accept SVC=site|frontend`. Для cert — дождись
завершения retry-цикла в логах. Убери за собой любые временные диагностические файлы и контейнеры.

### 6. Устранение ручного дрейфа на VPS (`on-server drift`)

Ручные правки отслеживаемых файлов в `/opt/<p>-infra/` на сервере запрещены. Если на хосте обнаружен
грязный `git status` — перенеси осмысленное исправление коммитом в репозиторий, очисти локальные
правки отслеживаемых файлов на VPS и подтверди чистый `make deploy` (на сервере вручную правится
только `.env`).

### 7. Коммит

`fix(<scope>): <одна строка>`.

### 8. Когда застрял (2+ попытки)

1. Откатись к чистому состоянию (`git stash` / зафиксируй текущий red).
2. Сформулируй вслух юзеру: «думаю X, но проверка Y даёт Z, не хватает Q».
3. Делегируй subagent `explorer`: «найди, где задаётся/читается <X>».
4. Если всё равно — `plan` skill: research-spike (план именно на разведку, не на фикс).

## Anti-patterns

- ❌ Рестарт «чтобы прошло» или лечение первой догадкой без раскрутки до первопричины.
- ❌ Ручной SSH-хотфикс отслеживаемых файлов на хосте в обход Git.
- ❌ `docker compose down -v` / `docker volume rm` — теряет данные (блокирует `permissions.deny`, и правильно).
- ❌ Раздуть healthcheck-timeout вместо фикса причины unhealthy.
- ❌ «while we're at it» — раздувание охвата задачи в багфиксе. Фикс = маленький коммит; большое — `plan`.
