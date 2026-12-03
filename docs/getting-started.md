# Getting started — от шаблона к своему проектному VPS

**[META]** Этот файл — для потребителя шаблона. Описывает путь от форка до проекта, который
ничего не помнит про шаблон. Удаляется на шаге де-темплейтизации (`/de-template`).

Принцип: **поднимите платформу скриптами, спроектируйте проект скиллами — не правьте фундамент
руками.** Multi-env: один проект имеет N сред (`dev`, `prod`, ...) — **N отдельных VPS**, по
одному на `ENV`. Шаги 2–6 проходите на каждый VPS отдельно; 0, 1, 7 и 8 — один раз на проект.

**Место в экосистеме.** Этот форк — хаб проекта: здесь живут программы сквозных задач, отсюда идёт
выкатка образов сервис-репо (`make bump`). Продукт проектируется раньше, в соседнем `<org>/strategy`
(`/entrypoint`). Все форки лежат в корне проекта `~/git/<org>/`, и работа ведётся из корня — карта
проекта там же, в корневом `CLAUDE.md` (`docs/reference/project-root.md`). Карта и флоу —
`docs/reference/ecosystem.md`.

**Где вы работаете.** Репо живёт на **рабочей станции оператора** — здесь authoring / validate /
plan / ship. Живого стека локально нет: приложения и контейнеры крутятся на удалённом VPS (один
VPS = одна среда). `make ship` пушит и триггерит remote `deploy.sh` по SSH; ops-вербы (`make ps`/
`logs`/`restart`) ходят на VPS через `scripts/tools/ssh.sh` (connection из `.env.local`,
fallback `ansible/inventory.ini`).
Локально `make validate` собирает модель стека на образцовом env из `.env.example` при всех профилях; SKIP
live-проверок `make doctor` без `.env` — норма, не падение.

## Pre-requisites

- Куплены VPS (Debian 12 / Ubuntu 24.04, 2–4 GB RAM, 40+ GB disk) — по одному на env.
- На VPS — Docker Engine ≥ 25 с плагином compose: новый VPS получает свежий движок на шаге 2; на VPS,
  поднятом раньше, версию называет `make doctor` (строка `docker engine`), обновление —
  `docs/reference/runbook.md § Docker Engine старше 25`.
- Для каждого env опубликован домен с A-записью на IP соответствующего VPS (LE HTTP-01); сайту на
  корне нужна ещё запись `www.<домен>`, кабинету — `app.<домен>`, API бэкенда — `api.<домен>` (или одна
  wildcard-запись `*.<домен>`). Convention — `<env>.<домен>` или `<env>-<домен>`, но это вне шаблона.
- Аккаунт в Gitea (`git.stit.tech`) с доступом к `<org>`; PAT для registry — только у закрытого registry (шаг 1).
- Локально: ansible 2.15+, git, ssh.

## 0. Форк

1. Gitea (`https://git.stit.tech`) → `stit-core/project-infra-template-compose` →
   **Use this template** → `<org>/infra`.
2. В корне проекта (заведён из шаблона корня `harness-template` — `docs/reference/project-root.md`):
   `cd ~/git/<org> && git clone git@git.stit.tech:<org>/infra.git && cd infra`. Remote шаблона — без
   его тегов, push в него закрыт: иначе случайный push проекта уйдёт в шаблон, а через его зеркало — на
   GitHub.
   ```bash
   git remote add --no-tags template git@git.stit.tech:stit-core/project-infra-template-compose.git
   git remote set-url --push template no_push
   ```
3. `make setup` — ставит git-хуки (commit-msg, pre-commit на `.claude/plans/` + `docs/project/`)
   и PyYAML для frontmatter-проверки.

## 1. Доступ к registry (один раз на проект)

Образы сервис-репо (backend, frontend, site, бот) лежат в registry `REGISTRY_HOST` (дефолт
`git.stit.tech`, Gitea): пушит их `/release` сервис-репо, VPS пуллит. Registry stit-core-app — публичный
GHCR, `REGISTRY_HOST=ghcr.io` в `.env` (шаг 4): образы `ghcr.io/stit-core-app/<svc>` VPS скачивает без входа,
PAT и логин не нужны. Закрытый registry, как Gitea, пускает только с логином: каждому VPS нужен PAT
(Gitea → Settings → Applications), логин — на шаге 3. Секреты проекта целиком живут в `.env` на VPS (шаги 4
и 6) — контракт `.claude/rules/multi-env.md`.

## 2. Bootstrap чистого VPS

Канон — skill `/bootstrap-vps` (ведёт весь шаг). Под капотом:

```bash
ansible-galaxy collection install -r ansible/requirements.yml   # один раз: ansible.posix
cp ansible/inventory.example.ini ansible/inventory.ini
$EDITOR ansible/inventory.ini   # ansible_host, project_name, project_repo_url, operator_ssh_pubkey
ssh-copy-id root@<vps>           # один раз — SSH-ключ на VPS
ansible-playbook -i ansible/inventory.ini ansible/bootstrap.yml
```

Что делает playbook:
1. `base` — apt update, swap 2G, journald limits, sysctl tuning.
2. `ssh-hardening` — no password auth, root key-only, fail2ban на `:22`.
3. `docker` — docker-ce + compose-plugin.
4. `stit-onboard` — `/opt/<project>-infra/`, ed25519 deploy key (печатает pubkey), clone из
   `<org>/infra` (упадёт на первом запуске — нет ключа в Gitea, см. шаг 3).

## 3. Зарегистрировать deploy key и войти в закрытый registry

Из вывода ansible скопируйте pubkey → `<org>/infra` → Settings → Deploy Keys (read-only).
Перезапустите clone:

```bash
ansible-playbook -i ansible/inventory.ini ansible/bootstrap.yml --tags onboard
```

Публичному GHCR stit-core-app логин не нужен. Закрытый registry — логин на VPS (PAT из шага 1; хост —
`REGISTRY_HOST`, дефолт `git.stit.tech`):

```bash
ssh root@<vps> 'docker login git.stit.tech -u <user> -p <PAT>'
```

## 4. Заполнить `.env` на VPS

```bash
ssh root@<vps>
cd /opt/<project>-infra
PROJECT_NAME=acme ENV=prod DOMAIN=acme.com ACME_EMAIL=ops@acme.com \
make new-env
```

Создаёт `.env` (chmod 600) — identity + ACME и `ROBOTS_POLICY` по `ENV`: `prod` — `index`, любая
другая среда — `noindex` (сайт не-прод среды закрыт от индексации с первого деплоя; замок с паролем —
`STAGING_BASIC_AUTH_USERS`, `.env.example § profile site`). Секреты профилей дописываются по
необходимости (шаг 6). `CROWDSEC_BOUNCER_API_KEY` заполняется автоматически на
первом деплое. Registry stit-core-app — GHCR: допишите `REGISTRY_HOST=ghcr.io` (см. `.env.example`). Строка
`# COMPOSE_PROFILES=` закомментирована — раскомментируете по мере активации сервисов.

## 5. Первый деплой — минимальный стек

С рабочей станции оператора:

```bash
make ship          # commit + check + push + (на main) ssh-deploy
```

Или на VPS с пошаговым stdout: `make deploy`. Что произойдёт:
1. `render-configs.sh` — envsubst для traefik.yml / middlewares / landing из `.env`.
2. CrowdSec стартует первым: bouncer auto-register на первом подъёме — заполняет `CROWDSEC_BOUNCER_API_KEY`.
3. Остальные always-on (traefik / landing) стартуют.
4. Traefik запрашивает LE-cert на `${DOMAIN}` (landing).

Проверка: `make ps` (все healthy), `curl -fsS https://${DOMAIN}/` (landing через traefik+LE).

## 6. Активация дополнительных профилей

По мере того, как нужны postgres / storage / backend / кабинет / сайт, — заполняете секреты и активируете профиль.

1. Возьмите набор переменных профиля из `.env.example` (контракт с комментариями,
   как что сгенерировать — `openssl rand`, где нужен случайный секрет). Допишите
   заполненные `VAR=value` в `.env` на VPS.
2. Там же в `.env` отредактируйте:
   ```bash
   COMPOSE_PROFILES=postgres,storage
   ```
   (`storage` обязательно с `postgres` — backup делает pg_dumpall; deploy.sh валидирует.)
3. `make ship` (без MSG, чистое дерево → push + deploy). Compose сам пересоздаёт
   сервисы, чей environment изменился.
4. Сервис сервис-репо (`backend`, `frontend`, `site`) поднимает его первый тег: профиль в `COMPOSE_PROFILES` и
   сразу `make bump SVC=<svc> TAG=vX.Y.Z` (образ — из registry; закрытому — логин из шага 3); профиль без тега
   роняет `make deploy` (FAIL `image tags` в `make doctor`).

Какой профиль какие переменные требует — `.claude/rules/multi-env.md § Profile-based opt-in`.

**Бэкенд** (`<org>/backend`, профиль `backend`): секция `profile backend` в `.env` (с профилем `postgres`), затем
`backend` в `COMPOSE_PROFILES` и сразу `make bump SVC=backend TAG=vX.Y.Z` — миграции нового тега идут раньше api,
шина `nats` поднимается вместе с ним. Не стартует — `docs/reference/runbook.md § Backend в restart-loop`.

**Кабинет** (`<org>/frontend`, профиль `frontend`) — после бэкенда: его API — `/api` того же адреса. Запись
`app.<домен>`, секция `profile frontend` в `.env`, затем `frontend` в `COMPOSE_PROFILES` и сразу
`make bump SVC=frontend TAG=vX.Y.Z`; затем `make accept SVC=frontend` — код 0. Порядок —
`docs/reference/ecosystem.md § Handoff-блок релиза`, «Первый релиз кабинета на среде».

**Учётная запись и агент** — после бэкенда. Учётную запись заводит `make password` человеком в терминале: на
сервере, где бэкенд (`HOST_ROLE` `all` или `edge`), или с рабочей станции — через `ssh -t`. Повтор с тем же
логином задаёт пароль заново и закрывает все входы, с другим — отказ. Агент входит по HTTPS из хаба:
`APP_URL=https://app.<домен>` в `.env.local`, затем `make agent-login` человеком в терминале.

**Сайт** (`<org>/site`, профиль `site`) выкатывается тегом из registry: секция `profile site` в `.env`
(на не-прод среде — ещё замок `STAGING_BASIC_AUTH_USERS` и `make deploy`), затем `site` в
`COMPOSE_PROFILES` и сразу `make bump SVC=site TAG=vX.Y.Z` — он ставит `SITE_TAG` и ждёт healthy; затем
`make accept SVC=site` — код 0. Порядок и DNS — `docs/reference/ecosystem.md § Handoff-блок релиза`,
«Первый релиз сайта на среде».

## 7. `/init-project` — спроектировать инфру под продукт

Skill-оркестратор `/init-project` ведёт онбординг инфры: читает продуктовый контекст из соседнего
`<org>/strategy` (vision / surface продукта `docs/projects/<slug>/` — форк `business-strategy-template`,
sibling-checkout) → проектирование стека и **карты сервисов** (`/stack-deep-dive`) → hosted-сервисы
(`/service-deep-dive`) → `/de-template`. Сам не проектирует — чейнит специализированные скиллы: они
наполняют `docs/project/*` (`stack.md` + `services/<name>.md`) до `status: stable`, затем — развёртывание.

Продуктовый слой (vision / surface) **не авторится здесь** — он живёт в `<org>/strategy` (продукт
в `docs/projects/<slug>/`) и проектируется его скиллами первым, до инфры (`/entrypoint`). Этот шаг
читает его как scope. Резолв пути — `docs/reference/ecosystem.md`.

## 8. `/de-template` — своя инфра

`/de-template` читает stable-артефакты `docs/project/` и правит сам репо: прунит неиспользуемые
`compose/*.yml` + секции `.env.example` (при сайте на корне — и заглушку `landing` с
`configs/landing/`), ставит `COMPOSE_PROFILES`, кастомит `CLAUDE.md`/README под идентичность
проекта, срезает scaffolding.
Cross-repo (форки backend/frontend, заполнение `.env` на VPS) — печатает next-steps, не выполняет.

## Готово

Проект больше ничего не помнит про шаблон: свой домен, свой набор профилей, свой `CLAUDE.md`.
Дальше работа ведётся из корня проекта: инфра — дневной флоу через `/smartdev` (устройство
`.claude`-слоя — `docs/contributing.md`), сквозные задачи — программами этого репо, выкатка —
`make bump` (`CLAUDE.md § Оркестрация`). Когда что-то сломалось — `docs/reference/runbook.md`.
