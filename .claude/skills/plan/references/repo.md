# Профиль репо для /plan — project-infra-template-compose (хаб)

- **Роль:** хаб проекта (`<org>/infra`). Сквозная задача, которая меняет больше одного репо,
  планируется здесь как программа — `references/program.md`: фазы по репо (их ведёт сессия корня
  проекта — сама или фоновыми агентами), выкатка. Работа самого хаба (compose, configs, ansible, скрипты) — обычный план.
- **Маршрут задачи:** таблицы «Маршрут задачи» нет — `CLAUDE.md` § Точка входа («Planning-first») и
  таблица режимов скилла `/smartdev`: содержательное изменение (не truly-atomic: топология,
  env-контракт, security-sensitive, несколько файлов) — план, сквозная задача — программа;
  truly-atomic правка — сразу, RED→GREEN; багфикс — `/triage`.
- **Гейт перед «готово»:** `make check` (validate + doctor + plan-check + project-check); после
  деплоя — `make ps`.
- **Проверка планов:** `make plan-check` (входит в `make check`; pre-commit проверяет, когда
  меняется `.claude/plans/`).
- **Сводка планов:** `make status` → `== Plan ==` (или `make plan-check A=--summary`).
- **Коммит плана без кода:** `meta(plan): …` — типы коммитов держит хук `commit-msg`
  (`CLAUDE.md` § Стиль и границы).
- **Типовые проверки шагов:** `make validate` → OK · `make doctor` → OK (локально без `.env` —
  SKIP, это норма) · `make check` → зелёный · после `make ship` — `make ps` → healthy, `make logs SVC=<svc>`
  без тихих `WARN`/`ERROR`/ретраев · выкатка тега — `make bump SVC=<svc> TAG=<tag>` → `make ps` healthy,
  у сайта и кабинета `make accept SVC=site|frontend` → код 0 · временные стенды, контейнеры и `worktree` убраны.
- **Показ результата:** `make validate` и дифф — локального стека нет; после разрешённой выкатки —
  `make ps`, у кабинета и сайта ещё `make accept SVC=<svc>`. Сам показ ничего не выкатывает.
- **Handoff:** оператору VPS — значения новых `${VAR}` в `.env` по `.env.example`, DNS, доступ к
  registry; соседним репо — через фазы программы. Накопителя handoff нет: недоставленное при закрытии
  плана — в бэклог или новый план.
- **Разбор падений:** skill `/triage` — сначала воспроизвести падение (RED).
- **До плана выясни:**
  - границы задачи и что не входит; какие сервисы, среды (dev / staging / prod) и профили
    `COMPOSE_PROFILES` затронуты;
  - env и секреты: новые `${VAR}` — в `.env.example` с комментарием, как получить значение; кто и
    когда заполнит `.env` на VPS;
  - топология и сети: новый сервис, сеть `proxy` или `backend-net`, публичность через traefik с
    `crowdsec@file`, зависимость от postgres;
  - выкатка и простой: рестарт traefik static — это простой; смена environment пересоздаёт
    потребителей; порядок выкатки;
  - откат: откатывает ли down-путь; есть ли restore-point до destructive-шага (backup, restic);
  - сквозная ли задача: если нужны правки в соседних репо — это программа (`references/program.md`).
