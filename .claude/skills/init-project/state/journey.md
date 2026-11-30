---
kind: init-project-journey
---

## Текущий этап
3 — Hosted-сервисы. `stack.md` и `services/{backend,frontend,db}.md` — draft, секции заполнены,
`make project-check` зелёный; осталось: ✅ архитектора по тест-критериям и `draft → stable`, затем
этап 4 — `/de-template`.

## Открытые вопросы
- `draft → stable` для `stack.md` и трёх service-doc'ов — подтверждение архитектора по тест-критериям
  (**blocker** этапа 4).
- Локальная установка (основная среда, `stack § Environments`) — отход от фундамента шаблона: вход на
  127.0.0.1 без Let's Encrypt, CrowdSec и заглушки, `make up` с первым запуском, контейнер от
  пользователя машины. Профиль проектируется своим планом (`/plan`) до `/de-template` или вместе с
  ним: он меняет edge и вербы.
- Бэкап базы не включаем (`stack § Backup`) — подтвердить архитектору: тест-критерий секции требует
  бэкап при datastore postgres.

## Доменные решения
- Scope из `stit-core-app/strategy` (`docs/projects/xpm-app/`): кабинет карт методов stit для одного
  аналитика студии; поверхности `web` (род `app`) → сервис `frontend`, `agent-api` (тот же сервис) →
  `backend`. Сайта, бота и мобильного приложения нет.
- Стандартный стек шаблона с локальным профилем, одна установка на компьютер; образы — GHCR, amd64 и
  arm64; утилиты слоёв и PDF — в образе бэкенда (вариант А, решение владельца).
- Хранилище (`storage`) не нужно: материалы заказчика лежат в его стратегии.

## Cross-repo next-steps
- Форк `stit-core-app/backend` из `go-backend-template` в `../backend`; `/release` → образ в GHCR
  (amd64 и arm64), тег → `BACKEND_TAG` (`make bump SVC=backend TAG=…`).
- Форк `stit-core-app/frontend` из `spa-frontend-template` в `../frontend`; первый тег — после
  бэкенда, затем `make accept SVC=frontend`.
- Репо `stit-core-app/infra` в Gitea и на GitHub — remote `origin` и `github`.
- Серверная среда, когда она понадобится: VPS (`/bootstrap-vps`), домен с A-записями `app.` и `api.`,
  `ACME_EMAIL` / `ACME_CASERVER` и секреты профилей `postgres`, `backend`, `frontend` в `.env` на VPS,
  доступ VPS к реестру образов.
