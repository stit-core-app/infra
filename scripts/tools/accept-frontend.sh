#!/usr/bin/env bash
# Приёмка кабинета после выкатки — машиной, на VPS: make accept SVC=frontend. Проверки — по контракту образа
# кабинета (docs/reference/deployment.md в <org>/frontend) и канону хаба: один origin, заголовки — один список
# (образ ставит CSP, остальное — edge). .env не читает: адрес кабинета берёт у запущенного контейнера (правило
# роутера frontend), адрес API для остальных потребителей — у контейнера backend.
#   - сервис и запуск — healthy по HEALTHCHECK образа; корень только для чтения, /tmp — tmpfs, capabilities
#     сняты, новых привилегий нет, процессы не от root, порт наружу не опубликован;
#   - смоук кабинета (smoke.d/90-frontend.sh) — без ATTENTION;
#   - адрес — /, глубокая ссылка — 200 HTML, ассета нет — 404, POST и TRACE — не 200, http → https одним
#     редиректом, чужой Host до кабинета не доходит;
#   - заголовки — четыре заголовка edge по одному разу, CSP образа с frame-ancestors 'none' и
#     connect-src 'self', X-Frame-Options и X-XSS-Protection не ставит никто; ассет из index.html — сжатым
#     и с годовым кешем образа;
#   - один origin — /api и /api/… отвечает бэкенд, с теми же заголовками edge, Cache-Control — как у того же
#     бэкенда на api.<домен>; изменяющий запрос с cookie сессии и Origin кабинета бэкенд пропускает, с чужим
#     Origin — 403 ORIGIN_NOT_ALLOWED; CORS с credentials нет.
# Пробы API — без учётных данных, на несуществующий путь: данных не меняют; проба с чужим Origin оставляет у
# бэкенда строку WARN и единицу в http_origin_rejections_total.
# Код: 0 — всё зелёное, иначе — ✗ в выводе или «принимать нечего».
set -uo pipefail
cd "$(dirname "$0")/../.."

# Имя cookie сессии бэкенда (контракт API): с ней изменяющий запрос проходит проверку Origin.
SESSION_COOKIE=access_token
PROBE=/api/make-accept-probe

[ "$(docker inspect -f '{{.State.Running}}' frontend 2>/dev/null)" = true ] ||
  { echo "контейнер frontend не запущен — make bump SVC=frontend TAG=<тег> (docs/reference/ecosystem.md)" >&2; exit 2; }
host_of() { # <контейнер> <роутер> → хост правила роутера
  docker inspect -f "{{index .Config.Labels \"traefik.http.routers.$2.rule\"}}" "$1" 2>/dev/null |
    sed -nE 's/.*Host\(`([^`]+)`\).*/\1/p'
}
host=$(host_of frontend frontend); api=$(host_of backend backend)
[ -n "$host" ] || { echo "у роутера frontend нет Host — принимать нечего (compose/frontend.yml)" >&2; exit 2; }
U=https://$host

fails=0
check() { # <имя> <факт> <ERE ожидания>
  if printf '%s' "$2" | grep -qE "$3"; then echo "  ✓ $1: $2"; else echo "  ✗ $1: $2 (ждали: $3)"; fails=$((fails + 1)); fi
}
say() { printf '\n== %s ==\n' "$1"; }
# Запросы к edge этого хоста: имена кабинета и API — на 127.0.0.1, путь — как записан.
c() {
  curl -sk --max-time 10 --path-as-is --resolve "$host:443:127.0.0.1" --resolve "$host:80:127.0.0.1" \
    ${api:+--resolve "$api:443:127.0.0.1"} "$@" 2>/dev/null
}
code() { c -o /dev/null -w '%{http_code}' "$@"; }
ctype() { c -o /dev/null -w '%{http_code} %{content_type}' "$@"; }
hop() { c -o /dev/null -w '%{http_code} %{redirect_url}' "$@"; }
hdrs() { c -o /dev/null -D - "$@" | tr -d '\r'; }
count() { grep -ci "^$2:" <<<"$1"; }
edge4() { # заголовки edge: «со значением канона / всего строк»
  printf '%s/%s' "$(grep -ciE '^(strict-transport-security: max-age=31536000; includeSubDomains|x-content-type-options: nosniff|referrer-policy: strict-origin-when-cross-origin|permissions-policy: camera=\(\), microphone=\(\), geolocation=\(\))$' <<<"$1")" \
    "$(grep -ciE '^(strict-transport-security|x-content-type-options|referrer-policy|permissions-policy):' <<<"$1")"
}

api_url=${api:+https://$api}
echo "приёмка frontend: $U; API для остальных потребителей — ${api_url:-нет контейнера backend}"
# Пересозданный контейнер edge видит не сразу: Traefik перечитывает контейнеры раз в 2 с, до того адрес
# отвечает 500 — приёмка ждёт ответа главной до 10 с.
for _ in 1 2 3 4 5 6 7 8 9 10; do [ "$(code "$U/")" = 200 ] && break; sleep 1; done

say "сервис и запуск"
check "frontend healthy" "$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}нет пробы{{end}}' frontend)" '^healthy$'
check "корень только для чтения" "$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' frontend)" '^true$'
check "/tmp — tmpfs" "$(docker inspect -f '{{range $k, $v := .HostConfig.Tmpfs}}{{$k}} {{end}}' frontend)" '(^| )/tmp( |$)'
check "capabilities сняты" "$(docker inspect -f '{{.HostConfig.CapDrop}}' frontend)" '^\[ALL\]$'
check "без новых привилегий" "$(docker inspect -f '{{.HostConfig.SecurityOpt}}' frontend)" 'no-new-privileges'
check "процессы кабинета не от root" "$(docker top frontend -eo pid,uid 2>/dev/null | awk 'NR > 1 { n++; if ($2 == 0) r++ } END { printf "%d из %d с uid 0", r, n }')" '^0 из [1-9][0-9]* с uid 0$'
check "порт наружу не опубликован" "[$(docker port frontend)]" '^\[\]$'
check "тихих ошибок и предупреждений в логе кабинета" "$(docker logs frontend 2>&1 | grep -v 'make-accept' | grep -ciE '\[(emerg|alert|crit|error|warn)\]')" '^0$'

say "смоук кабинета"
out=$(bash scripts/tools/smoke.d/90-frontend.sh 2>&1)
grep -v '^ATTENTION' <<<"$out" | sed 's/^/    /'
while IFS= read -r a; do [ -z "$a" ] || { echo "  ✗ $a"; fails=$((fails + 1)); }; done <<<"$(grep '^ATTENTION' <<<"$out")"

say "адрес"
check "/ — 200 HTML" "$(ctype "$U/")" '^200 text/html'
check "глубокая ссылка — 200 HTML" "$(ctype "$U/make-accept/deep/link")" '^200 text/html'
check "ассет, которого нет, — 404" "$(code "$U/assets/make-accept-net-takogo.js")" '^404$'
check "POST / и TRACE / — не 200" "$(code -X POST "$U/") $(code -X TRACE "$U/")" '^[45][0-9][0-9] [45][0-9][0-9]$'
check "http:// — один редирект на https" "$(hop "http://$host/") / $(c -L -o /dev/null -w '%{num_redirects}' "http://$host/") хоп" "^30[18] $U/ / 1 хоп\$"
h=$(hdrs --http1.1 -H 'Host: make-accept.invalid' "$U/")
check "чужой Host — 404 edge, до кабинета не доходит" "$(head -n 1 <<<"$h" | grep -oE '[0-9]{3}' | head -n 1), CSP: $(count "$h" content-security-policy)" '^404, CSP: 0$'

say "заголовки"
h=$(hdrs -H 'Accept-Encoding: gzip, br' "$U/")
check "/ — четыре заголовка edge по одному разу" "$(edge4 "$h")" '^4/4$'
check "/ — CSP образа: одна, frame-ancestors 'none' и connect-src 'self'" "$(count "$h" content-security-policy): $(grep -i '^content-security-policy:' <<<"$h" | grep -oE "frame-ancestors 'none'|connect-src 'self'" | sort -u | paste -sd, -)" "^1: connect-src 'self',frame-ancestors 'none'\$"
check "X-Frame-Options и X-XSS-Protection не ставит никто" "$(grep -ciE '^(x-frame-options|x-xss-protection):' <<<"$h")" '^0$'
asset=$(c "$U/" | grep -oE '(src|href)="/assets/[^"]+\.(js|css)"' | head -n 1 | sed -E 's/^[a-z]+="//; s/"$//')
ha=$(hdrs -H 'Accept-Encoding: gzip, br' "$U${asset:-/assets/}")
cc=$(grep -i '^cache-control:' <<<"$ha" | cut -d' ' -f2- | paste -sd, -)
check "ассет из index.html (${asset:-нет}) — сжатым и с годовым кешем образа" "$(grep -i '^content-encoding:' <<<"$ha" | cut -d' ' -f2) | год: $(grep -c 'max-age=31536000' <<<"$cc"), immutable: $(grep -c 'immutable' <<<"$cc")" '^(gzip|br) \| год: 1, immutable: 1$'

say "один origin: API кабинета — /api его адреса"
check "$PROBE — бэкенд" "$(ctype "$U$PROBE")" '^[0-9]{3} application/(problem\+)?json'
check "/api без хвоста — бэкенд" "$(ctype "$U/api")" '^[0-9]{3} application/(problem\+)?json'
ha=$(hdrs "$U$PROBE")
check "/api — четыре заголовка edge по одному разу" "$(edge4 "$ha")" '^4/4$'
if [ -n "$api" ]; then
  check "$PROBE на https://$api — тот же бэкенд" "$(ctype "https://$api$PROBE")" '^[0-9]{3} application/(problem\+)?json'
  check "/api — Cache-Control бэкенда, как на https://$api" "[$(grep -i '^cache-control:' <<<"$ha" | cut -d' ' -f2-)] [$(hdrs "https://$api$PROBE" | grep -i '^cache-control:' | cut -d' ' -f2-)]" '^\[([^]]*)\] \[\1\]$'
fi
p=$(code -X POST -H "Origin: $U" -H "Cookie: $SESSION_COOKIE=make-accept" "$U$PROBE")
check "изменяющий запрос с cookie сессии и Origin кабинета — бэкенд пропускает" "$p — $([ "$p" = 403 ] && echo отвергнут || echo пропущен)" 'пропущен$'
r=$(c -w ' %{http_code}' -X POST -H 'Origin: https://make-accept.invalid' -H "Cookie: $SESSION_COOKIE=make-accept" "$U$PROBE" | tr -d '\n')
check "с чужим Origin — 403 ORIGIN_NOT_ALLOWED" "$(grep -oE 'ORIGIN_NOT_ALLOWED|[0-9]{3}$' <<<"$r" | paste -sd' ' -)" '^ORIGIN_NOT_ALLOWED 403$'
check "CORS с credentials нет" "$(count "$(hdrs -H "Origin: $U" "$U$PROBE")" access-control-allow-credentials)" '^0$'

echo
if [ "$fails" -gt 0 ]; then echo "приёмка frontend: не прошло — $fails"; exit 1; fi
echo "приёмка frontend: всё зелёное"
