# Экосистема — карта репо и операционный флоу

Канон экосистемы stit: из чего состоит проект, в каком порядке по нему идёт работа, как хаб находит
соседей и что каждый репо отдаёт и берёт. Остальные репо держат у себя короткую версию (своя роль,
соседи, как туда приходит работа) и ссылаются сюда. Корень проекта и его `CLAUDE.md` —
[`project-root.md`](project-root.md).

## Карта

Шаблоны `stit-core/*` форкаются в репо клиентской орги `<org>/*`. Проект — папка `~/git/<org>/` из
шаблона корня `harness-template`: в её корне — карта проекта `CLAUDE.md` и общие настройки сессии, в
папках корня — форки орги sibling-checkout'ами. Из корня ведётся вся работа
([`project-root.md`](project-root.md)):

```text
~/git/<org>/   ← harness-template (<org>/harness): CLAUDE.md, .claude/, local/
├─ strategy/   ← business-strategy-template
├─ infra/      ← project-infra-template-compose (этот репо)
├─ backend/    ← go-backend-template
├─ frontend/   ← spa-frontend-template
├─ site/       ← seo-frontend-template
├─ <bot>/      ← telegram-bot-template
└─ mobile/     ← mobile-template
```

| Шаблон → форк | Роль |
|---|---|
| `harness-template` → `<org>/harness` | корень проекта: карта проекта `CLAUDE.md`, общие настройки сессии, скиллы корня `/init-root` и `/root-status`; отсюда ведётся вся работа |
| `business-strategy-template` → `<org>/strategy` | design-time источник истины: бизнес, AJTBD, SWOT, Карта гипотез, Карта процесса-опыта, продукты (vision/surface, interface — Карта реализации историй, screens, fsd, слой страницы сайта, дизайн, telegram-bot-flow, mobile, services + domains), ИТ-периметр |
| `project-infra-template-compose` → `<org>/infra` | runtime проекта (docker-compose на VPS) и **хаб**: программы сквозных задач, выкатка тегов (`make bump`) |
| `go-backend-template` → `<org>/backend` | Go-сервис; в стеке хаба — сервис `backend` из коробки |
| `spa-frontend-template` → `<org>/frontend` | React SPA (кабинет, всё за логином); в стеке хаба — сервис `frontend` из коробки |
| `seo-frontend-template` → `<org>/site` | Astro SEO-сайт (индексируемый контент); в стеке хаба — сервис `site` из коробки |
| `telegram-bot-template` → `<org>/<bot>` | Telegram-бот (Python, aiogram) |
| `mobile-template` → `<org>/mobile` | KMP-приложение Android + iOS; релиз — в магазины |

Корень заводят из шаблона корня — «Use this template» или копией (`git clone --no-tags -o template`),
стратегию — клоном шаблона с историей, код-репо — форком, как в README своего шаблона. У корня и у
каждого форка — remote `template`, push в него закрыт (`git remote set-url --push template no_push`):
иначе случайный push проекта уйдёт в шаблон, а через его зеркало — на GitHub. Заведение ведёт скилл
корня `/init-root`; как приходят обновления из шаблонов — [`project-root.md`](project-root.md).

Слои методов strategy работают файлами. Приложение для них — stit-core-app, одно на все четыре
метода, в организации `stit-core-app`; оно проектируется, кода пока нет. Канон —
`business-strategy-template/.claude/rules/method-layers.md`, §4.

Библиотеки не форкаются, а подключаются зависимостью: `golibinfra` — Go-киты для Go-сервисов,
`pylibinfra` — Python-киты (потребитель — `telegram-bot-template`). Итого 8 шаблонов + 2 библиотеки.
Git-хостинг и container registry — Gitea `git.stit.tech`.

## Операционный флоу

Проект идёт от корня к коду:

1. **Корень проекта — первым.** Папка `~/git/<org>/` заводится из шаблона корня `harness-template` и
   хранится репо `<org>/harness`; в неё клонируются все репо проекта, и из неё ведётся вся работа —
   одной сессией Claude Code. В каждом репо сессия работает **обвязкой этого репо**: сначала его
   CLAUDE.md (с ним подхватываются правила и скиллы репо), дальше — его вербы, скиллы и гейты.
   Контракты репо живут в нём, поэтому его код в обход них не правят. Как корень устроен и как его
   завести — [`project-root.md`](project-root.md).
2. **Материалы заказчика** — в стратегию `<org>/strategy` (форк `business-strategy-template`); вход —
   `/entrypoint` (аналитик) и `/entrypoint-for-business` (клиент). Верхние слои — профиль и проблемы
   бизнеса, AJTBD, SWOT, Карта гипотез, Карта процесса-опыта — по желанию: их можно пропустить.
3. **Продукт** — слой проекта всегда начинается с него: что за продукт, для кого, поверхности,
   объекты и действия, возможности. Vision закрывается и при пропущенных верхних слоях: пустая связь
   с проблемой бизнеса — с причиной в долге, а не блокер.
4. **Облик — набросок дизайн-системы** с примерными ассетами, если они нужны, — примерно
   параллельно продукту: направлению и дизайн-системе нужно ядро продукта (что за продукт, кто им
   пользуется, поверхности), а не закрытый продуктовый слой.
5. **Интерфейс** — Карта реализации историй поверхности: истории, формы реализации, блоки,
   навигация, сценарии. У сайта и лендинга её нет: их путь — слой страницы (шаг 6).
6. **Макет.** У кабинета: экраны → тексты интерфейса → компоненты дизайн-системы → холст — варианты
   макета → макет; экраны можно делать до макета: так проще. У сайта и лендинга: слой страницы →
   облик → макет. У мобильного приложения и бота макета нет: по интерфейсу — карта приложения
   `mobile/<surface>/` или диалоги бота `telegram-bot-flow/<surface>/`, облик — токены дизайн-системы
   и голос продукта.
7. **FSD-карта** — после принятого макета: в макете поначалу много правок, и FSD-карта по
   неустоявшимся экранам заполнялась бы вхолостую.
8. **Домены, сервисы, ИТ-периметр** — после макета и FSD-карты; домен живёт у сервиса-владельца.
9. **Код** — по stable-артефактам стратегии, форки код-репо — из шаблонов. Реализация — из корня,
   через хаб `<org>/infra`:
   - `/init-project` читает strategy и проектирует инфру: стек и карту сервисов, service-doc'и,
     `/de-template`. VPS каждой среды поднимает `/bootstrap-vps`.
   - Сквозная задача — программа в `.claude/plans/` хаба (skill `/plan`, `references/program.md`):
     фазы по репо, у каждой фазы — свой план в репо фазы (`parent: infra:<slug>`). Фазы ведёт
     сессия корня — сама или фоновыми агентами, каждый в папке своего репо (`strategy/`,
     `backend/`, `frontend/`, `site/`, `<bot>/`, `mobile/`).
   - Сервис-репо останавливаются на образе в registry — их `/release`. Выкатка тега — только через
     хаб: `make bump SVC=<svc> TAG=<tag>`.
   - Мобильное приложение выпускается в магазины своим `/release`; деплой хаба его не касается, а
     задачи в `mobile/` приходят так же, из корня.
   - Изменение дизайна по ходу работы — в `strategy/`, скиллами strategy.

Ведут всё скиллы каждого репо, управление — из корня проекта. Порядок — рекомендация: начать можно
с любого места, пропуск пишется долгом и работу не держит
(`business-strategy-template/.claude/rules/guiding.md`, §5). На любой стадии работа идёт небольшими
выпусками с временем: результат каждого виден сразу, горизонт и масштаб выбирает человек.

**Прямой заход в отдельный репо** (сессия в папке репо — например, поработать только в backend) —
нормальный режим: репо работает своей обвязкой, а последствия для хаба оформляются
INFRA-HANDOFF-блоком — его печатает `/release` сервис-репо, а в backend, боте и mobile ещё и
`/infra-handoff` по ходу работы. В хабе блок применяется построчно — «Handoff-блок релиза» ниже.

## Резолв сиблингов

Репо проекта лежат в одном корне, и хаб находит соседа `<name>` так:

1. `<NAME>_REPO_PATH` из `.env.local`, если задан (`STRATEGY_REPO_PATH`, `BACKEND_REPO_PATH`,
   `SITE_REPO_PATH`, …): это путь, не секрет, читается grep'ом — формат файла в
   `.claude/rules/env-local.md`;
2. иначе `../<name>` (`../strategy`, `../backend`, …; имя бот-репо — по карте сервисов
   `docs/project/stack.md § Service map`).

Соседа нет на месте — скиллы не падают: печатают next-step «склонируй `<org>/<name>` рядом» и
продолжают с тем, что есть (например, `/init-project` ведёт стек по словам оператора). Сервис-репо
находят strategy своими полями `project-slug` / `strategy-path` (дефолт `../strategy`) / `surface`
в `docs/stack/service.md`.

## Кто что читает из `<org>/strategy`

Чтение read-only и одностороннее: продукт авторится только в strategy её скиллами, соседи его
читают. Исключение — выгрузка слоя приложением методов:
`business-strategy-template/.claude/rules/method-layers.md`, §4, «Второй автор стратегии». Пути —
внутри `docs/projects/<slug>/` strategy, где `<slug>` — папка продукта. Контракт со стороны
strategy — её `docs/README.md`, раздел «Что docs отдаёт соседям»: состав, закрытость и снимок
описаны там, здесь — карта.

| Репо | Кто читает | Что | Зачем |
|---|---|---|---|
| `<org>/infra` | `/init-project` | `vision.md`, `surface.md` (тип и род `web-kind` поверхности) | scope продукта → карта сервисов: поверхность `web` рода `landing` или `site` — сервис `site` (код `<org>/site`), рода `app` — `<org>/frontend` |
| | `/stack-deep-dive` | `surface.md` (+ `vision.md § Problem`) | какие поверхности public → сабдомены и edge-роуты |
| | `/de-template` | `vision.md § Problem` (+ `surface.md`) | шапка `CLAUDE.md` / `README.md` под проект |
| | `/smartdev` | наличие strategy, `vision.md`, `surface.md` | sanity на старте сессии |
| | `/plan` | `services/{service,platform}.md`, ИТ-периметр `docs/projects/infrastructure/`, манифесты готовности `design/<surface>/ready.yaml` | контекст программ: что собирать и где, готова ли поверхность к сборке; машиной хаб манифест не читает |
| `<org>/backend` | `/init-service`, `/scaffold` | `services/<svc>/domains/<ctx>/`, `services/_shared/`, паспорт `services/<svc>/README.md` | домены → Go-код сервиса |
| `<org>/frontend` | `/init-service`, `/de-template`, `/scaffold` | поверхность маршрута приложения (`web` рода `app`; `admin`, `desktop`, `embed`): FSD-карта `fsd/<surface>/`, экраны `screens/<surface>/` (карта `map.md` — маршруты, доступ, состояние в адресе; реестр `texts.md` — ключи текстов), пакет дизайна `design/` и `design/<surface>/` с манифестом готовности `ready.yaml`; контекстом — `interface/<surface>/`, глоссарий объектов, словарь действий, `services/<svc>/domains/` | stable-записи FSD-карты → слайсы кабинета: тема и компоненты — по дизайн-системе, тексты — по ключам, состояния — по словарю экранов |
| `<org>/site` | `/scaffold`, `/de-template` | слой страницы `site/<surface>/` (бриф, карта, планы, тексты по слотам), факты и голос (`facts.yaml`, `voice*.yaml`), пакет дизайна `design/` и `design/<surface>/` с манифестом готовности `ready.yaml`, получатели заявок `integration.md`, каталоги базы скилла (блоки, формы, события, `head`, боты — `.claude/skills/design-deep-dive/kb/site/…`) — снимком с локом | страницы и коллекции сайта; собирается единица с `ready: true` манифеста |
| `<org>/<bot>` | `/dialog-deep-dive` | `telegram-bot-flow/<surface>/` (+ `interface/<surface>/`, `services/*/domains/`) | флоу диалогов → StatesGroup, окна, фичи |
| `<org>/mobile` | `/init-service`, `/de-template`, `/scaffold` | `mobile/<surface>/` (+ `interface/<surface>/`, `services/*/domains/`) | карта приложения → `shared/`, `androidApp/`, `iosApp/` |

## Контракт сервис-репо ↔ хаб

Сервис-репо собирает образ и пушит его в registry своим `/release`; хаб его выкатывает.

| Сервис | Репо | `SVC=` | Тег в `.env` хаба |
|---|---|---|---|
| backend | `<org>/backend` | `backend` | `BACKEND_TAG` |
| frontend | `<org>/frontend` | `frontend` | `FRONTEND_TAG` |
| site | `<org>/site` | `site` | `SITE_TAG` |
| бот | `<org>/<bot>` | `bot` | `BOT_TAG` |

- **Registry.** Образы — в registry `REGISTRY_HOST` (дефолт `git.stit.tech`). Compose-фрагмент
  сервиса тянет `${REGISTRY_HOST:-git.stit.tech}/${PROJECT_NAME}/<svc>:${<SVC>_TAG}` (образец —
  `compose/backend.yml`), так что `PROJECT_NAME` в `.env` совпадает с org, куда `/release` пушит
  образ. VPS логинится в registry один раз — `docker login` с PAT из Gitea.
- **Тег — строго в `.env`** на VPS: `<SVC>_TAG` (UPPER_SNAKE от `SVC`), не литерал в compose.
- **Выкатка — только здесь:** `make bump SVC=<svc> TAG=<tag>` правит `<SVC>_TAG` в `.env` на VPS,
  гоняет init-контейнер миграций `<svc>-migrate` нового тега, пересоздаёт сервис (compose сам пуллит
  отсутствующий образ) и ждёт healthy; отказ миграций, тег без образа или образ, не ставший healthy за 90 с, —
  отказ верба и возврат на прежний тег. Rollback — тот же верб со старым тегом; релиз с миграцией приложения —
  после `make migrate SVC=<svc> CMD=down` образом откатываемого релиза, с миграцией кита — только выкаткой вперёд
  (`docs/reference/runbook.md`).
- **Из коробки** в стеке — `compose/backend.yml`, `compose/frontend.yml` и `compose/site.yml` (профили `backend`,
  `frontend` и `site`); бот добавляется `/add-service` по карте сервисов `docs/project/stack.md`.
- **Кабинет** — сервис `frontend` на `app.${DOMAIN}`; его API — `/api` того же адреса, edge ведёт его на бэкенд
  (один origin: без CORS, cookie сессии — host-only), а бэкенд сверяет `Origin` с `HTTP_CORS_ORIGINS` — тем же
  адресом. API для остальных потребителей — `api.${DOMAIN}`. Контракт образа — `docs/reference/deployment.md` в
  `<org>/frontend`; хаб выполняет его стеком: `compose/frontend.yml` (корень только для чтения, без привилегий), смок
  `-- frontend --` и приёмка `make accept SVC=frontend`. Одна поверхность — один форк: каждая кабинетная поверхность
  strategy — свой форк `<org>/frontend` и свой сервис хаба со своим адресом; в шаблоне это `frontend`, следующую
  добавляет `/add-service` по образцу `compose/frontend.yml`. Первый релиз на среде — ниже.
- **Контракт API** — `openapi.json` бэкенда на теге релиза: образ тега отвечает по спеке того же тега, версии в пути
  нет. Потребители — кабинет и приложение `<org>/mobile` — держат копию спеки с локом и обновляют её только
  синхронизацией с соседом `../backend`, стоящим на теге релиза: сборка потребителя соседней рабочей копии не требует.
  Изменение API бэкенд объявляет блоком INFRA-HANDOFF с адресатом «потребители API» — его разбирает шаг `WHO` ниже.
- **Сайт** — сервис `site` на корне `${DOMAIN}`, `www` — 301 на корень. Его контракт —
  `docs/reference/infra-handoff.md` в `<org>/site`; хаб выполняет его стеком: `compose/site.yml`, middleware
  edge, журнал доступа, CrowdSec с allowlist ботов, смок `-- site --` и приёмка `make accept SVC=site`.
  По контракту strategy каждая поверхность рода `site` или `landing` — свой форк `<org>/site` и свой сервис
  хаба с именем поверхности: в шаблоне это `site` (поле `infra-svc` форка сайта), следующую поверхность
  добавляет `/add-service` (вариант «Node-сервис на корневом домене»).
- **Mobile** в этот контракт не входит: образа и compose-сервиса у приложения нет, релиз в магазины —
  `/release` в `<org>/mobile`. Его инфра-поверхность (например, раздача `.well-known` для deep links,
  хосты API) приходит в хаб INFRA-HANDOFF-блоком.

### Handoff-блок релиза

`/release` сервис-репо печатает блок `=== INFRA HANDOFF · <org>/<svc> vX.Y.Z ===`; хаб применяет его по шагам:

1. `WHAT` — сервиса в стеке нет: сначала `/add-service`.
2. `ENV` — новый ключ: `${VAR}` в `compose/<svc>.yml` и декларация в `.env.example`; значение — в `.env` на VPS.
3. `PROXY` — требование к edge (лимит, редирект, заголовок): labels `compose/<svc>.yml` или
   `configs/traefik/dynamic/middlewares.yml.tpl` по rule `traefik-routing`.
4. `AI-BOTS` (сайт) — версия реестра не та, что в первой строке `configs/crowdsec/ai-bots.sources`:
   `make bots-sources` (сосед `<org>/site` на теге релиза).
5. Правки шагов 2–4 — одним коммитом, `make ship`.
6. `WHO` — потребители (клиенты) API: изменение контракта API стеком не применяется. Каждому потребителю — кабинету,
   приложению, другому клиенту проекта — фаза программы хаба в его репо (`frontend/`, `mobile/`, …): копия
   `openapi.json` с тега релиза, клиент по `ACTION` блока, гейт и `/release` потребителя. Ломающая правка (`RISK`
   называет отказ клиента прежней версии) выкатывается после этих фаз — порядок ниже; правка без такого риска их
   не ждёт.
7. `ACTION` — `make bump SVC=<svc> TAG=vX.Y.Z`; `RISK` читается до него, откат — `make bump` с прежним тегом
   (релиз с миграцией приложения — после `make migrate SVC=<svc> CMD=down`).
8. `AI-BOTS` (сайт) называет другую версию реестра, чем прошлый релиз, — `make allowlist`: списки всех ботов
   обновляются по новому реестру сразу. Политику `robots.txt` нового образа allowlist получает шагом 7 —
   `make bump SVC=site` завершает выкатку сайта недостающими списками и снимает списки закрытых ботов.
9. Сайт — `make accept SVC=site` (код 0) после каждой выкатки; `make status` — блоки `-- edge --` и
   `-- site --` без `ATTENTION`; кабинет — `make accept SVC=frontend` и блок `-- frontend --`. Что значит каждый ✗ и
   `ATTENTION` — `docs/reference/runbook.md`.

Норма для блока `/infra-handoff`, который пишут по ходу работы (бэкенд, бот, mobile), — та же форма без версии,
`=== INFRA HANDOFF · <org>/<svc> ===`: версию даёт выпуск, который его собирает, адресата называет строка `WHO`.

**Ломающее изменение API** — фазы потребителей закрываются до выкатки бэкенда:

1. Копия спеки — с тега релиза бэкенда; клиент понимает новый контракт, а где правка позволяет, — и прежний.
2. Приложение выпускается в магазины до выкатки бэкенда и встречает оба контракта. Его прежние версии остаются у
   пользователей: правку, которую они не переживут, порядок выкатки не спасает — её решает фаза бэкенда
   совместимостью.
3. Кабинет, который понимает оба контракта, выкатывается до бэкенда (`make bump SVC=frontend`, затем
   `make bump SVC=backend`); кабинет только под новый контракт — сразу после бэкенда: окно расхождения — одна
   выкатка. Затем `make accept SVC=frontend`.

**Первый релиз сайта на среде** — `ACTION` длиннее:

1. DNS: A-запись `www.<DOMAIN>` на VPS (роутер `site-www`; у среды на поддомене имени `www` обычно нет —
   preflight предупреждает); Docker Engine ≥ 25 — строка `docker engine` в `make doctor`.
2. `.env` на VPS — секция `profile site` по `.env.example` (канал формы). На не-прод среде (`ROBOTS_POLICY=noindex`
   ставит `make new-env`) — ещё замок `STAGING_BASIC_AUTH_USERS` и `make deploy` до профиля: замок рендерится в
   конфиг edge раньше, чем появится содержимое сайта.
3. `site` в `COMPOSE_PROFILES` и сразу `make bump SVC=site TAG=vX.Y.Z` — он ставит `SITE_TAG`, а после healthy
   строит allowlist ботов по `robots.txt` образа: профиль без тега роняет `make deploy` (FAIL `image tags` в
   `make doctor`), а бамп без профиля поднимает сервис, которым `make deploy` не управляет.
4. `make accept SVC=site` — код 0 в профиле среды (прод или не-прод за замком).

**Первый релиз кабинета на среде** — `ACTION` длиннее:

1. Бэкенд — в стеке: API кабинета — `/api` его адреса (профили `postgres,backend`, первый тег —
   `make bump SVC=backend TAG=<тег>`).
2. DNS: A-запись `app.<DOMAIN>` на VPS (при профиле `frontend` её проверяет строка `dns` в `make doctor`); Docker
   Engine ≥ 25 — строка `docker engine` в `make doctor`.
3. `.env` на VPS — секция `profile frontend` по `.env.example` (`FRONTEND_SENTRY_DSN` — по желанию); `DOMAIN` —
   запись хоста: другую при профиле `frontend` отвергает `make deploy`.
4. `frontend` в `COMPOSE_PROFILES` и сразу `make bump SVC=frontend TAG=vX.Y.Z` — он ставит `FRONTEND_TAG` и ждёт
   healthy: профиль без тега роняет `make deploy` (FAIL `image tags` в `make doctor`), а бамп без профиля поднимает
   сервис, которым `make deploy` не управляет.
5. `make accept SVC=frontend` — код 0; `make status` — блок `-- frontend --` без `ATTENTION`.
