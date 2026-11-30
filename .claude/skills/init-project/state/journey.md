---
kind: init-project-journey
---

## Текущий этап
4 — Развёртывание (`/de-template`), частично: что сделано и что ждёт — `.claude/skills/de-template/state/de-template.md`.
`stack.md` и `services/{backend,frontend,db}.md` — stable (решение владельца), `make project-check` зелёный.

## Открытые вопросы
- Где агент берёт пароль приложения — `.claude/skills/service-deep-dive/state/services/backend.md`.

## Доменные решения
- Scope из `stit-core-app/strategy` (`docs/projects/xpm-app/`): кабинет карт методов stit для одного
  аналитика студии; поверхности `web` (род `app`) → сервис `frontend`, `agent-api` (тот же сервис) →
  `backend`. Сайта, бота и мобильного приложения нет.
- Стандартный стек шаблона с локальным профилем (`compose.local.yml`, `make up`, `make down`), одна
  установка на компьютер; образы — GHCR, amd64 и arm64; утилиты слоёв и PDF — в образе бэкенда
  (вариант А, решение владельца).
- Хранилище приложению не нужно: материалы заказчика лежат в его стратегии. `storage` остаётся в
  форке как бэкап для сервера.

## Cross-repo next-steps
- Форк `stit-core-app/backend` в `../backend`: `/release` → образы `backend` (с `/app` и
  `/seed-admin`) и `backend-migrate` одного тега в GHCR, amd64 и arm64. Тег — в `compose.local.yml`, на
  сервере — `make bump SVC=backend TAG=…`.
- Форк `stit-core-app/frontend` в `../frontend`: образ в GHCR, тег — в `compose.local.yml`; на сервере —
  `make bump SVC=frontend TAG=…` после бэкенда, затем `make accept SVC=frontend`.
- Репо `stit-core-app/infra` в Gitea и на GitHub — remote `origin` и `github`.
- Серверная среда, когда она понадобится: VPS (`/bootstrap-vps`), домен с A-записями `app.` и `api.`,
  `ACME_EMAIL` / `ACME_CASERVER` и секреты профилей `postgres`, `backend`, `frontend` в `.env` на VPS,
  доступ VPS к реестру образов.
