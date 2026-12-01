---
kind: de-template-run
---

## Текущая фаза
phase-b — чеклист соседних репо и Verify.

## Применённые шаги
- A.1 (`COMPOSE_PROFILES=backend,frontend,postgres`) — done
- A.2 — done: `compose/site.yml` удалён, роль `edge` в `scripts/deploy.sh` поправлена; `storage` (MinIO и
  бэкап) оставлен: это бэкап для серверов
- A.3 — done: секции `profile site` в `.env.example` нет, `profile storage` и замок `STAGING_BASIC_AUTH_USERS`
  оставлены для пути на сервер
- A.4, `README.md` и `CLAUDE.md` — done
- A.5, планы шаблона — done; в `backlog.md` уже пункты проекта, повторно его не сбрасывать.
  `docs/getting-started.md` остаётся: в нём путь на сервер
