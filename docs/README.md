# Документация `stit-core-app/infra`

Карта документации инфраструктурного репозитория и хаба `stit-core-app`. Пошаговая инструкция локальной
установки из GHCR (`make up`), подключения форков стратегий (`connect-strategies`), входа внешнего
ИИ-агента (`make agent-login`) и выкатки на VPS находится в корневом [`README.md`](../README.md),
оперативный роутер для агентов (`Claude Code, Codex, Antigravity`) — в [`CLAUDE.md`](../CLAUDE.md)
(`AGENTS.md`).

## Проектный источник истины по инфре (`docs/project/`)

- [`project/README.md`](project/README.md) — устройство проектного слоя инфры и шаблоны артефактов.
- [`project/stack.md`](project/stack.md) — карта сервисов `stit-core-app` (`backend`, `db`, `frontend`),
  две среды (`ENV=local` на компьютере пользователя и серверный VPS), домены, сети, безопасность и
  политика хранения данных.
- [`project/services/`](project/services/) — паспорта сервисов `backend.md`, `db.md`, `frontend.md`.

Продуктовый и архитектурный контекст приложения читается только на чтение из соседней рабочей копии
`../strategy/docs/projects/app/`.

## Справочник и каноны (`docs/reference/`)

- [`reference/architecture.md`](reference/architecture.md) — слои Docker Compose, сети, тома, поток
  секретов, флоу деплоя на VPS, смоук и опциональный multi-host split.
- [`reference/ecosystem.md`](reference/ecosystem.md) — канон экосистемы `stit-core`: карта репо,
  операционный флоу от корня до кода, инженерная дотошность и гигиена, поиск соседних репо, чтение из
  `<org>/strategy`, контракт сервис-репо ↔ хаб и разбор блока `INFRA HANDOFF`.
- [`reference/project-root.md`](reference/project-root.md) — канон корня проекта `~/git/<org>/` из
  `harness-template`: структура, работа сессии корня во вложенных папках, синк с шаблонами, образцы
  `.claude/settings.json` и `.gitignore`.
- [`reference/runbook.md`](reference/runbook.md) — диагностика сигналов смоука и приёмки на VPS, откат
  миграций, контроль чистоты логов и аварийное восстановление из `restic`.

## Агентная обвязка

- [`contributing.md`](contributing.md) — устройство `.claude/` и `.agents/`, детерминированные гейты
  `make check` и перенос обновлений из шаблона `project-infra-template-compose` (`make template-update`,
  скилл `/upgrade`).
