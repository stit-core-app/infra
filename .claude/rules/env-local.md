---
name: env-local
description: Формат и правила ./.env.local — локальный gitignored файл рабочей станции с connection к VPS (SSH_HOST/PORT/USER/PROJECT_NAME или HOST=) и токенами, которые юзер кидает в чат. Host берётся отсюда, не хардкодится. Доступ к значению — через tools (grep в bash), не цитированием в чат. Грузится при работе с .env.local или scripts/tools/ssh.sh.
paths:
  - ".env.local"
  - ".env.local.example"
  - "scripts/tools/ssh.sh"
---

# Workstation creds — .env.local

`./.env.local` живёт **на рабочей станции оператора** и хранит то, что нужно для ops по VPS из
этого репо: **connection** к серверу + любые **токены**, которые оператор присылает. Это **не**
runtime-секреты приложения и **не** серверный `.env`:

| Файл | Где | Что |
|---|---|---|
| `.env.local` | workstation, gitignored | SSH connection (`SSH_HOST`/`SSH_PORT`/`SSH_USER`/`PROJECT_NAME` или `HOST=user@ip`) + токены оператора |
| `.env` | **на VPS** и в папке локальной установки (её секреты — `secrets-and-env.md § Локальная установка`) | identity + ACME + секреты профилей — единственный источник секретов стека, см. `secrets-and-env.md` |

- SSH-**ключ** лежит на машине (`~/.ssh/…`); в файле — только **куда** ходить (host/port/user).
  **Host берётся из `.env.local`, ничего не хардкодим** в скриптах.
- Живёт в корне, в `.gitignore` (покрыт `.env.*` + `*.local`). Committed только `.env.local.example`
  (плейсхолдеры + откуда брать). В авто-backup'ы не уезжает — копию держит оператор.
- **Формат:** dotenv, `KEY=value` на строку. Парсится `grep`'ом, **не** `source`'ом — без
  многострочных значений, `$`-подстановок, inline-команд.

## Поведение: токен из чата → в `.env.local`

Когда оператор присылает токен/креду в чат — агент **записывает её в `.env.local`** (Write/Edit) под
понятным ключом и **не повторяет значение** в ответе. Подтверждает фактом («записал `<KEY>` в
`.env.local`»), не цитируя секрет. Это канон этого репо.

## Security-инвариант

- **Доступ к значению — только через tools.** `scripts/tools/ssh.sh` сам `grep`-ает `KEY=` из
  `.env.local` и использует значение внутри bash-процесса — в stdout/transcript оно не попадает.
- ❌ **`Read`/`cat`/echo ради значения креда — необратимая утечка** в transcript: придётся
  ротировать. Нужен токен — зови tool, не вытаскивай значение в чат.
- ❌ Эхоить приватный deploy-key, registry-PAT, токены при онбординге/bootstrap (skill
  `bootstrap-vps`): подтверждай факт, не печатай значение. Pubkey deploy-key — публичный, его
  регистрируют в Gitea.
- ❌ Коммитить `.env.local` (gitignore страхует, но `git add -A` цепляет — проверяй `git status`).
- ❌ Класть сюда долгоживущие runtime-секреты приложения (их место — серверный `.env`) — и не дублировать сюда серверный `.env` целиком.

## Известные ключи

| Ключ | Используется | Примечание |
|---|---|---|
| `SSH_HOST` / `SSH_PORT` / `SSH_USER` | `scripts/tools/ssh.sh` (ops-вербы, exec-канал произвольных команд, серверный смок `make status`) | куда ходить; ключ — на машине |
| `HOST` | `ssh.sh` (override `user@ip`) | разовая сессия на другой хост |
| `PROJECT_NAME` | `ssh.sh` (`REMOTE_DIR=/opt/<p>-infra`) | имя проекта на VPS |
| `APP_URL` | `scripts/agent.py` (`make agent-login`, `make api`, `make agent-logout` из хаба) | адрес кабинета сервера `https://app.<домен>`, без пути: агент входит в его `/api` по HTTPS; не секрет |
| `APP_LOGIN` | `scripts/agent.py` | логин по умолчанию для `make agent-login`; не секрет |
| `<NAME>_REPO_PATH` (`STRATEGY_`/`BACKEND_`/`FRONTEND_`/`SITE_`/`MOBILE_`/…) | скиллы (init-project/stack-deep-dive/de-template/smartdev) + оркестрация по сиблингам (`CLAUDE.md § Оркестрация`); `SITE_REPO_PATH` — ещё `make bots-sources` и `make doctor` (`scripts/tools/bots-sources.sh`) | путь к sibling-репо `<org>/<name>`; дефолт `../<name>` (резолв — `docs/reference/ecosystem.md`); **не секрет** (путь, читается grep'ом) |
| `<TOKEN>` | по мере необходимости | токены, присланные оператором (registry/API/…) |
