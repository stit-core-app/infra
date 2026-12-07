# Устройство агентной обвязки и версионирование шаблона

Документ описывает мультиагентную обвязку `stit-core-app/infra` (`.claude/` и `.agents/`), детерминированные
проверки `make check` и перенос обновлений из шаблона `project-infra-template-compose` (`.template/`,
`make template-update`). Инструкция локальной установки и серверной выкатки — в корневом [`README.md`](../README.md).

**Два контура запуска.** В рабочей копии хаба (`~/git/stit-core-app/infra`) идут авторская работа,
валидация (`make check`), сквозные программы и выкатка на VPS (`make ship`, `make bump`). В отдельной
локальной установке пользователя (`ENV=local` в `.env`, `make up`) поднимается стек на `127.0.0.1` из
публичных образов в GHCR, подключаются стратегии и открывается сессия агента.

## Слои обвязки (`Claude Code, Codex, Antigravity`)

Канонические файлы лежат в `CLAUDE.md` и `.claude/`, а симлинки `AGENTS.md -> CLAUDE.md`,
`.agents/rules/*` и `.agents/skills/*` (плюс индексное правило `.agents/rules/repo-rules.md`) дают
единую точку входа для всех агентных клиентов.

| Слой | Где лежит | Когда загружается | Роль |
|---|---|---|---|
| Ядро и роутер | `CLAUDE.md` и симлинк `AGENTS.md` | всегда на старте сессии | базовые инварианты и карта |
| Узкие правила | `.claude/rules/*.md` (`.agents/rules/*.md`) | при работе с путями из `paths:` | инварианты области |
| Скиллы | `.claude/skills/<name>/SKILL.md` (`.agents/skills/<name>`) | по описанию или вызову `/<name>` | пошаговые процедуры |
| Субагенты | `.claude/agents/*.md` (`explorer`, `reviewer`) | при делегировании обзора или ревью | read-only роли (`model: inherit`) |
| Запреты сессии | `.claude/settings.json` | старт сессии | детерминированный `permissions.deny` |
| Версия обвязки | `.template/version`, `.template/paths` | при `make template-update` (`/upgrade`) | трёхстороннее обновление из шаблона |

- **Правила:** `make-first`, `multi-env`, `compose-and-services`, `secrets-and-env`,
  `traefik-routing`, `ansible-style`, `env-local`, `forward-only`.
- **Скиллы:** `smartdev`, `plan`, `triage`, `connect-strategies`, `add-service`, `dr-restore`,
  `bootstrap-vps`, `stack-deep-dive`, `service-deep-dive`, `upgrade`.

## Цикл задачи

```text
запрос → /smartdev (make status, активные планы, выбор режима)
       → /plan (содержательная работа — .claude/plans/<slug>.md; сквозная — программа по репо)
       → реализация (RED → GREEN: make validate / doctor; соседние репо — из корня их обвязкой)
       → самопроверка (make check; на стенде/VPS — живой рантайм, make accept и логи без WARN/ERROR)
       → выкатка (make ship MSG="…": коммит + make check + push + на main ssh-деплой)
```

Содержательные изменения идут через план (`.claude/plans/<slug>.md`, бэклог —
`.claude/plans/backlog.md`); прямая правка — только для атомарных фиксов и разбора сбоев (`/triage`).
Закрытый план удаляется тем же коммитом — история остаётся в `git log`.

## Что проверяется детерминированно

| Механизм | Где | Что гарантирует |
|---|---|---|
| git-хуки | `scripts/git-hooks/` (`make setup`) | `commit-msg` — Conventional Commits (`subject` ≤ 72 символов UTF-8); `pre-commit` — валидация `.claude/plans/` и `docs/project/`; `pre-push` — `make check` |
| `permissions.deny` | `.claude/settings.json` | блок обхода хуков (`--no-verify`), `push --force`, `reset --hard`, `rm -rf`, `docker volume rm`, `down -v`, чтения/правки `.env*`, `.agent-session*`, `*.pem`/`*.key` и `.git/hooks/**` |
| `make check` | `Makefile` и `scripts/ship.sh` | единый гейт перед пушем и деплоем (серверная и локальная модели Compose, `mem_limit`, пины образов, безопасность edge, паритет `.agents/` и автотесты локальных команд) |

## Версия обвязки и обновление из шаблона (`.template/`)

- Текущая версия обвязки шаблона хранится в `.template/version` (`vX.Y.Z`), список обновляемых путей — в
  `.template/paths`. Проектные файлы (`compose/`, `configs/`, `containers/`, `ansible/`,
  `docker-compose.yml`, `compose.local*.yml`, `docs/project/` кроме `README.md` и `_templates`,
  `CLAUDE.md`, `README.md`, `.env.example`, `.claude/plans/`, проектный скилл `connect-strategies` и
  снятые одноразовые скиллы онбординга) при обновлении не перетираются и не воскрешаются.
- Репозиторий держит remote `template` с закрытым push (`--no-tags`, `pushurl = no_push`). Команда
  `make template-update` (скилл `/upgrade`) скачивает теги шаблона в изолированные ссылки
  `refs/template/v*` и переносит изменения обвязки трёхсторонним слиянием `git apply -3` до `TO=vX.Y.Z`
  (точечные фиксы в `compose/` или `ansible/` при необходимости забираются через `PATHS='<пути>'`).

## Диагностика обвязки

| Симптом | Куда смотреть |
|---|---|
| Скилл не выбирается по смыслу | уточнить триггеры в `description` во frontmatter `SKILL.md` |
| Правило не подхватывается | проверить ключ `paths:` (не `globs:`) во frontmatter `.claude/rules/*.md` |
| Коммит отклонён хуком | `scripts/git-hooks/commit-msg`: тип из `{feat,fix,refactor,docs,test,chore,meta,perf}`, `subject` ≤ 72 символов UTF-8 |
| `make validate` красный | синтаксис Compose, правила локальной модели, незакреплённый образ, сервис без `mem_limit`, `${VAR}` вне `.env.example`, битый frontmatter / симлинк `.agents/`, нарушение `edge defaults` / `cabinet origin` или падение автотестов локальных вербов |
| `make doctor` красный | live-проверки на VPS или локальной установке (`.env`, права `600`, доступность подключённых стратегий, Docker Engine) |
| `make plan-check` красный | структура плана или `backlog.md` в `.claude/plans/` (скилл `/plan`) |
