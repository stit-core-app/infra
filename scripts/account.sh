#!/usr/bin/env bash
# Учётная запись приложения на сервере — make password на VPS, человек в терминале: логин, имя и пароль
# (скрытым вводом, дважды), затем разовый backend-seed-admin тега бэкенда (compose/backend.yml). Первый
# запуск заводит учётную запись, повтор с тем же логином задаёт пароль заново и закрывает все входы, с
# другим логином — отказ. Логин и пароль — только в окружении разовой команды: в .env, аргументах и файлах
# их нет. С рабочей станции тот же make password идёт сюда через ssh -t (scripts/tools/ssh.sh tty).
#
# Учётную запись заводят там, где бэкенд: HOST_ROLE all или edge, профиль backend и тег BACKEND_TAG.
set -euo pipefail
cd "$(dirname "$0")/.."

MIN_PASSWORD=8

die() { printf 'ERR: %s\n' "$*" >&2; exit 1; }

# Значение ключа — последняя строка KEY=… без обрамляющих кавычек (как в scripts/local.sh).
val() { sed -n "s/^$1=//p" .env | tail -n 1 | sed -e "s/^'\(.*\)'\$/\1/" -e 's/^"\(.*\)"$/\1/'; }

# ask <переменная> <вопрос> [умолчание]
ask() {
  local answer=""
  IFS= read -r -p "$2${3:+ [$3]}: " answer || die "ввод закрыт"
  printf -v "$1" '%s' "${answer:-${3:-}}"
}

[ -f .env ] || die "нет .env: учётную запись заводят на сервере, в папке стека, или с рабочей станции — make password."
[ "$(val ENV)" != local ] ||
  die "это локальная установка: новый пароль — make password, первую учётную запись заводит make up."
role=$(val HOST_ROLE)
case ${role:-all} in
  all | edge) ;;
  *) die "HOST_ROLE=$role: бэкенда на этом сервере нет — учётную запись заводят на сервере приложения (all или edge)." ;;
esac
case ",$(val COMPOSE_PROFILES)," in
  *,backend,*) ;;
  *) die "профиля backend нет в COMPOSE_PROFILES: сначала бэкенд — его секция в .env и make bump SVC=backend TAG=…" ;;
esac
[ -n "$(val BACKEND_TAG)" ] || die "в .env нет BACKEND_TAG: сначала make bump SVC=backend TAG=…"
[ -t 0 ] || die "логин и пароль вводит человек в терминале: make password на сервере или с рабочей станции."

echo "Учётная запись приложения. Пароль не записывается: забыли — снова make password с тем же логином."
while :; do
  ask email "Логин (почта)"
  case $email in
    *[[:space:]]*) ;;
    ?*@?*) break ;;
  esac
  echo "Нужен адрес почты, например name@example.com."
done
name=""
while [ -z "$name" ]; do ask name "Имя (подпись правок)"; done
while :; do
  IFS= read -r -s -p "Пароль (от $MIN_PASSWORD символов): " password || die "ввод закрыт"
  echo
  if [ "${#password}" -lt "$MIN_PASSWORD" ]; then echo "Короче $MIN_PASSWORD символов."; continue; fi
  IFS= read -r -s -p "Пароль ещё раз: " again || die "ввод закрыт"
  echo
  [ "$password" != "$again" ] || break
  echo "Пароли не совпали."
done

files="-f docker-compose.yml"
for f in compose/*.yml; do files="$files -f $f"; done
# shellcheck disable=SC2086
(SEED_ADMIN_EMAIL=$email SEED_ADMIN_PASSWORD=$password SEED_ADMIN_NAME=$name
 export SEED_ADMIN_EMAIL SEED_ADMIN_PASSWORD SEED_ADMIN_NAME
 exec docker compose --env-file .env $files --profile seed-admin run --rm --no-deps -T backend-seed-admin) ||
  die "учётная запись не заведена (причина — выше). Учётная запись у приложения одна: если она уже есть, логин — тот же, с другим бэкенд откажет."
echo "Готово: учётная запись $email; все прежние входы закрыты. Агент входит снова — make agent-login на рабочей станции."
