---
trigger: always_on
description: "Карта узких правил и скиллов stit-core-app/infra для агентов, читающих AGENTS.md и .agents/."
---

# Узкие правила `infra` (`.claude/rules/`)

Перед правкой соответствующей области читай правило из `.claude/rules/`:

| Правило | Когда читать |
|---|---|
| `forward-only.md` | любая правка `CLAUDE.md`, `README.md`, `docs/**`, правил и планов |
| `make-first.md` | любые операции (все команды через `make <verb>`) |
| `multi-env.md` | `.env*`, `compose/*.yml`, `compose.local.yml`, `scripts/local.sh`, онбординг |
| `compose-and-services.md` | добавление и правка сервисов в `compose/*.yml` |
| `traefik-routing.md` | маршруты, домены и middleware в `configs/traefik/` и `compose/*.yml` |
| `secrets-and-env.md` | секреты, `.env.example`, `*.tpl` |
| `ansible-style.md` | роли и плейбуки в `ansible/` |
| `env-local.md` | локальный `.env.local` рабочей станции |

Скиллы репо подключены в `.agents/skills/` (симлинки на `.claude/skills/`). Агенты репо (`explorer.md`, `reviewer.md`) лежат в `.claude/agents/`.
