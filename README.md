<div align="center">

# stit-core-app / infra

### Локальная установка одной командой из GHCR и серверный стек приложения методов stit

Веб-кабинет, Go-бэкенд, PostgreSQL 17, NATS JetStream и входной прокси Traefik v3 в едином стеке Docker Compose — для работы на своём компьютере и выкатки на VPS.

[![License](https://img.shields.io/badge/license-Apache--2.0-2563eb)](LICENSE)
[![Stack](https://img.shields.io/badge/stack-Docker_Compose-22c55e)](#состав-стека-гигиена-и-выкатка-на-vps)
[![Standard](https://img.shields.io/badge/stit--core-project--infra--template--compose-6366f1)](https://github.com/stit-core/project-infra-template-compose)

</div>

---

[stit-core-app](https://github.com/stit-core-app) — единое stateless-приложение для четырёх авторских методов stit:
Карты процесса-опыта и Карты реализации историй (методы Андрея Шапиро), Карты гипотез и LinkedSWOT (методы
Александра Бындю). Первый метод — **Карта процесса-опыта** — работает в полном объёме: проекты из форков стратегий,
интерактивный холст, правка руками и через внешних ИИ-агентов (`Claude Code, Codex, Antigravity`) по REST API,
детерминированная выгрузка обратно в YAML-слои стратегии без расхода токенов. Следующие методы подключаются в тот же
стек. Подробнее о кабинете и API — в репозиториях [frontend](https://github.com/stit-core-app/frontend) и
[backend](https://github.com/stit-core-app/backend).

## Быстрый старт (локальная установка из GHCR)

Локальная установка поднимает приложение на компьютере по адресу `http://localhost:8800`. Порт открыт строго на
`127.0.0.1` и отвечает только на имя `localhost` — другим устройствам в сети и сторонним сайтам стек недоступен.

**Требования (Linux, `amd64`):**
- Docker Engine ≥ 28 и плагин Docker Compose ≥ 2.24.4 (`docker` запускается пользователем без `sudo`; режимы rootless и
  `userns-remap` не поддерживаются);
- `make`, `git` и `python3` ≥ 3.8 (для подключения стратегий и команд сессии агента);
- браузер Chrome или Firefox (кабинет рассчитан на ноутбук и широкий монитор).

```bash
git clone https://github.com/stit-core-app/infra ~/stit-app
cd ~/stit-app
make up
```

Первый запуск `make up` задаёт два вопроса — **логин** (ваша почта; писем приложение не шлёт) и **пароль** (от 8
символов; в базе хранится только хеш, сброс — `make password`), — после чего генерирует `.env` (`chmod 600`),
скачивает образы, запускает контейнеры и создаёт учётную запись. Если порт `8800` занят, укажите другой при первом
старте: `LOCAL_PORT=8801 make up`.

**Публичные образы из GHCR.** Локальная установка ничего не собирает: готовые образы `linux/amd64` скачиваются без
авторизации из GitHub Container Registry по тегам, закреплённым в [`compose.local.yml`](compose.local.yml)
(`ghcr.io/stit-core-app/frontend:v0.1.6`, `ghcr.io/stit-core-app/backend:v0.1.1` и `backend-migrate:v0.1.1`).

**Если установку ведёт агент (`Claude Code, Codex, Antigravity`):**
1. Агент без интерактивного терминала запускает `make up` — создаются `.env`, пустой `projects.local.yml` и стартует стек.
2. Вы в своём терминале выполняете `make up` (вводите логин и пароль) и `make agent-login` (открываете сессию агента).
3. Агент ищет ваши форки стратегий и после вашего подтверждения подключает выбранные проекты.

## Подключение форков стратегий (`connect-strategies`)

Приложение видит только явно подключённые вами форки стратегий (`projects.local.yml`): каждый форк монтируется по
своему реальному пути на запись, а бэкенд работает от вашего `UID:GID` и пишет в репозиторий только файлы карт и
общего контекста метода. Операции Git (`commit`, `push`, `pull`) остаются за вами или вашим агентом.

Скилл `connect-strategies` ищет форки (`xpm-deep-dive` + `docs/`) на глубину до трёх уровней, сверяет совместимость
формата с запущенным бэкендом, отсеивает шаблоны и служебные клоны и **только после вашего «да»** обновляет
`projects.local.yml`, перезапускает стек (`make up`) и загружает карты в базу.

| Команда | Назначение |
|---|---|
| `make strategies` | показать подключённые стратегии, наличие папок на диске и проекты в базе |
| `make strategies DIRS='~/projects ~/work'` | найти форки стратегий в указанных папках и показать список до подключения |
| `make strategy-add DIR=<путь-к-форку>` | добавить форк в `projects.local.yml` (действует после `make up`) |
| `make strategy-remove DIR=<путь-к-форку>` | убрать форк из списка без удаления файлов на диске (после `make up`) |
| `make strategy-connect DIR=<путь> ORG=<org> NAME=<имя> [DESC=…]` | зарегистрировать проект и загрузить карты через сессию агента |

Все подключаемые форки располагаются внутри общего родителя `LOCAL_PROJECTS_DIR` из `.env` (по умолчанию — домашняя
папка пользователя). Сама папка установки (`~/stit-app`) должна лежать вне каталога клиентских проектов.

## Работа ИИ-агентов через REST API

Внешние агенты (`Claude Code, Codex, Antigravity`) читают карты и вносят предложения через `make -s api` по контракту
`openapi.json` бэкенда. Пароля агент не знает — отдельную сессию открывает человек:

1. **Открыть сессию** в терминале папки установки: `make agent-login` (логин и пароль кабинета; токен сессии пишется в
   `.agent-session` с правами `600` и действует до 30 дней или 7 дней без активности). Прямое чтение `.agent-session`
   агентом закрыто в `.claude/settings.json`; не копируйте файл в публичные папки.
2. **Выполнять запросы** (из другой директории — `make -s -C ~/stit-app api …`):
   ```bash
   make -s api M=POST P=/api/projects BODY='{"org":"acme","name":"Acme","strategy":"<абсолютный путь к форку>"}'
   make -s api M=POST P=/api/projects/<id>/load
   make -s api P=/api/projects/<id>/maps
   ```
3. **Закрыть сессию:** `make agent-logout` — отзывает вход на бэкенде и удаляет `.agent-session`.

## Ежедневные команды и обслуживание

| Команда | Назначение |
|---|---|
| `make up` / `make down` | поднять стек без вопросов / остановить контейнеры с сохранением базы |
| `make ps` / `make logs SVC=backend` | статус контейнеров / последние строки лога сервиса |
| `make doctor` | проверить `.env`, права `600`, версию Docker Engine и доступ к подключённым стратегиям |
| `make password` | сменить пароль учётной записи в терминале (закрывает все активные сессии, включая агента) |
| `make update` | обновить установку (`git pull --ff-only` и `make up` с прогоном миграций до старта API) |
| `make rebuild` | пересобрать базу заново из файлов подключённых стратегий (при сбое возвращает прежнюю базу) |
| `make uninstall` | удалить контейнеры, тома, `.env`, список стратегий и вход агента (`IMAGES=1`, `APP_DATA=1` — опционально) |

- **Источник истины — файлы стратегий в Git.** Локальной базе резервное копирование не требуется: встроенный учебный
  проект хранится в `./app-data` (`0750`), а пользовательские проекты в любой момент восстанавливаются из YAML-слоёв
  командой `make rebuild` (пока новая база не собрана, прежняя хранится резервной копией и автоматически
  восстанавливается при сбое).
- **Откат обновления:** `make update` печатает прежнюю и новую версии репозитория. Если новая версия не подошла,
  вернитесь на прежний тег и пересоберите базу под его схему:
  ```bash
  git checkout <прежняя-версия> && make rebuild
  ```
  Для возврата к штатным обновлениям переключитесь обратно на ветку: `git checkout main && make update`.
- **Изоляция данных и безопасность на `localhost`:**
  - секреты лежат только в `.env` (`chmod 600`, вне Git), журнал входов и действий хранится `AUDIT_RETENTION_DAYS`
    дней (по умолчанию 30);
  - бэкенд не имеет SSH-ключей от ваших репозиториев и не вызывает `git` или хуки стратегий;
  - браузер разделяет cookie по имени хоста (`localhost`), а не по номерам портов — не запускайте на той же машине
    недоверенные локальные веб-серверы.
- **Если утерян `.env` локальной установки:** без прежнего пароля БД том не откроется — остановите стек и пересоздайте
  локальные тома (`docker compose -p stit-core-app down && docker volume rm stit-core-app_postgres-data stit-core-app_nats-data && make up`).

## Состав стека, гигиена и выкатка на VPS

| Сервис | Роль | Локально (`ENV=local`) | На VPS | `mem_limit` |
|---|---|---|---|---|
| `traefik` | входной прокси | `127.0.0.1:${LOCAL_PORT}`, HTTP, маршруты из файла | `80/443`, Let's Encrypt, динамические цепочки | `256m` |
| `frontend` | веб-кабинет (rootless nginx) | `http://localhost:8800` | `https://app.<домен>` | `128m` |
| `backend` / `backend-migrate` | Go API и init-миграции | `/api` того же origin | `/api` кабинета и `https://api.<домен>` | `512m` / `256m` |
| `postgres` | база данных PostgreSQL 17 | локальный том | профиль `postgres`, ночной бэкап `restic` | `768m` |
| `nats` | шина событий JetStream | внутренний том | профиль `backend`, сеть `backend-net` | `256m` |
| `crowdsec` / `landing` | WAF + расписание edge / заглушка корня | не запускаются | всегда включены | `384m` / `64m` |
| `minio` / `backup` | объектное хранилище Silo / `restic` + `pg_dumpall` | не запускаются | опциональный профиль `storage` | `512m` / `512m` |

**Серверная выкатка на VPS** строится из тех же фрагментов `compose/*.yml` без ручных хотфиксов по SSH мимо Git:
1. **Подготовка сервера (`/bootstrap-vps`):** плейбук `ansible/bootstrap.yml` настраивает сжатый swap `zram` (`zstd`),
   лимиты `journald`, SSH hardening, Docker Engine и клонирует репозиторий в `/opt/<project>-infra`.
2. **Окружение и базовый стек:** на VPS создаётся `.env` (`make new-env`), после чего `make ship` проверяет гейт
   `make check`, рендерит `configs/**/*.tpl` и поднимает базовый edge (`traefik`, `crowdsec`, `landing`).
3. **Выкатка через хаб и приёмка:** после заполнения секретов профилей `postgres,backend,frontend` в `.env` релизы
   выкатываются командой `make bump SVC=backend TAG=<tag>` и `make bump SVC=frontend TAG=<tag>` (с автоматическим
   откатом при сбое старта), затем проверяются машинной приёмкой `make accept SVC=frontend` и контролем чистоты логов
   `make logs`. Учётную запись на сервере создаёт `make password` (по `ssh -t`), а внешний агент подключается к
   серверу по HTTPS через `APP_URL=https://app.<домен>` в локальном `.env.local`.

## Репозитории `stit-core-app` и документация

| Репозиторий | Назначение |
|---|---|
| [harness](https://github.com/stit-core-app/harness) | корень проекта: единая карта `CLAUDE.md` / `AGENTS.md` и корневые скиллы |
| [strategy](https://github.com/stit-core-app/strategy) | проектирование: продукт, КРИ, экраны, тексты, дизайн-система, макет, FSD-карта, домены, ИТ-периметр |
| [frontend](https://github.com/stit-core-app/frontend) | веб-кабинет приложения (React SPA, единая тёмная оболочка и холст карт) |
| [backend](https://github.com/stit-core-app/backend) | бэкенд (Go + Postgres): проекты и карты, сверка со `strategy/`, REST API |
| **infra** | локальная установка в Docker из GHCR и серверный хаб выкатки (этот репозиторий) |

- **Документация и гейт хаба:** карта доков — [`docs/README.md`](docs/README.md), проектный стек —
  [`docs/project/stack.md`](docs/project/stack.md), архитектура и эксплуатация VPS —
  [`docs/reference/architecture.md`](docs/reference/architecture.md) и
  [`docs/reference/runbook.md`](docs/reference/runbook.md), роутер для агентов — [`CLAUDE.md`](CLAUDE.md)
  ([`AGENTS.md`](AGENTS.md)). Полный гейт репозитория — `make check`, обновление обвязки из шаблона
  [`project-infra-template-compose`](https://github.com/stit-core/project-infra-template-compose) стандарта
  [`stit-core`](https://github.com/stit-core) — `make template-update` (`/upgrade`).

## Лицензия

**Apache-2.0** — см. [`LICENSE`](LICENSE).
