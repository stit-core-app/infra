.PHONY: help up down password update rebuild uninstall agent-login api agent-logout strategies strategy-add strategy-remove strategy-connect validate doctor check ship deploy render server-only env-form ps logs restart recreate build bump migrate backup allowlist accept restore-pg status search new-env setup plan-check project-check bots-sources template-update

SHELL := /usr/bin/env bash

# Один словарь для агента: make <verb>. Concise-by-default; FORMAT=detailed —
# полный разбор (validate). Passthrough-аргументы: SVC= (restart/logs) /
# SNAPSHOT= (restore-pg) / Q=,P= (search) / ENV= (new-env) / A= (status) /
# MSG= (ship).
#
# compose интерполирует ${...} из --env-file .env: identity, ACME, секреты
# профилей и image-теги (<SVC>_TAG — бампаются строго через .env, верб `bump`).
# .env — единственный источник секретов (см. .claude/rules/secrets-and-env.md).
# У локальной установки (ENV=local в .env, её ставит make up) модель своя: список
# фрагментов — scripts/local.sh, поверх них compose.local.yml и файл папки проектов.
LOCAL := $(shell bash scripts/local.sh is-local && echo 1)
COMPOSE_ARGS := --env-file .env \
                $(if $(LOCAL),$(shell bash scripts/local.sh files),-f docker-compose.yml $(addprefix -f ,$(wildcard compose/*.yml)))

help: ## сгруппированный список команд
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@ / {printf "\n\033[1m%s\033[0m\n", substr($$0, 5); next} \
		/^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-13s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

##@ LOCAL
# Приложение на этом компьютере, без сервера: compose.local.yml и scripts/local.sh.
up: ## локальная установка: первый запуск спросит логин и пароль и положит пустой список стратегий, потом — просто поднимает; порт первого запуска — LOCAL_PORT=
	@bash scripts/local.sh up

down: ## остановить локальную установку; база остаётся
	@bash scripts/local.sh down

# На сервере make password ещё и заводит первую учётную запись (scripts/account.sh); с рабочей станции он идёт
# на сервер с терминалом — ssh -t: логин и пароль человек вводит в терминал команды на сервере.
password: ## новый пароль учётной записи, в терминале: логин тот же, пароль скрытым вводом; закрывает все входы, и вход агента тоже; на сервере — и первая учётная запись
ifdef LOCAL
	@bash scripts/local.sh password
else
	@if [ -f .env ]; then bash scripts/account.sh; else bash scripts/tools/ssh.sh tty make password; fi
endif

update: ## новая версия установки: git pull в этой папке и make up; правленые файлы репо и откат на версию — отказ
	@bash scripts/local.sh update

rebuild: ## база заново из файлов стратегий, в терминале: проекты подключаются снова, учётная запись — заново; сбой — база прежняя
	@bash scripts/local.sh rebuild

# Образы и учебный проект удаляют только IMAGES=1 и APP_DATA=1 из командной строки: одноимённые переменные
# окружения их не тронут.
uninstall: ## удалить установку, в терминале: контейнеры, базу, .env, вход агента и список стратегий; образы — только с IMAGES=1, учебный проект — с APP_DATA=1; файлы стратегий остаются
	@bash scripts/local.sh uninstall "$(if $(filter command line,$(origin IMAGES)),$(IMAGES))" "$(if $(filter command line,$(origin APP_DATA)),$(APP_DATA))"

# Агент шлёт запросы в API установки командой scripts/agent.py: человек один раз входит паролем, в
# .agent-session остаётся вход, а не пароль. M, P и BODY уходят команде окружением как есть: make их
# не раскрывает, и `$` в теле запроса остаётся `$`.
AGENT = command -v python3 >/dev/null || { echo "ERR: командам агента нужен python3" >&2; exit 2; }; python3 -I scripts/agent.py
unexport M P BODY
api: export AGENT_M := $(value M)
api: export AGENT_P := $(value P)
api: export AGENT_BODY := $(value BODY)

agent-login: ## вход агента: логин и пароль в терминале; в .agent-session (права 600) — вход, не пароль
	@$(AGENT) login

api: ## запрос агента в API установки его входом: make api [M=POST] P=/api/projects [BODY='{…}']; ответ — в stdout
	@$(AGENT) api

agent-logout: ## закрыть вход агента и удалить .agent-session
	@$(AGENT) logout

# Подключить стратегии (скилл connect-strategies) — scripts/strategies.py: поиск форков в названных папках,
# список подключённых стратегий установки projects.local.yml и подключение проекта входом агента. DIRS, DIR,
# ORG, NAME и DESC уходят команде окружением как есть, как M, P и BODY у make api. Совместим ли формат форка,
# make strategies сверяет по описи утилиты слоя запущенного бэкенда; стек не поднят — «проверит подключение».
STRATEGIES = command -v python3 >/dev/null || { echo "ERR: подключению стратегий нужен python3" >&2; exit 2; }; python3 -I scripts/strategies.py
unexport DIRS DIR ORG NAME DESC
strategies: export STRATEGY_DIRS := $(value DIRS)
strategy-add strategy-remove strategy-connect: export STRATEGY_DIR := $(value DIR)
strategy-connect: export STRATEGY_ORG := $(value ORG)
strategy-connect: export STRATEGY_NAME := $(value NAME)
strategy-connect: export STRATEGY_DESC := $(value DESC)

strategies: ## стратегии: без DIRS — что подключено; DIRS='~/projects ~/work' — поиск форков до 3 уровней, список до подключения (FORMAT=json)
	@if [ -z "$$STRATEGY_DIRS" ]; then $(STRATEGIES) list; exit; fi; \
	manifest=$$(mktemp) || exit 2; trap 'rm -f "$$manifest"' EXIT; \
	bash scripts/local.sh manifest "$$manifest" 2>/dev/null || : >"$$manifest"; \
	$(STRATEGIES) find "$$STRATEGY_DIRS" --manifest="$$manifest" $(if $(filter json,$(FORMAT)),--json)

strategy-add: ## форк — в список подключённых стратегий, на запись и по тому же пути: make strategy-add DIR=<форк>; потом make up. Установку с одной папкой проектов переводит только SWITCH=1
	@$(STRATEGIES) add "$$STRATEGY_DIR" $(if $(filter 1,$(SWITCH)),--switch)

strategy-remove: ## форк — из списка подключённых стратегий: make strategy-remove DIR=<форк>; потом make up. Папку не трогает
	@$(STRATEGIES) remove "$$STRATEGY_DIR"

strategy-connect: ## подключить проект входом агента: make strategy-connect DIR=<форк> ORG=<организация> NAME=<имя> [DESC=<описание>] — connectProject и loadProject
	@if [ -n "$$STRATEGY_DESC" ]; then $(STRATEGIES) connect "$$STRATEGY_DIR" "$$STRATEGY_ORG" "$$STRATEGY_NAME" "$$STRATEGY_DESC"; \
	else $(STRATEGIES) connect "$$STRATEGY_DIR" "$$STRATEGY_ORG" "$$STRATEGY_NAME"; fi

##@ LOOP
validate: ## Compose syntax + модель и правила локальной установки + закреплённые образы + mem_limit + yamllint + .tpl + .env coverage + frontmatter/.agents + умолчания edge + адрес кабинета + скрипты стека + команда агента + вербы установки (FORMAT=detailed)
	@bash scripts/tools/validate.sh $(if $(filter detailed,$(FORMAT)),--format=detailed)

doctor: ## Live fail-fast preflight: compose/render/dns/env (A= --full)
	@bash scripts/tools/doctor.sh $(A)

check: ## Каноничный pre-ship gate: validate + doctor + plan-check + project-check
	@echo "→ make validate"
	@$(MAKE) -s validate
	@echo "→ make doctor"
	@$(MAKE) -s doctor
	@echo "→ make plan-check"
	@$(MAKE) -s plan-check
	@echo "→ make project-check"
	@$(MAKE) -s project-check
	@echo "✓ check clean"

##@ SHIP
ship: ## commit + check + push + (на main) ssh-deploy. usage: make ship MSG="feat(foo): bar"
	bash scripts/ship.sh "$(MSG)"

deploy: ## на VPS: git pull + render + compose up --wait
	bash scripts/deploy.sh

render: ## envsubst для configs/**/*.tpl из .env
	bash scripts/render-configs.sh

##@ OPS
# Ops-вербы выполняются НА VPS, в папке локальной установки — на её стеке. Sentinel —
# наличие `.env` (он есть на сервере и у установки, в рабочей копии хаба его нет):
# есть .env → локальный docker; нет → проксируем через scripts/tools/ssh.sh на VPS.
# Connection для ssh.sh — из .env.local (см. .claude/rules/{make-first,env-local}.md).
#
# Форма .env проверяется раньше, чем его прочтут compose и шелл скрипта: на строке не той
# формы они сами печатают её кусок — хеш замка, пароль. Без .env проверять нечего.
up down password update rebuild uninstall agent-login api agent-logout strategies strategy-add strategy-remove strategy-connect ps logs restart recreate build bump migrate restore-pg: env-form
env-form:
	@bash scripts/preflight-env.sh form

# У локальной установки из OPS работают ps, logs, restart, recreate и migrate — на её модели, через
# scripts/local.sh: его compose() снимает переменные шелла, которые меняют модель (make validate
# держит, что ветка установки docker сама не зовёт). Остальные вербы — только для сервера: версии
# образов установки закреплены в compose.local.yml, а бэкапа, CrowdSec и рендера конфигов у неё нет.
render build bump backup allowlist accept restore-pg: server-only
server-only:
	@if [ -n "$(LOCAL)" ]; then echo "ERR: это верб сервера, а здесь локальная установка (ENV=local в .env): её вербы — make up и make down" >&2; exit 2; fi

ps: ## статус сервисов (на VPS; с workstation — через ssh)
ifdef LOCAL
	@bash scripts/local.sh ps
else
	@if [ -f .env ]; then docker compose $(COMPOSE_ARGS) ps; \
	else bash scripts/tools/ssh.sh exec make ps; fi
endif

logs: ## логи --tail=100, без follow (SVC= один сервис; с workstation — через ssh)
ifdef LOCAL
	@bash scripts/local.sh logs "$(SVC)"
else
	@if [ -f .env ]; then docker compose $(COMPOSE_ARGS) logs --tail=100 $(SVC); \
	else bash scripts/tools/ssh.sh exec make logs SVC=$(SVC); fi
endif

restart: ## рестарт одного сервиса: make restart SVC=backend
	@if [ -z "$(SVC)" ]; then echo "usage: make restart SVC=<name>"; exit 2; fi
ifdef LOCAL
	@bash scripts/local.sh restart "$(SVC)"
else
	@if [ -f .env ]; then docker compose $(COMPOSE_ARGS) restart $(SVC); \
	else bash scripts/tools/ssh.sh exec make restart SVC=$(SVC); fi
endif

recreate: ## пересоздать сервис — подхват ротированного .env-значения/тега (restart не перечитывает environment): make recreate SVC=backend
	@if [ -z "$(SVC)" ]; then echo "usage: make recreate SVC=<name>"; exit 2; fi
ifdef LOCAL
	@bash scripts/local.sh recreate "$(SVC)"
else
	@if [ -f .env ]; then docker compose $(COMPOSE_ARGS) up -d --no-deps --force-recreate $(SVC); \
	else bash scripts/tools/ssh.sh exec make recreate SVC=$(SVC); fi
endif

build: ## пересобрать образ сервиса с build-context (напр. backup после правки crontab): make build SVC=backup
	@if [ -z "$(SVC)" ]; then echo "usage: make build SVC=<name>"; exit 2; fi
	@if [ -f .env ]; then docker compose $(COMPOSE_ARGS) build $(SVC); \
	else bash scripts/tools/ssh.sh exec make build SVC=$(SVC); fi

# Единственный канон бампа image-тега: тег живёт в .env как <SVC>_TAG
# (UPPER_SNAKE). Верб правит .env на VPS и пересоздаёт сервис —
# compose сам подтянет отсутствующий образ (pull policy=missing) — и ждёт
# healthy: образ, который не поднялся за 90 с, — отказ верба, а не «успех».
# Init-контейнер миграций сервиса (<svc>-migrate, образ <репо>-migrate релиза) нового тега
# идёт раньше, разовым запуском: его отказ — отказ верба, а сервис не тронут; при отказе
# зависимости up уже пересоздал бы сервис и оставил его не запущенным. Сервис выкатывается
# с зависимостями — недостающие (postgres и nats бэкенда) поднимаются.
# Отказ не оставляет среду на несостоявшемся теге: прежний тег возвращается
# в .env (иначе на нём падает следующий make deploy), и сервис поднимается на нём — без
# зависимостей: прежний migrate схему новее своей не знает и падает.
# Выкатку сайта завершает шаг allowlist ботов, как у make deploy: недостающие списки и те,
# что старше шести дней, по robots.txt нового образа, лишние снимаются. Без него первый
# релиз (профиль site и сразу bump) оставался бы без allowlist до расписания. Отказ
# источника верб не роняет.
bump: ## бамп image-тега через .env (<SVC>_TAG): миграции <svc>-migrate нового тега, recreate с зависимостями, ждёт healthy; отказ — возврат на прежний тег; site — и allowlist ботов: make bump SVC=backend TAG=v1.2.3
	@if [ -z "$(SVC)" ] || [ -z "$(TAG)" ]; then echo 'usage: make bump SVC=<name> TAG=<tag>'; exit 2; fi
	@if [ -f .env ]; then \
		var=$$(echo "$(SVC)" | tr '[:lower:]-' '[:upper:]_')_TAG; \
		old=$$(sed -n "s|^$$var=||p" .env | tail -n 1); \
		if grep -q "^$$var=" .env; then sed -i "s|^$$var=.*|$$var=$(TAG)|" .env; \
		elif grep -q "^# $$var=" .env; then sed -i "s|^# $$var=.*|$$var=$(TAG)|" .env; \
		else printf '%s=%s\n' "$$var" "$(TAG)" >> .env; fi; \
		echo "→ $$var=$(TAG) (.env)"; \
		compose="docker compose $(COMPOSE_ARGS)"; up="$$compose up -d --wait --wait-timeout 90"; \
		back() { [ -n "$$old" ] && [ "$$old" != "$(TAG)" ] && sed -i "s|^$$var=.*|$$var=$$old|" .env; }; \
		init="$(SVC)-migrate"; $$compose config --services | grep -qx "$$init" || init=""; \
		if [ -n "$$init" ]; then \
			echo "→ $$init:$(TAG) — миграции до замены $(SVC)"; \
			if ! $$compose run --rm "$$init"; then \
				if back; then echo "ERR: $$init:$(TAG) отказал (вывод выше: образ или миграция) — $(SVC) не тронут, $$var=$$old возвращён в .env; make migrate SVC=$(SVC) CMD=version (docs/reference/runbook.md)" >&2; \
				else echo "ERR: $$init:$(TAG) отказал (вывод выше); вернуться не на что — $$var=$(TAG) остался в .env" >&2; fi; \
				exit 1; \
			fi; \
		fi; \
		if $$up --force-recreate $(SVC); then \
			[ "$(SVC)" != site ] || { echo "→ allowlist ботов (CrowdSec)"; \
				docker exec crowdsec sh /opt/edge/bots-allowlist.sh missing || \
				echo "WARN: allowlist ботов обновлён не полностью — make allowlist (docs/reference/runbook.md)"; }; \
			exit 0; \
		fi; \
		if back; then \
			echo "→ $$var=$$old (.env): $(SVC):$(TAG) не поднялся, возврат на прежний тег"; \
			if $$up --no-deps $(SVC); then echo "ERR: $(SVC):$(TAG) не поднялся — $$var=$$old возвращён в .env, сервис поднят на нём$${init:+ без $$init: схема — нового тега (docs/reference/runbook.md)}" >&2; \
			else echo "ERR: $(SVC):$(TAG) не поднялся, $(SVC):$$old тоже — $$var=$$old в .env; make ps, make logs SVC=$(SVC)" >&2; fi; \
		else \
			echo "ERR: $(SVC):$(TAG) не поднялся; вернуться не на что — $$var=$(TAG) остался в .env" >&2; \
		fi; \
		exit 1; \
	else bash scripts/tools/ssh.sh exec make bump SVC=$(SVC) TAG=$(TAG); fi

# Миграции сервиса — его init-контейнер <svc>-migrate разовым запуском: CMD — команда образа
# (у бэкенда — up, down и version), образ — тега <SVC>_TAG из .env, TAG= — другого релиза.
# Откат релиза с миграцией приложения — down образом откатываемого релиза, затем make bump на
# прежний тег; с миграцией кита — только выкаткой вперёд (docs/reference/runbook.md). У локальной
# установки образ — закреплённый в compose.local.yml, <SVC>_TAG её модель не читает: TAG= — отказ.
migrate: ## миграции init-контейнером <svc>-migrate разовым запуском: make migrate SVC=backend CMD=version|down|up [TAG=v1.2.3]
	@if [ -z "$(SVC)" ] || [ -z "$(CMD)" ]; then echo 'usage: make migrate SVC=<name> CMD=<up|down|version> [TAG=<tag>]'; exit 2; fi
ifdef LOCAL
	@bash scripts/local.sh migrate "$(SVC)" "$(CMD)" "$(TAG)"
else
	@if [ -f .env ]; then \
		var=$$(echo "$(SVC)" | tr '[:lower:]-' '[:upper:]_')_TAG; \
		docker compose $(COMPOSE_ARGS) config --services | grep -qx "$(SVC)-migrate" || \
			{ echo "ERR: в стеке нет init-контейнера $(SVC)-migrate — сервис без миграций или профиль не в COMPOSE_PROFILES" >&2; exit 2; }; \
		env $(if $(TAG),"$$var=$(TAG)") docker compose $(COMPOSE_ARGS) run --rm "$(SVC)-migrate" $(CMD); \
	else bash scripts/tools/ssh.sh exec make migrate SVC=$(SVC) CMD=$(CMD) $(if $(TAG),TAG=$(TAG)); fi
endif

backup: ## one-shot backup (на VPS; с workstation — через ssh)
	@if [ -f .env ]; then docker exec backup /usr/local/bin/backup-now; \
	else bash scripts/tools/ssh.sh exec make backup; fi

# Кого robots.txt сайта пускает, того CrowdSec не банит: сети ботов из
# configs/crowdsec/ai-bots.sources — в cscli allowlists. То же делают make deploy и
# make bump SVC=site (недостающие списки и те, что старше шести дней) и расписание edge
# раз в неделю.
allowlist: ## allowlist ботов в CrowdSec: сети вендоров по ai-bots.sources и robots.txt сайта (на VPS; с workstation — через ssh)
	@if [ -f .env ]; then docker exec crowdsec sh /opt/edge/bots-allowlist.sh; \
	else bash scripts/tools/ssh.sh exec make allowlist; fi

# Приёмка после деплоя — машиной. Сайт — по контракту сайта (infra-handoff.md в <org>/site), в
# профиле среды (прод или не-прод за замком): смоук edge и сайта, адрес, записи Host, методы,
# заголовки, лимит формы, UA-проба по ai-bots.sources, журнал, отказ WAF. Кабинет — по контракту
# его образа и канону хаба: запуск без привилегий, смоук кабинета, адрес, заголовки, один origin с
# API. .env не читает: адреса и среду берёт у запущенных контейнеров.
accept: ## приёмка сервиса после деплоя (на VPS; с workstation — через ssh): make accept SVC=site|frontend
	@if [ -z "$(SVC)" ]; then echo "usage: make accept SVC=site|frontend"; exit 2; fi
	@if [ -f .env ]; then bash scripts/tools/accept.sh $(SVC); \
	else bash scripts/tools/ssh.sh exec make accept SVC=$(SVC); fi

restore-pg: ## restore postgres из restic: make restore-pg SNAPSHOT=latest
	@if [ -z "$(SNAPSHOT)" ]; then echo "usage: make restore-pg SNAPSHOT=<id|latest>"; exit 2; fi
	@if [ -f .env ]; then bash scripts/restore-pg.sh "$(SNAPSHOT)"; \
	else bash scripts/tools/ssh.sh exec make restore-pg SNAPSHOT=$(SNAPSHOT); fi

##@ INTEL
# Оркестратор cockpit-сводки: локальный status.sh (git/планы/fragments, pure-local)
# + секция == Server == (серверный смоук). Server по тому же .env-sentinel, что OPS:
# есть .env (на VPS) → smoke-run.sh локально; нет → ssh.sh smoke на VPS (недоступен
# → SKIP). status.sh docker/SSH не трогает — композит здесь. Финальный OK печатает таргет.
status: ## Сводка состояния репо + серверный смоук для smartdev (A= "--full")
	@bash scripts/tools/status.sh $(A)
	@printf '\n== Server ==\n'
	@if [ -n "$(LOCAL)" ]; then echo "  SKIP (локальная установка: её состояние — make ps и make doctor)"; \
	elif [ -f .env ]; then bash scripts/tools/smoke-run.sh; \
	elif [ -f .env.local ]; then bash scripts/tools/ssh.sh smoke 2>/dev/null || echo "  SKIP (VPS недоступен — проверь .env.local / сеть)"; \
	else echo "  SKIP (нет .env.local — connection не задан, серверный смоук пропущен)"; fi
	@echo; echo "OK"

search: ## Поиск по compose/configs/scripts/docs: make search Q=pattern [P=path]
	@if [ -z "$(Q)" ]; then echo "usage: make search Q=<pattern> [P=<path>]"; exit 2; fi
	@bash scripts/tools/search.sh "$(Q)" $(P)

##@ PROVISION
new-env: ## Bootstrap .env на чистом VPS (interactive; либо PROJECT_NAME=.. ENV=.. make new-env)
	@bash scripts/new-env.sh

##@ SETUP
setup: ## git-хуки (commit-msg, pre-commit, pre-push) + dev-deps (PyYAML для frontmatter-проверки)
	bash scripts/setup.sh

##@ META
plan-check: ## Формат планов .claude/plans/ (A=<файл> — один файл, A=--summary — сводка)
	@bash scripts/tools/validate-plan.sh $(A)

project-check: ## Валидатор инфра-слоя docs/project/ (stack + паспорта сервисов; A=<path> override)
	@bash scripts/tools/validate-project-doc.sh $(A)

bots-sources: ## Источники allowlist ботов: печать реестра соседа <org>/site → configs/crowdsec/ai-bots.sources (SITE_REPO_PATH=)
	@bash scripts/tools/bots-sources.sh

template-update: ## Обновление обвязки форка из шаблона (.template/paths): make template-update [TO=vX.Y.Z] [FROM=<sha>] [PATHS='<пути>|-'] [A=--status|--remote]
	@bash scripts/tools/template-update.sh $(A) $(if $(TO),TO=$(TO)) $(if $(FROM),FROM=$(FROM)) $(if $(PATHS),PATHS="$(PATHS)")
