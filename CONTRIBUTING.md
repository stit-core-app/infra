# Вклад в `stit-core-app/infra`

Этот репозиторий — инфраструктура и хаб единого приложения `stit-core-app` (локальная установка в Docker
из публичных образов в GHCR и серверный стек на VPS), построенный на шаблоне
[`project-infra-template-compose`](https://github.com/stit-core/project-infra-template-compose).

## С чего начать

- Прочитай [`CLAUDE.md`](CLAUDE.md) (ядро + роутер для людей и ИИ-агентов), [`docs/README.md`](docs/README.md)
  и [`docs/reference/architecture.md`](docs/reference/architecture.md).
- Установи git-хуки (`commit-msg`, `pre-commit`, `pre-push`): `make setup`.
- Живой VPS для проверки правок не нужен: `make check` локально прогоняет синтаксис обеих моделей Compose
  (серверной и локальной), проверку закреплённых образов и `mem_limit`, `yamllint`, `.tpl`, покрытие
  `.env.example`, frontmatter/симлинки `.agents/` и изолированные автотесты локальных команд.

## Принципы

- **Конфигурация — только через Git.** Любой сервис, маршрут или системная настройка описываются в
  `compose/*.yml`, `configs/` и `ansible/`. Никаких ручных хотфиксов по SSH мимо Git.
- **Секреты вне репозитория.** Боевые секреты и `<SVC>_TAG` живут только в `.env` (`600`, вне Git),
  токен сессии агента — в `.agent-session` (`600`, вне Git), локальное подключение к VPS — в `.env.local`
  на рабочей станции оператора. В репозитории лежат только плейсхолдеры `.env.example` и `.env.local.example`.
- **Закреплённые образы и ресурсная дисциплина.** Плавающие теги и `:latest` запрещены; у каждого
  контейнера задан явный `mem_limit`, на VPS стандарт памяти — `zram` (`zstd`).
- **Дотошность и forward-only.** Проверяй живой рантайм, граничные режимы и отсутствие тихих
  `WARN`/`ERROR` в логах; при замене решения удаляй старые конфиги и закрытые планы тем же коммитом.
  Тексты описывают только текущее устройство.

## Перед коммитом и Pull Request

```bash
make check    # validate + doctor + plan-check + project-check
```

- Новый `${VAR}` в `compose/` или `configs/**/*.tpl` добавляется в `.env.example` (а для локальной
  установки — в `render_env` внутри `scripts/local.sh`) тем же коммитом.
- Все операции вызываются через `make <verb>` (`make help`), YAML — 2 пробела без табов.
- **Conventional Commits** (хук `commit-msg`): `<type>(<scope>)?: <subject>`, subject ≤ 72 символов UTF-8.
  Типы: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `meta`, `perf`.

## Лицензия

Отправляя изменения, вы соглашаетесь, что вклад распространяется под лицензией **Apache-2.0** (см. [`LICENSE`](LICENSE)).
