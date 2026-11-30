<div align="center">

# project-infra-template-compose

### Проектная VPS-инфра одним docker-compose стеком

IaC-шаблон проектной инфры: один форк = один проект = один VPS на среду. Edge,
Postgres, MinIO, backend, кабинет, индексируемый сайт, backup — декларативно,
секреты в `.env` на VPS. Форк → `<org>/infra`, разворот за день.

[![License](https://img.shields.io/badge/license-Apache--2.0-2563eb)](LICENSE)
[![Часть stit](https://img.shields.io/badge/stit-открытые_шаблоны-6366f1)](https://github.com/stit-core)
[![Stack](https://img.shields.io/badge/stack-Docker_Compose-0ea5e9)](#что-внутри)
[![Edge](https://img.shields.io/badge/edge-Traefik_v3_%2B_CrowdSec-22c55e)](#что-внутри)
[![Secrets](https://img.shields.io/badge/secrets-plain_.env-000000)](#принципы)

</div>

> Разработка идёт в приватном Gitea (`git.stit.tech/stit-core/project-infra-template-compose`), публичное зеркало — [github.com/stit-core/project-infra-template-compose](https://github.com/stit-core/project-infra-template-compose). Как с ним работать вне инфраструктуры stit — в [профиле stit-core](https://github.com/stit-core).

---

## Место в экосистеме

```text
~/git/<org>/                        корень проекта из harness-template: CLAUDE.md — карта проекта,
│                                   отсюда ведётся работа
├─ strategy/                        design-time SoT: продукт, UX и макет, домены — проектируется первым
├─ infra/   ← вы здесь              хаб: программы сквозных задач, выкатка тегов (make bump);
│                                   один VPS на среду
├─ backend/ frontend/ site/ <bot>/  образ в registry своим /release → выкатка через infra
└─ mobile/                          релиз — в магазины
```

Корень проекта `~/git/<org>/` заводится из шаблона корня `harness-template`; форки одной орги лежат
в нём, и работа ведётся из корня: одна сессия Claude Code работает в каждом репо его скиллами, карта
проекта — корневой `CLAUDE.md` ([`docs/reference/project-root.md`](docs/reference/project-root.md)).
Проект проектируется до кода — в `<org>/strategy` (форк
[`business-strategy-template`](https://github.com/stit-core/business-strategy-template)): от
продукта и облика через макет и FSD-карту к доменам, сервисам и ИТ-периметру. Карта всех репо,
операционный флоу и контракты — [`docs/reference/ecosystem.md`](docs/reference/ecosystem.md).

## Что внутри

| Слой | Что | Активация |
|---|---|---|
| **Edge** | Traefik v3 + CrowdSec — HTTP-01 LE, WAF, IP-bans, журнал доступа, allowlist поисковых и ИИ-ботов | always-on |
| **Landing** | заглушка корня `${DOMAIN}` под LE-cert до первого деплоя сайта | always-on |
| **DB** | Postgres 17 | profile `postgres` |
| **Storage** | Silo — форк MinIO (S3 + Console) | profile `storage` |
| **Backup** | restic + pg_dumpall + crond (alpine), daily → restic-репо | profile `storage` |
| **App** | backend, образ из registry (`REGISTRY_HOST`, дефолт `git.stit.tech`); миграции — init-контейнером, шина — NATS с JetStream | profile `backend` |
| **Cabinet** | кабинет `<org>/frontend` на `app.${DOMAIN}`, его `/api` — бэкенду (один origin) — `compose/frontend.yml`; приёмка — `make accept SVC=frontend` | profile `frontend` |
| **Site** | индексируемый сайт `<org>/site` на корне `${DOMAIN}` (`www` → корень) — `compose/site.yml`; приёмка — `make accept SVC=site` | profile `site` |

Always-on поднимается на identity + ACME из `.env`; остальное — opt-in через
`COMPOSE_PROFILES`, по мере заполнения их секций секретов в `.env`. Дефолт — single-host;
Postgres / MinIO можно вынести на отдельные хосты (split) — см.
[`docs/reference/architecture.md`](docs/reference/architecture.md).

## Быстрый старт

Полный путь (доступ к registry → bootstrap VPS → профили → `/init-project`) —
**[`docs/getting-started.md`](docs/getting-started.md)**. Коротко, три шага:

**1. Форк и доступ к registry** (один раз на проект): `Use this template` → `<org>/infra`,
клон в корень проекта (`~/git/<org>/infra`); Gitea-аккаунт с PAT, которым VPS будет пуллить образы
сервисов.

**2. Bootstrap VPS** (один VPS на среду): поднять чистый VPS и завести identity:
```bash
cp ansible/inventory.example.ini ansible/inventory.ini   # host/IP (gitignored)
ansible-galaxy collection install -r ansible/requirements.yml
ansible-playbook -i ansible/inventory.ini ansible/bootstrap.yml
# на VPS, в /opt/<p>-infra:
PROJECT_NAME=acme ENV=prod DOMAIN=acme.com ACME_EMAIL=ops@acme.com \
  make new-env                   # .env (chmod 600) — единственный источник секретов
```

**3. Первый деплой** (с рабочей станции оператора):
```bash
make ship        # check + push + (на main) ssh-deploy. На чистом дереве MSG не нужен.
```
Минимальный стек (traefik / crowdsec / landing) живёт сразу. Дальше — активация профилей: допиши
переменные профиля (см. `.env.example`) в `.env` на VPS и добавь профиль в `COMPOSE_PROFILES`.
Движки (`postgres`, `storage`) поднимает `make ship`; бэкенд, кабинет и сайт — тегом:
`make bump SVC=backend|frontend|site TAG=vX.Y.Z`, у кабинета и сайта затем приёмка —
`make accept SVC=frontend` / `make accept SVC=site` (первый релиз на среде —
[`docs/reference/ecosystem.md`](docs/reference/ecosystem.md)).

## Принципы

- **Конфиг → код.** Всё декларативно в `compose/*.yml` и `configs/`. Нет «только на сервере».
- **Всё в .env.** Один файл на VPS (chmod 600, gitignored) — identity, ACME,
  image-теги, секреты профилей. Оператор заполняет и ротирует руками.
- **Multi-env физически.** Один шаблон, N VPS, у каждого свой `ENV` и свой `.env`.
- **Lazy stack.** Минимальный стек без секретов профилей; profiled-сервисы — по мере заполнения `.env`.
- **Локальный CI.** Образы сервисов собирает и пушит их репо (`/release`); `make ship` пушит код инфры + ssh-деплоит, `make bump` выкатывает тег.

## Контракты

- **Registry** — образы сервисов тянутся из `REGISTRY_HOST` (дефолт `git.stit.tech`); тег —
  `<SVC>_TAG` в `.env`, выкатка — `make bump SVC=<svc> TAG=<tag>`.
- **API** — `openapi.json` на теге бэкенда; кабинет ходит в API по `/api` своего адреса (один origin),
  остальные клиенты — по `api.<домен>` ([`docs/reference/ecosystem.md`](docs/reference/ecosystem.md)).
- **`.env`-контракт и multi-env** — [`.claude/rules/multi-env.md`](.claude/rules/multi-env.md).
- **Restore из backup'а** — `make restore-pg SNAPSHOT=latest`
  ([`docs/reference/runbook.md`](docs/reference/runbook.md)).

## Навигация

| Куда | Зачем |
|---|---|
| [`docs/getting-started.md`](docs/getting-started.md) | путь от форка до работающего VPS |
| [`docs/reference/`](docs/reference/) | архитектура · экосистема · корень проекта · runbook/DR |
| [`CLAUDE.md`](CLAUDE.md) | точка входа для агента (ядро + роутер); дневной флоу — `/smartdev` |
| `make help` | полный словарь команд |

## Часть экосистемы stit

Это один из открытых шаблонов stit (Apache-2.0) — фундамент «-1 уровня»,
берите бесплатно и владейте. Карта всех шаблонов и точка входа —
**[витрина stit](https://github.com/stit-core)**. Нужна
команда, стандарт или поддержка — **[пишите в Telegram @gommgo](https://t.me/gommgo)**.

## Лицензия

**Apache-2.0** — см. [`LICENSE`](LICENSE).
