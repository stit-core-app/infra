---
name: make-first
description: make-first дисциплина — все операции через `make <verb>` (единый словарь из Makefile), скрипты за таргетами напрямую не дёргаем. Список легитимных raw-docker исключений (restic/cscli/mcli/ls через `docker exec`, `docker compose config`, throwaway `docker run` в DR) и local-vs-remote split (authoring локально, ops на VPS). Грузится при правке Makefile, scripts/, скиллов.
paths:
  - "Makefile"
  - "scripts/**"
  - ".claude/skills/**/*.md"
---

# make-first

Единый интерфейс к репо — `make <verb>`. `make help` печатает сгруппированный словарь.
Скрипты за таргетами (`scripts/tools/*`, `scripts/*.sh`) реализуют детали — **напрямую их
не зови** из скиллов/доков: верб стабилен, путь скрипта — нет. Это держит один способ сделать
вещь и одно место для его эволюции.

## Словарь вербов

| Группа | Верб | Что |
|---|---|---|
| LOCAL | `up` / `down` | локальная установка на этом компьютере: первый запуск с вопросами, дальше — подъём / остановка, база остаётся |
| | `password` | новый пароль учётной записи (человек, в терминале): логин тот же, все входы закрываются; на сервере — и первая учётная запись, с рабочей станции — через `ssh -t` |
| | `update` / `rebuild` / `uninstall` | новая версия установки: `git pull` и `make up` / база заново из файлов стратегий (человек, в терминале), сбой возвращает прежнюю / удалить установку (человек, в терминале): контейнеры, тома, `.env`; образы — только с `IMAGES=1`, учебный проект (`app-data`) — с `APP_DATA=1` |
| | `agent-login` / `api M= P= BODY=` / `agent-logout` | вход агента в API установки или, из хаба, сервера по HTTPS (человек, в терминале) / запрос агента этим входом / закрыть вход агента |
| | `strategies [DIRS=]` / `strategy-add DIR=` / `strategy-remove DIR=` / `strategy-connect DIR= ORG= NAME= DESC=` | подключить стратегии (скилл `connect-strategies`): что подключено или поиск форков в папках, список до подключения / форк в список монтирования установки и из него / подключить проект входом агента |
| LOOP | `validate` / `doctor` / `check` | compose syntax+tpl+.env / live preflight / `validate`+`doctor`+`plan-check`+`project-check` |
| SHIP | `ship MSG="…"` / `deploy` / `render` | commit+check+push+(main)ssh-deploy / server-side / envsubst для `.tpl` |
| OPS | `ps` / `logs SVC=` / `restart SVC=` / `recreate SVC=` / `build SVC=` | статус / логи / рестарт / пересоздать (подхват нового значения `.env` или тега) / сборка образа сервиса (на VPS) |
| | `bump SVC= TAG=` | бамп image-тега: `<SVC>_TAG` в `.env` на VPS, миграции init-контейнером `<svc>-migrate` нового тега, force-recreate с зависимостями, ждёт healthy; отказ — возврат на прежний тег; `site` — и allowlist ботов (недостающие списки и те, что старше шести дней). Теги — строго через `.env` |
| | `migrate SVC= CMD=` | миграции init-контейнером `<svc>-migrate` разовым запуском: `CMD` — `version`, `up` или `down`, `TAG=` — образ другого релиза; откат релиза с миграцией приложения — `down`, затем `bump` на прежний тег, с миграцией кита — только выкаткой вперёд |
| | `backup` / `restore-pg SNAPSHOT=` | one-shot backup / restore postgres из restic |
| | `allowlist` | allowlist ботов в CrowdSec: сети вендоров по `configs/crowdsec/ai-bots.sources` и `robots.txt` сайта |
| | `accept SVC=site` / `accept SVC=frontend` | приёмка после деплоя машиной: сайта — по контракту сайта `infra-handoff.md` § Edge и § Боты (профиль среды — у контейнера), кабинета — по контракту его образа и канону хаба (запуск, адрес, заголовки, один origin); код 0 — зелёная |
| INTEL | `status` / `search Q= [P=]` | cockpit-сводка (локальный `status.sh` + серверный смок `== Server ==` по SSH при `.env.local`) / поиск по compose+configs+scripts+docs |
| PROVISION | `new-env` | bootstrap `.env` на чистом VPS |
| SETUP | `setup` | симлинк git-хуков (commit-msg, pre-commit) в `.git/hooks/` + PyYAML для frontmatter-проверки |
| META | `plan-check` / `project-check` | формат планов `.claude/plans/` / инфра-слой `docs/project/` (stack + сервисы) |
| | `bots-sources` | печать реестра ботов соседа `<org>/site` → `configs/crowdsec/ai-bots.sources` (локально, нужен сосед) |

Канонический gate перед claim «готово» / push — **`make check`** (validate + doctor + plan-check + project-check).

## Raw-docker — когда легитимно

Прямой `docker`/`docker compose` оправдан только там, где make-верба нет и команда говорит
сама за себя. Каждый такой вызов в доке/скилле помечай как explanatory (зачем именно raw):

- **`docker exec <c> <tool> …`** для инструмента внутри контейнера, у которого нет make-обёртки:
  `restic` (в `backup`), `cscli` (в `crowdsec`), `mcli` (в `minio`), `wget` к сайту изнутри (`docker exec site
  wget -qO- http://127.0.0.1:3000/robots.txt` — на не-прод edge без пароля отвечает 401).
  Пример: `docker exec backup restic snapshots --compact`.
- **`docker compose config`** — разбор отрендеренного compose при триаже (`make validate` его гоняет,
  но при отладке полезен напрямую).
- **`docker run --rm` throwaway** — эфемерный контейнер вне стека (например temp-postgres в DR для
  проверки дампа), не управляется compose-проектом.
- **`docker logs <svc>`** — быстрый взгляд при триаже; для одного сервиса предпочитай `make logs SVC=<svc>`.
- **Внутренности `scripts/deploy.sh`** (`docker compose up -d --force-recreate <consumer>` и пр.) —
  explanatory, описывают что делает сервер-side скрипт, а не инструкция звать руками.

## Local vs remote

Репо живёт на **рабочей станции оператора**: authoring / `validate` / `plan` / `ship` —
локально, живого стека тут нет. Ops-вербы (`ps`/`logs`/`restart`/`recreate`/`build`/`bump`/`migrate`/`backup`/
`restore-pg`/`allowlist`/`accept`) выполняются **на проектном VPS** и **сами проксируют туда**: sentinel — наличие
`.env` (живёт на сервере и в папке локальной установки). Нет `.env` (workstation) → верб уходит через
`scripts/tools/ssh.sh exec make <verb>` на VPS; есть `.env` (на VPS) → локальный `docker`. Произвольная
команда на VPS — `bash scripts/tools/ssh.sh exec '…'` (см. ниже).

Локальная установка (`ENV=local` в `.env`) — отдельный клон на компьютере человека: `ps`, `logs`,
`restart`, `recreate` и `migrate` там идут в её стек, вербы сервера отказывают (`server-only` в
Makefile, `deploy` — сам скрипт).

Connection (host/port/user/project) берётся из **`.env.local`** (workstation, gitignored —
`.claude/rules/env-local.md`), **не хардкодится**; fallback — `ansible/inventory.ini`. `make ship`
пушит и триггерит remote `deploy.sh`.

## SSH: произвольная команда на VPS

Канон произвольной remote-команды — **`bash scripts/tools/ssh.sh exec '<command>'`**, команда
**одной строкой в кавычках**. Это задокументированное исключение из make-first: make-обёртки
нет сознательно — make-слой добавляет лишний проход разбора (make → локальный shell → remote
shell) и ломает вложенные кавычки/`$`. Скрипт передаёт строку на VPS без перепарса (`printf %q`
+ remote `bash -lc`; login-shell заодно гарантирует `make`/`docker` в PATH):

```bash
bash scripts/tools/ssh.sh exec 'docker ps --format "{{.Names}}" | sort'
```

Остальные сабкоманды `ssh.sh` (`status`/`smoke`/`deploy`/`restart`/`logs`) — внутренности
make-вербов, напрямую их не зови: `make status` / `make ps` / `make logs SVC=` / `make restart SVC=`.

## Запреты

`docker volume rm`, `docker compose … down -v/--volumes`, `git push --force`, `--no-verify` —
блокирует `permissions.deny` в `.claude/settings.json` (теряют данные / историю). Если такое
реально нужно — это осознанный destructive-шаг с явным OK юзера (см. skill `dr-restore`).
