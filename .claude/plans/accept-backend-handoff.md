---
status: blocked
parent: —
blocked-by: образы backend и frontend v0.1.0 в GHCR — для живого подъёма S6
---

# accept-backend-handoff — приём INFRA-HANDOFF бэкенда

## Цель
Хаб и локальная установка принимают блоки INFRA-HANDOFF бэкенда к его первому выпуску: env, корень и папка
проектов, тексты и паспорта сходятся с кодом бэкенда. Живой подъём — на образах `v0.1.0` из GHCR.

## Контекст
- Блоки — `../backend/.claude/plans/handoff.md`, их одиннадцать: env сервиса, снятый домен `verification`,
  миграции 0008–0013, `seed-admin` в образе, вход агента, образ distroless, папка проектов `PROJECTS_DIR`, снятые
  `listUsers` и `deleteUser` (хабу делать нечего), запись файлов карт в форк — от UID и GID процесса бэкенда.
- Живых установок нет: тегов у backend и frontend нет, образов в GHCR нет, `compose.local.yml` ждёт `v0.1.0`.
  Удаление таблиц миграцией 0008, метки 0009 и стрим `verification` на шине касаются только будущих установок.
- Миграций китов в пачке нет. Кабинет снятые операции не зовёт и своей копии `openapi.json` не держит: фазы
  потребителя нет.
- Образ бэкенда (`../backend/Dockerfile`, `../backend/docs/stack/service.md`): distroless python3 без shell, pip,
  git и Chromium; в нём `/app`, `/seed-admin` и утилита слоя КПО `/opt/layer-tools`; `USER 65532:65532`, группа
  процесса — не 0. Пишет в `/tmp` — снимок форка для утилиты, до 32 МиБ, — и в папку проектов только файлы карт.
  Платформа — linux/amd64.
- `seed-admin` с адресом учётной записи задаёт пароль заново, снимает блокировку и закрывает все сессии; с другим
  адресом — код 1, запись не меняется (`EnsureAdmin` в `../backend/internal/domain/user/usecase.go`).
- Строки паспортов со `status: stable` меняются только словом владельца. Оно есть на три решения: печать PDF — из
  кабинета браузером, образ — distroless без Chromium; папка проектов — бэкенду на запись: он пишет только файлы
  карт, git не трогает; первый выпуск — только linux/amd64.

## Не входит
- Команда входа агента — пункт `local-agent-login` бэклога, свой план.
- Сервер: учётная запись, папка проектов, адрес агента — пункт `server-roles` бэклога.
- Push, теги и выпуски — с «да» владельца.
- Удаление стрима `verification`, durable `verification-*` и таблицы `outbox_verification`.

## Критерии приёмки
- [x] **AC1** — Бэкенду идёт один стрим `user`, тексты хаба не обещают ему заглушку писем и Mailer.
  Проверка: `git grep -n -E 'verification|Mailer|logmail|писем' -- compose .env.example docs .claude/skills/bootstrap-vps` → пусто
  - Подтверждено: `git grep -n -E 'verification|Mailer|logmail|писем' -- compose .env.example docs .claude/skills/bootstrap-vps` → пусто, код 1
- [x] **AC2** — Корень бэкенда только для чтения, `/tmp` — tmpfs, без привилегий; группа процесса установки — не 0.
  Проверка: итог модели установки на образцовом env — у `backend` `read_only: true`, `tmpfs: [/tmp]`,
  `cap_drop: [ALL]`, `no-new-privileges:true`; `make validate` → OK
  - Подтверждено: `scripts/local.sh config` на образцовом env → у `backend` `read_only` true, `tmpfs` ["/tmp"],
    `cap_drop` ["ALL"], `security_opt` ["no-new-privileges:true"], `user` "1000:1000"; `validate-local.sh` на нём
    же с `LOCAL_GID=0` → `backend: user — root или группа root (UID или GID 0)`, код 1; `make validate` → OK
- [x] **AC3** — Папка проектов смонтирована в бэкенд на запись; первый запуск и `make doctor` ждут права на чтение и
  запись. Проверка: `make validate` → OK, строка `local rules` — PASS
  - Подтверждено: `make validate` → `local rules PASS (образцовый env установки)`, `OK`; `scripts/local.sh config`
    на образцовом env → у bind папки проектов `read_only` нет; копия с `read_only: true` → `backend: папка проектов
    должна монтироваться один раз, на запись и по тому же пути`, код 1; первый запуск на папке 555 → `Нет прав на
    чтение и запись`, код 1
- [x] **AC4** — Тексты о повторном `seed-admin`, runbook, бэклог и память скиллов — по блокам бэкенда.
  Проверка: `make plan-check` → OK; `git grep -n 'снимает блокировку'` → строки установки, правил и бэклога
  - Подтверждено: `make plan-check` → `OK: планов 1, предупреждений 0`; `git grep -n 'снимает блокировку'` →
    `compose.local.yml:81`, `.claude/rules/secrets-and-env.md:41`, `.claude/plans/backlog.md:9` и этот план
- [x] **AC5** — Паспорта: образ distroless без Chromium, папка проектов на запись, повторный `seed-admin`, только
  linux/amd64. Проверка: `make project-check` → OK;
  `git grep -n -E 'amd64 и arm64|не distroless|только на чтение по тому же|запуск меняет' -- docs/project` → пусто
  - Подтверждено: `make project-check` → `OK (4 file(s) checked)`;
    `git grep -n -E 'amd64 и arm64|не distroless|только на чтение по тому же|запуск меняет' -- docs/project` → пусто, код 1
- [ ] **AC6** — Установка на образах `v0.1.0` поднимается и проходит чек-лист S6. Проверка: чек-лист S6
- [x] **AC7** — Файлы карт, которые бэкенд пишет в папку проектов, принадлежат человеку: процесс — от
  `LOCAL_UID:LOCAL_GID` из `.env`, модель с другим `user` гейт не пропускает. Проверка: `make validate` → OK; копия
  репо с `user: "65532:65532"` у бэкенда → `validate-local.sh` FAIL, код 1
  - Подтверждено: копия репо с `user: "65532:65532"` на образцовом env → `backend: user — не LOCAL_UID:LOCAL_GID из
    .env: файлы карт получат не владельца папки проектов`, код 1 (та же копия с прежней проверкой — код 0); модель
    репо на образцовом env → код 0; `make validate` → OK

## Шаги
- [x] **S1** — 30 мин: бэкенд стартует со стримом `user`, тексты без почты
  - Проверка: `make check` → зелёный; grep из AC1 → пусто · Закрывает: AC1
  - Сделано: `NATS_JS_STREAM_NAMES: user`; без заглушки писем и Mailer — `compose/backend.yml`, `.env.example`,
    runbook, getting-started, bootstrap-vps; в runbook — строка `no stream covers subjects`; срок журнала проекта
    в `.env.example` — 30 дней; `make check` → `✓ check clean`
- [x] **S2** — 30 мин: корень бэкенда только для чтения, группа процесса не 0
  - Проверка: `make check` → зелёный; итог модели установки · Закрывает: AC2
  - Сделано: `compose/backend.yml` — `read_only`, tmpfs `/tmp`, `cap_drop: [ALL]`, `no-new-privileges`;
    `validate-local.sh` держит их и группу не 0, `make up` с группой root отказывает; architecture и runbook
    (`read-only file system`); `make check` → `✓ check clean`
- [x] **S3** — 40 мин: папка проектов на запись
  - Проверка: `make check` → зелёный · Закрывает: AC3
  - Сделано: bind папки проектов в `compose.local.yml` — без `read_only`; `validate-local.sh` ждёт монтирование на
    запись; первый `make up` и `make doctor` проверяют право на чтение и запись (`-r`, `-w`); паспорт бэкенда
    (строка `stable` по слову владельца), README, runbook, multi-env и память service-deep-dive — бэкенд пишет только
    файлы карт, git не трогает; `make check` → `✓ check clean`. Ветка `local install` у `make doctor` в хабе не идёт
    (нет `.env`): её проверит S6
- [x] **S4** — 30 мин: тексты `seed-admin`, runbook, бэклог, память скиллов
  - Проверка: `make check` → зелёный · Закрывает: AC4
  - Сделано: повторный `seed-admin` — в `compose.local.yml`, secrets-and-env и отказах `make up` (логин — тот же);
    runbook — раздел «Карты не грузятся» и база локальной установки в ремонте dirty; бэклог — вводные
    `local-agent-login`, `server-roles`, `local-verbs`, `local-live-smoke`; память service-deep-dive и init-project —
    образ, платформа, запуск, папка проектов; `make check` → `✓ check clean`
- [x] **S5** — 20 мин: строки паспортов по слову владельца
  - Проверка: `make check` → зелёный; grep из AC5 → пусто · Закрывает: AC5
  - Сделано: паспорт бэкенда — образ distroless без Chromium, PDF — кабинет браузером, папка проектов на запись,
    повторный `seed-admin` по коду, linux/amd64; stack и паспорт кабинета — linux/amd64. Правки — только в
    строках со словом владельца: `backend.md` 21–26, 29–31, 34–37, 66–67, `stack.md` 117–118, `frontend.md` 22 и
    53; `status: stable` не менялся; `make check` → `✓ check clean`
- [ ] **S6** — 1–1,5 ч: живой подъём в отдельном клоне на образах `v0.1.0`; в хабе `make up` не запускают
  - Проверка: чек-лист ниже · Закрывает: AC6 · Зависит от: S1, S2, S3
  - Подъём: папка проектов — копия `../backend/test/fixtures/strategy`, `LOCAL_PROJECTS_DIR=<папка> make up` без
    терминала; `make ps` — все сервисы healthy, учётной записи нет; `make doctor` — `local install` и
    `local rules` PASS.
  - Логи и схема: в `make logs SVC=backend` нет `no stream covers subjects` и `start failed`;
    `make migrate SVC=backend CMD=version` → у источника `app` версия 13.
  - Контейнер бэкенда (`docker inspect`): `ReadonlyRootfs` — true, у папки проектов `RW` — true, `User` —
    `LOCAL_UID:LOCAL_GID`.
  - Учётная запись: разовый `backend-seed-admin` с тестовыми данными; повтор с другим адресом → код 1, с тем же →
    код 0 и прежние сессии закрыты.
  - Вход агента и карты: `POST /api/auth/login` с `"agent": true`, JSON, без `Origin` → 200 и cookie;
    `GET /api/projects` → 200; `POST /api/projects` с путём форка и `Origin` адреса установки → проект;
    `POST /api/projects/{id}/load` → карты в базе; `GET /api/projects/{id}/maps` → `page`, `size`, `total`; путь
    вне папки проектов → 422 `PROJECT_STRATEGY_NOT_FOUND`.
  - Уборка: `make down`; тома теста и локальные образы `v0.1.0` удаляет владелец — иначе следующий `make up`
    остановится на чужом томе, а compose не скачает настоящий выпуск.
- [x] **S7** — 30 мин: файлы карт — человека
  - Проверка: `make check` → зелёный; мутация из AC7 · Закрывает: AC7
  - Сделано: `validate-local.sh` сверяет `user` бэкенда с `LOCAL_UID:LOCAL_GID` env-файла, root в UID или GID — свой
    отказ; `LOCAL_UID` и `LOCAL_GID` пишет только первый `make up`; комментарии `compose.local.yml`, нового `.env` и
    `make doctor`, README, multi-env — бэкенд читает и пишет от UID и GID человека; runbook — «Файлы карт отстают от
    кабинета» (`map files not written`); `make check` → `✓ check clean`

## Решения
- Умолчания необязательных env бэкенда (`../backend/docs/stack/config.md`) принимаем: значения там отмечены
  решёнными, перед сервисом один Traefik.
- Стрим `verification` и durable `verification-*` не удаляем и удаление не автоматизируем: на новой шине их нет,
  данные не копятся (retention `limits`, MaxAge 168h). Найдётся шина со стримом — удалить разово, с «да» владельца.
- Пустую `outbox_verification` оставляем: на новой базе её нет, схему меняют только миграции бэкенда.
- Учётную запись установки из образов заводит `/seed-admin` образа backend; у сервера пути нет — `server-roles`.
- `seed-admin` — только у новой базы (отметка — комментарий базы): пароль не хранится, а повтор закрывает все
  сессии, и агента тоже. Новый пароль — отдельной командой, пункт `local-verbs`.
- Окно миграции 0009 первой установке не нужно: пустая база проходит 0001–0013 разом. Живую установку обновляют,
  когда человек и агент не работают.
- Корень бэкенда — только для чтения, `/tmp` — tmpfs, без привилегий: контракт образа это допускает, образец —
  кабинет. Умолчания размера tmpfs хватает снимку форка до 32 МиБ.
- Печать PDF подготовки — из кабинета браузером: образ бэкенда остаётся distroless без Chromium.
- Папка проектов — бэкенду на запись: он пишет только файлы карт временным файлом и переименованием, git не трогает,
  коммитит человек или его агент; `stable`-строку паспорта о записи правит слово владельца.
- Первый выпуск образов — только linux/amd64; arm64 — пункт `ghcr-images` бэклога бэкенда.
- Файлы карт — человека: бэкенд установки работает от `LOCAL_UID:LOCAL_GID`, которые первый `make up` берёт из
  `id -u` и `id -g`; дальше `make up` `.env` не переписывает. Срок догона файлов `MAP_FILES_CATCHUP_INTERVAL` —
  умолчание бэкенда, 5 минут: ключа в модели установки нет.

## Handoff
- Оркестратор: push коммитов плана в `origin` и `github` — с «да» владельца.
- Бэкенд и кабинет: выпуск `v0.1.0` и образы в GHCR — с «да» владельца; без них нет S6.
- Бэкенд: в `docs/stack/config.md` нет `PG_MIGRATE_LOCK_TIMEOUT`, хотя на неё ссылаются блоки миграций 0008 и
  0009; блок `seed-admin` говорит, что его нет в образе, — действует блок образа.

## Где мы сейчас
Горизонт: S1–S5, S7 · масштаб: шаг — коммит на зелёном `make check`.
S1–S5 и S7 сделаны. Папка проектов — бэкенду на запись (S3), файлы карт в ней — человека: `user` бэкенда держит
гейт (S7). Открыт S6 — живой подъём по чек-листу: ждёт образы
backend и frontend `v0.1.0` в GHCR. На образах `v0.1.0` локальной сборки установка проверена частично: стек
healthy, учётная запись заведена, проект из папки проектов подключён, карты грузятся, карта читается целиком
и проходит схему слоя; остальные пункты чек-листа — на образах из GHCR. Строка паспорта бэкенда о корне только
для чтения — шаг S2 плана `local-agent-login`.
