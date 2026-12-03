---
name: multi-env
description: Проектная сторона multi-env контракта — per-env .env (единственный источник секретов/конфига), profile-based opt-in, ротация правкой .env + deploy. Один env = отдельный VPS со своим ENV и своим .env. Грузится при работе с .env, compose-профилями, ansible-онбордингом.
paths:
  - ".env*"
  - "compose/*.yml"
  - "compose.local.yml"
  - "scripts/local.sh"
  - "ansible/roles/stit-onboard/**"
---

# Multi-environment

Один проект может иметь несколько сред (`dev`, `prod`, опционально `staging`/etc). Каждая среда — **отдельный VPS** с одним и тем же compose-шаблоном, но со своим `ENV` и своим `.env`. Шаблон агностичен к именам env'ов — это произвольные слаги.

Этот документ описывает контракт per-env `.env`: что где живёт, как активируются профили, как ротируются значения. Механика секретов (имена, рендер, что нельзя коммитить) — `.claude/rules/secrets-and-env.md`.

## Принцип: всё в .env

`.env` на VPS — единственный источник конфига и секретов среды. Оператор заполняет и ротирует руками; compose интерполирует значения в `environment:` сервисов, render-configs.sh — в `.tpl`-конфиги. Никаких внешних secret-backend'ов у шаблона нет.

### Что где живёт

| Категория | Где | Примеры |
|---|---|---|
| Identity | `.env` | `PROJECT_NAME`, `ENV`, `DOMAIN` |
| ACME | `.env` | `ACME_EMAIL`, `ACME_CASERVER` |
| Локально-сгенерированные | `.env` (auto после первого deploy) | `CROWDSEC_BOUNCER_API_KEY` |
| Оператор-управление | `.env` | `COMPOSE_PROFILES`, `HOST_ROLE` |
| Image-теги | `.env` (**строго**; бамп — `make bump SVC= TAG=`) | `BACKEND_TAG`, `FRONTEND_TAG`, `SITE_TAG` (конвенция `<SVC>_TAG`) |
| Среда сайта | `.env` (`ROBOTS_POLICY` ставит `make new-env` по `ENV`, замок — оператор) | `ROBOTS_POLICY` (`index` — прод, `noindex` — любая другая), замок `STAGING_BASIC_AUTH_USERS` |
| Registry образов | `.env` (дефолт `git.stit.tech` в compose; другой registry — override) | `REGISTRY_HOST=git.stit.tech` |
| Секреты профилей | `.env` (секции в `.env.example`) | `POSTGRES_*`, `JWT_SECRET`, `MINIO_*`, `RESTIC_*`, `SITE_SMTP_URL` |

Полный контракт переменных с комментариями как сгенерировать — `.env.example`. Env'ы физически изолированы: разные VPS, разные `.env`, утечка значения одной среды не задевает другую.

## Operator flow — bootstrap нового VPS

На каждом VPS отдельный bootstrap (по одному на env):

```bash
make new-env             # prompt: PROJECT_NAME, ENV, DOMAIN, ACME_EMAIL
make ship                # минимальный стек: traefik + crowdsec + landing
```

Минимальному стеку секретов сверх ACME не нужно. Postgres/minio/backup/backend/кабинет/сайт — в `compose.profiles`, не стартуют, пока оператор их явно не включит.

## Operator flow — добавить секреты для нового профиля

Когда стек дозрел до `postgres`/`storage`/`backend`/`frontend`/`site` — оператор:
- берёт набор переменных профиля из `.env.example` (контракт с комментариями, как сгенерировать каждое);
- генерирует случайные пароли (`openssl rand`), внешние значения (external S3, почтовый провайдер) подставляет свои;
- дописывает блок `VAR=value` в `.env` на VPS (в git секреты не уезжают — `.env` gitignored).

После:

```bash
$EDITOR .env   # дописать блок + добавить профиль в COMPOSE_PROFILES
make ship      # compose поднимет новые сервисы
```

Project-specific переменные (например `STRIPE_KEY`) — тот же флоу + декларация в `.env.example` и `${VAR}` в compose (см. `secrets-and-env.md` § Новый секрет).

Бэкенд, кабинет и сайт (`backend`, `frontend`, `site`) включаются не `make ship`, а первым тегом: секция профиля,
затем профиль и сразу `make bump SVC=<svc> TAG=…` — профиль без тега роняет `make deploy`. Кабинет — после бэкенда
(его API — `/api` того же адреса) и с записью `app.<домен>`, сайт на не-прод — после замка и `make deploy`; затем
`make accept SVC=frontend` или `SVC=site` — `docs/reference/ecosystem.md` («Первый релиз кабинета на среде»,
«Первый релиз сайта на среде»).

## Ротация

Источник правды — `.env` на VPS. Любая ротация:

```bash
$EDITOR .env             # заменить значение
make deploy              # compose пересоздаёт сервисы с изменённым environment
```

Compose сравнивает интерполированный конфиг сам — точечный `make recreate SVC=` нужен только вне deploy-флоу. Image-теги под ротацию НЕ попадают: rollout нового тега — `make bump SVC=backend TAG=<tag>` (правит `BACKEND_TAG` в `.env`, гоняет миграции нового тега, затем force-recreate).

## Profile-based opt-in

Default-стек поднимается **без** секретов профилей. Сервисы с runtime-секретами сидят за `compose.profiles`:

| Сервис | Profile | Требует в .env |
|---|---|---|
| `traefik`, `crowdsec`, `landing` | **always-on** | identity + `ACME_*` |
| `postgres` | `postgres` | `POSTGRES_*` |
| `minio` | `storage` | `MINIO_*`, `APP_S3_*`, `BACKUP_S3_*` |
| `backup` | `storage` | `RESTIC_*`, `BACKUP_AWS_*`, `POSTGRES_*` |
| `backend`, `backend-migrate` (init-контейнер миграций), `nats` | `backend` | `JWT_SECRET`, `AUDIT_RETENTION_DAYS`, `POSTGRES_*`, `BACKEND_TAG` |
| `frontend` (кабинет; его API — профиль `backend`) | `frontend` | `FRONTEND_TAG`; `FRONTEND_SENTRY_DSN` — по желанию |
| `site` | `site` | `SITE_TAG`, `ROBOTS_POLICY`, канал формы (`SITE_FORM_*`, `SITE_SMTP_URL`); на не-прод — `ROBOTS_POLICY=noindex` и замок `STAGING_BASIC_AUTH_USERS` |

Включить postgres + backend = `COMPOSE_PROFILES=postgres,backend` в `.env` на VPS (их секции в `.env` должны быть заполнены) + первый тег бэкенда `make bump SVC=backend TAG=…`. `storage` требует одновременного `postgres` (backup делает pg_dumpall) — `deploy.sh` валидирует на single-host.

Каждая среда — отдельный VPS с собственным `ENV` и `.env`. Среда не конвертируется in-place: добавление env'а проекту = bootstrap нового VPS под этот env (skill `bootstrap-vps`).

## Локальная установка — `ENV=local`

Приложение на компьютере человека, одна установка на компьютер: `make up` и `make down`. Это не VPS:
правила выше — про серверные среды, у установки свои.

- **Имя занято.** По `ENV=local` вербы и проверки узнают установку, `make new-env` с ним отказывает.
  `deploy`, `render`, `build`, `bump`, `backup`, `allowlist`, `accept` и `restore-pg` на установке
  отказывают; `ps`, `logs`, `restart`, `recreate` и `migrate` работают с её моделью. Бэкенду идёт
  `APP_ENV=prod`.
- **Модель** — фрагменты из `scripts/local.sh` (`FRAGMENTS`), поверх них `compose.local.yml` и последним
  файл папки проектов: вход только на `127.0.0.1` по http, без Let's Encrypt, CrowdSec, заглушки корня,
  хранилища, бэкапа и docker-сокета. Маршруты — файлом `configs/traefik/local/`, каждое правило начинается с
  ``Host(`localhost`)``; labels роутеров в этой модели сняты. Бэкенд — от `LOCAL_UID:LOCAL_GID`
  человека: файлы карт, которые он пишет, принадлежат человеку. Данные приложения (`APP_DATA_DIR=/app-data`,
  встроенный проект) — папка `app-data` папки установки на запись, а не том сервера: её создаёт `make up` с
  правами 0750. Эти правила держит `local rules`.
- **Папка проектов** — у установки один из двух видов, его выбирает `scripts/local.sh files` по файлу
  `projects.local.yml` папки установки (под `.gitignore`):
  - **стратегии по одной** — файл есть: каждый подключённый форк смонтирован отдельно, по тому же пути и на
    запись, `PROJECTS_DIR` — общая папка `LOCAL_PROJECTS_DIR` (у новой установки — домашняя). Подключённых
    нет — `PROJECTS_DIR` пуст: бэкенд стартует, подключение отвечает 503. Файл ведут `make strategy-add` и
    `make strategy-remove` (скилл `connect-strategies`, `scripts/strategies.py`), кладёт пустым только первый
    `make up`;
  - **папка целиком** — файла нет: `compose.local.folder.yml` монтирует `LOCAL_PROJECTS_DIR` по тому же пути
    и на запись. `make up`, `make update` и `make rebuild` вид не меняют, перевод на стратегии по одной —
    `make strategy-add … SWITCH=1` с «да» человека.

  Перед подъёмом `make up` проверяет папки: подключённой стратегии нет на месте или папка целиком — домашняя
  или над ней — отказ до compose.
- **Имена** — с приставкой `PROJECT_NAME` (проект, контейнеры, сети, тома): на компьютере живут и
  другие стеки. Поэтому `container_name` здесь не совпадает с ключом сервиса.
- **Версии** образов приложения — литералом в `compose.local.yml`; у `backend`, `backend-migrate` и
  `backend-seed-admin` тег один. `BACKEND_TAG` и `FRONTEND_TAG` в `.env` пусты: серверный стек на
  этом `.env` не поднимется. Обновление — новая версия репо и `make up`.
- **Ключи** `.env` — список `render_env` в `scripts/local.sh`, а не `.env.example`. Новая `${VAR}` в
  `compose.local.yml` — строка в `render_env`: держат `make validate` (`local model`, на образцовом
  env) и `make doctor` (на `.env` установки).
- **Первый запуск** (`make up` без `.env`) спрашивает логин и пароль; UID, GID, имя и почту git берёт с
  машины, общую папку стратегий — `LOCAL_PROJECTS_DIR` из шелла или домашнюю, и кладёт пустой
  `projects.local.yml`. Останавливается, если том базы уже есть: это вторая установка или
  потерянный `.env` (`README.md § Если потерялся .env`). Учётную запись заводит разовый контейнер
  `backend-seed-admin`; отметка о ней — комментарий базы, и у новой базы `make up` спросит логин и
  пароль снова. Новый пароль — `make password` в терминале: тот же контейнер с прежним логином, только
  у отмеченной базы.
- **Срок жизни установки.** `make update` — `git pull --ff-only` в папке установки и `make up` уже новых
  скриптов; правленые файлы репо и версия не на ветке (откат) — отказ. `make rebuild` — база заново из
  файлов стратегий: подключённые проекты (таблица `projects` бэкенда, `origin` — `connected`) подключаются
  снова через API, а встроенный (`builtin`) заводит сам бэкенд из папки `app-data` — её команда не трогает;
  учётную запись заводит `backend-seed-admin`, отметка ставится последней; прежняя база живёт копией
  `<POSTGRES_DB>_before_rebuild`, пока новая не готова, сбой и Ctrl-C её возвращают; проект, чей форк не в
  списке подключённых стратегий, `make rebuild` пропускает. `make uninstall` —
  `down --volumes`, `.env`, `projects.local.yml` и файлы входа агента; образы модели, которые не берёт другой контейнер, — только
  с `IMAGES=1` из командной строки: образы общие у установок с тем же тегом; папка `app-data` — только с
  `APP_DATA=1`: в ней правки учебных карт человека. Папка проектов и папка установки остаются. `make rebuild`
  и `make uninstall` — только у человека в терминале; все три держит тест `local verbs` у `make validate`.
- **Проверки `make doctor`:** Docker Engine — 28 или новее, права `.env` и `.agent-session` — 600, папка
  проектов на месте и доступна на чтение и запись — у стратегий по одной каждая подключённая и её `docs/xpm`,
  `LOCAL_UID` и `LOCAL_GID` — того, кто поднимает стек, правила модели и входа (`local rules`; `make validate`
  держит их на образцовом env в обоих видах). Рендер, DNS, теги и боты пропускаются.
- **Вход агента.** Агент шлёт запросы в API установки `make api`: соединение — с `127.0.0.1`, `Host` —
  localhost, cookie сессии — заголовком, изменяющему запросу — `Origin` адреса установки. Вход за него —
  `make agent-login` человека в терминале: пароль не записывается, в `.agent-session` папки установки
  (права 600, под `.gitignore`) остаётся вход с меткой агента; папка установки — вне того, что видит
  бэкенд: вне подключённых стратегий, а у папки целиком — вне неё. Команда — `scripts/agent.py`, её тест на
  подставном API — строка `agent command` у `make validate`. Подключение стратегий — строка `local strategies`.
