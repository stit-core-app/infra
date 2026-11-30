---
kind: de-template-run
---

## Текущая фаза
A.1 и A.3 — правки `.env.example`: агенту этот файл читать и править нельзя.

## Применённые шаги
- A.2 — done: `compose/site.yml` удалён, роль `edge` в `scripts/deploy.sh` поправлена; `storage` (MinIO и
  бэкап) оставлен — решение владельца
- A.4, `README.md` — done
- A.5, планы шаблона — done; в `backlog.md` уже пункты проекта, повторно его не сбрасывать

## Открытые вопросы
- A.1 и A.3: вписать в `.env.example` `COMPOSE_PROFILES=backend,frontend,postgres` и убрать секцию `profile site`; секция
  `profile storage` остаётся. (**blocker**)
- A.4, `CLAUDE.md`: указания агентам правятся по слову владельца. (**blocker**)
- A.5, `docs/getting-started.md`: на него ссылается `CLAUDE.md`, и в нём — путь на сервер. Удалять — вместе с правкой
  `CLAUDE.md` или оставить: решает владелец. (**blocker**)
