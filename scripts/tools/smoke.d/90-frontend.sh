#!/usr/bin/env bash
# smoke.d/90-frontend.sh — кабинет (профиль frontend): контракт образа — docs/reference/deployment.md в
# <org>/frontend. Часть drop-in смоука (см. smoke-run.sh): бежит НА хосте, self exit 0; данных не меняет — пробы
# через edge оставляют строки в журнале доступа и в логе бэкенда; `ATTENTION:` в колонке 0. Проверяет:
#   - liveness — здоровье контейнера по HEALTHCHECK образа (GET /healthz);
#   - через edge — главная кабинета: 200 HTML с CSP образа (по ней видно, что ответил кабинет, а не другой
#     сервис или Traefik);
#   - API кабинета — /api его адреса отвечает бэкенд (application/problem+json), а изменяющий запрос с cookie
#     сессии и Origin кабинета бэкенд не отвергает (403 ORIGIN_NOT_ALLOWED — адрес кабинета не тот, что в
#     HTTP_CORS_ORIGINS). Проба — POST на несуществующий путь: бэкенд отвечает 404, данных не меняет.
# Адрес кабинета смоук берёт у запущенного контейнера — правило роутера frontend, — а не из .env.
set -o pipefail

# Имя cookie сессии бэкенда (контракт API): с ней изменяющий запрос проходит проверку Origin.
SESSION_COOKIE=access_token

echo "-- frontend --"

if ! command -v docker >/dev/null 2>&1 ||
   [ "$(docker inspect -f '{{.State.Running}}' frontend 2>/dev/null)" != true ]; then
  echo "  SKIP (контейнер frontend не запущен)"
  exit 0
fi

rule=$(docker inspect -f '{{index .Config.Labels "traefik.http.routers.frontend.rule"}}' frontend)
host=$(sed -nE 's/.*Host\(`([^`]+)`\).*/\1/p' <<<"$rule")
health=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}нет пробы{{end}}' frontend)

if [ "$health" = healthy ]; then
  printf "  %-12s %s\n" "liveness:" "ok (HEALTHCHECK образа: healthy)"
else
  printf "  %-12s %s\n" "liveness:" "HEALTHCHECK образа: $health"
  echo "ATTENTION: frontend не healthy ($health) — make logs SVC=frontend / triage"
fi

if [ -z "$host" ] || ! command -v curl >/dev/null 2>&1; then
  printf "  %-12s %s\n" "edge:" "SKIP (${host:+нет curl}${host:-у роутера frontend нет Host})"
  exit 0
fi
c() { curl -sk --max-time 10 --resolve "$host:443:127.0.0.1" "$@" 2>/dev/null; }
origin=https://$host

# Пересозданный контейнер edge видит не сразу: Traefik перечитывает контейнеры по событию docker
# раз в 2 с (providersThrottleDuration), до того адрес отвечает 500 — первая проба ждёт до 5 с.
for _ in 1 2 3 4 5; do
  h=$(c -o /dev/null -D - -w '\n%{http_code} %{content_type}' "$origin/" | tr -d '\r')
  read -r code ctype <<<"$(tail -n 1 <<<"$h")"
  [ "${code:-000}" = 200 ] && break
  sleep 1
done
csp=$(grep -ci '^content-security-policy:' <<<"$h")
printf "  %-12s %s\n" "edge /:" "${code:-000} ${ctype:-—}, CSP: $([ "$csp" -gt 0 ] && echo есть || echo нет); $origin"
if [ "${code:-000}" != 200 ] || [[ "$ctype" != text/html* ]] || [ "$csp" -eq 0 ]; then
  echo "ATTENTION: кабинет: / через edge — ${code:-000} ${ctype:-—}, CSP: $csp (ждали 200 HTML с CSP образа) — make accept SVC=frontend"
fi

api=$(c -o /dev/null -w '%{http_code} %{content_type}' "$origin/api/")
printf "  %-12s %s\n" "api:" "GET /api/ — $api"
case "$api" in
  *application/problem+json*|*application/json*) ;;
  *) echo "ATTENTION: кабинет: /api отвечает не бэкенд ($api) — роутер frontend-api, make ps (backend) / triage" ;;
esac

probe=$(c -o /dev/null -w '%{http_code}' -X POST -H "Origin: $origin" -H "Cookie: $SESSION_COOKIE=smoke" "$origin/api/")
printf "  %-12s %s\n" "origin:" "POST /api/ с cookie сессии и Origin кабинета — $probe"
[ "$probe" != 403 ] ||
  echo "ATTENTION: кабинет: бэкенд отвергает Origin $origin (403) — HTTP_CORS_ORIGINS бэкенда не адрес кабинета (make validate, cabinet origin)"

exit 0
