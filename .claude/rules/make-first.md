---
name: make-first
description: "Дисциплина make-first — все операции через make <verb> (make help), скрипты за целями напрямую не вызываем. Список легитимных вызовов docker, проксирование на VPS по .env-маркеру, локальная установка ENV=local и канал ssh.sh exec. Грузится при правке Makefile, scripts/ и скиллов."
paths:
  - "Makefile"
  - "scripts/**"
  - ".claude/skills/**/*.md"
---

# Дисциплина `make-first`

Единый интерфейс к репозиторию — `make <verb>`. Полный перечень целей печатает `make help`, сводка по
группам приведена в `CLAUDE.md § Команды`, единый гейт перед коммитом и пушем — **`make check`**.
Скрипты в `scripts/` и `scripts/tools/` реализуют внутреннюю механику целей — **не вызывай их
напрямую** из скиллов и документации (кроме канала `ssh.sh exec` ниже): имя `make`-команды стабильно,
а расположение скриптов — внутренняя деталь.

## Когда допустим прямой `docker`

Прямой вызов `docker` / `docker compose` уместен только там, где отдельной `make`-цели нет. В
документации и скиллах всегда поясняй назначение такого вызова:

- **`docker exec <container> <tool> …`** — обращение к утилите внутри контейнера: `restic` (в
  `backup`), `cscli` (в `crowdsec`), `mcli` (в `minio`), внутренняя проба сайта мимо замка edge
  (`docker exec site wget -qO- http://127.0.0.1:3000/robots.txt`) или `/app healthcheck` бэкенда.
- **`docker compose config`** — точечный разбор итоговой модели Compose при отладке (`make validate`
  проверяет серверную и локальную модели автоматически).
- **`docker run --rm`** — временный изолированный контейнер вне стека (например, проверочный
  PostgreSQL на квартальной DR-тренировке — после проверки сразу удаляется).
- **`docker logs <svc>`** — чтение логов напрямую на VPS при синтаксическом сбое `.env` (`ENV-ERR`),
  когда `make`-цели остановлены защитой `preflight-env.sh`; в штатной работе используй
  `make logs SVC=<svc>`.

## Рабочая станция, локальная установка и VPS (маркер `.env`)

Авторская работа в хабе (`validate`, `plan-check`, `project-check`, `ship`, `template-update`) идёт на
рабочей станции оператора. Операционные команды (`ps`, `logs`, `restart`, `recreate`, `build`,
`bump`, `migrate`, `backup`, `restore-pg`, `allowlist`, `accept`) маршрутизируются автоматически по
наличию `.env` и значению `ENV`:

- **Локальная установка (`ENV=local` в `.env`)** — отдельный клон на компьютере пользователя:
  `up`, `down`, `password`, `update`, `rebuild`, `uninstall`, `strategies*`, `agent-login`, `api`,
  `agent-logout`, а также `ps`, `logs`, `restart`, `recreate` и `migrate` работают с её моделью через
  `scripts/local.sh`; чисто серверные вербы (`render`, `build`, `bump`, `backup`, `allowlist`,
  `accept`, `restore-pg`, `deploy`) блокируются (`server-only`).
- **Рабочая станция хаба (`.env` отсутствует)** → `Makefile` проксирует ops-команду через
  `bash scripts/tools/ssh.sh exec make <verb> …` на VPS (подключение из `.env.local`, резерв —
  `ansible/inventory.ini`).
- **На самом VPS (`.env` присутствует, `ENV != local`)** → выполняется локальный `docker compose` или
  проверочный скрипт.

## Произвольная команда на VPS по SSH

Единственное штатное исключение из `make-first` — **`bash scripts/tools/ssh.sh exec '<command>'`**
одной строкой в кавычках (используется только для диагностики и чтения состояния, никогда — для
ручных правок отслеживаемых в Git файлов!). Отдельной цели `make ssh` нет намеренно: двойной разбор
строки в `make` и локальном шелле ломает вложенные кавычки и `$`. Скрипт экранирует аргумент через
`printf %q` и выполняет его в удалённом `bash -lc`:

```bash
bash scripts/tools/ssh.sh exec 'docker ps --format "{{.Names}}" | sort'
```

Остальные подкоманды `ssh.sh` (`smoke`, `status`, `deploy`, `restart`, `logs`, `tty`) служебные —
вызывай соответствующие `make status`, `make ps`, `make logs SVC=`, `make restart SVC=`, `make password`.

## Жёсткие запреты

Разрушительные команды (`docker volume rm`, `docker compose … down -v/--volumes`, `git push --force`,
`--no-verify`, `reset --hard`, `rm -rf`) и прямое чтение или правка `.env*`, `.agent-session*`,
ключей и `.git/hooks/*` заблокированы через `permissions.deny` в `.claude/settings.json`. Если при
аварии требуется пересоздать повреждённый том, действие выполняет оператор вручную по процедуре
`/dr-restore` после явного подтверждения.
