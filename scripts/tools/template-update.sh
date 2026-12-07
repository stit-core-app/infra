#!/usr/bin/env bash
# scripts/tools/template-update.sh — обвязка шаблона в форк (скилл /upgrade): изменения путей шаблона
# (.template/paths) от версии форка (.template/version) до тега шаблона — трёхсторонним слиянием git.
#
#   make template-update                      версия форка, новые теги шаблона и их аннотации
#   make template-update TO=vX.Y.Z            перенести изменения до тега TO
#   make template-update TO=… FROM=<коммит>   база переноса — этот коммит шаблона
#   make template-update TO=… PATHS='<пути>'  тем же переносом — и проектные пути стека (каталог, файл или
#                                             :(exclude)<путь>): разделы «Безопасность» и «Платформа» аннотаций
#   make template-update TO=… PATHS=-         проектные пути не брать: аннотации интервала с этими разделами без
#                                             PATHS — отказ (после переноса движок их уже не возьмёт)
#   template-update.sh --status               строка версии обвязки для make status (без сети)
#   template-update.sh --remote               теги remote template (git ls-remote, без записи): exit 0 — новее
#                                             версии форка нет, 1 — есть или remote нет, 2 — не ответил
#   template-update.sh --annotation <тег>     проверка формы аннотации тега шаблона перед выпуском
#
# Теги шаблона — vX.Y.Z, а в форке vX.Y.Z могут использоваться под релизы проекта: перенос кладёт теги шаблона
# в изолированное пространство ссылок refs/template/v*, их не уносит git push --tags форка и они не конфликтуют
# с проектными тегами. Теги берутся из remote `template` (git remote add --no-tags template <url шаблона>,
# git remote set-url --push template no_push). Первый перенос форка идёт от коммита шаблона, из которого он
# создан (по дереву первого коммита форка), следующие — от .template/version. Конфликты остаются в индексе
# (git status — UU, AA); файл или симлинк, которого в форке нет, и удалённый шаблоном файл, который форк менял,
# не трогаются и перечисляются явно.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

fail() { echo "FAIL: $*" >&2; exit 1; }
version() { cat .template/version 2>/dev/null || true; }
latest() { git for-each-ref --sort=-v:refname --count=1 --format='%(refname:strip=2)' 'refs/template/v*'; }
# newer A B — тег B новее тега A.
newer() { [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$2" ]; }
# canon — это канонический репозиторий самого шаблона (по remote.origin.url).
canon() {
  local url
  url=$(git config --get remote.origin.url 2>/dev/null | tr '[:upper:]' '[:lower:]' || true)
  [[ "$url" =~ [:/]stit-core/project-infra-template-compose(\.git)?/?$ ]]
}
# glob P — экранирование спецсимволов пути для --exclude git apply.
glob() { sed 's/[][*?]/[&]/g' <<<"$1"; }
# Разделы аннотации тега шаблона; пункты проектных файлов вне .template/paths — в двух из них.
sections='Breaking|Гейт|Безопасность|Обвязка|Платформа|Как обновиться'
fork='Безопасность|Платформа'
# message REF — аннотация тега без PGP/SSH-подписи.
message() {
  local all sig
  all=$(git for-each-ref --format='%(contents)' "$1")
  sig=$(git for-each-ref --format='%(contents:signature)' "$1")
  printf '%s\n' "${all%"$sig"}"
}

if [ "${1:-}" = "--annotation" ]; then
  obj=$(git rev-parse -q --verify "${2:-}^{tag}" 2>/dev/null) || fail "${2:-} — не аннотированный тег"
  ref=$(git for-each-ref --count=1 --points-at="$obj" --format='%(refname)' refs/tags/)
  [ -n "$ref" ] || fail "${2:-} — тега нет в refs/tags"
  bad=$(message "$ref" | awk -v s="$sections" '
    function bad(why) { print "  " NR ": " $0 " — " why }
    NR == 1 { next }
    /^[ \t]*$/ { open = 0; next }
    $0 ~ ("^(" s "):[ \t]*$") { open = 1; started = 1; section = 1; next }
    !open {
      open = 1; section = started; started = 1
      if (section) { bad("абзац не со строки раздела"); next }
      if (/^([ \t]|- |[0-9]+\. )/) { bad("вступление не с прозы"); next }
    }
    /^([ \t]|- )/ {
      name = $0; sub(/^[ \t]*(- )?[#*_ \t]*/, "", name); sub(/[#*_ \t]*((:|;|\.|：)[#*_ \t]*)?\r?$/, "", name)
      if (name ~ ("^(" s ")$")) { bad("имя раздела с отступом или маркером"); next }
    }
    /^([ \t]|- |[0-9]+\. )/ { next }
    section { bad("в разделе — не пункт, не шаг и не продолжение с отступом"); next }
    { line = $0; sub(/[ \t]+$/, "", line) }
    line ~ ("^[#*_ \t]*(" s ")[#*_ \t]*(:|;|\\.|：|$)") || (line ~ /(:|：)$/ && split(line, w) <= 3) {
      bad("похоже на заголовок раздела")
    }')
  [ -n "$bad" ] || exit 0
  echo "аннотация не в том виде, который читает перенос, — пункты раздела он не увидит:"
  echo "$bad"
  echo "образец (docs/contributing.md): строка тега, вступление прозой, дальше абзацы разделов —"
  echo "  ${sections//|/: · }:"
  exit 1
fi

if [ "${1:-}" = "--status" ]; then
  v=$(version) l=$(latest)
  if [ -z "$v" ]; then
    echo "версии обвязки нет (.template/version) — скилл /upgrade"
  elif canon; then
    if git rev-parse -q --verify "refs/tags/$v" >/dev/null; then
      echo "$v +$(git rev-list --count "refs/tags/$v..HEAD") — канон шаблона"
    else
      echo "$v — канон шаблона, тега $v ещё нет"
    fi
  elif [ -n "$l" ] && newer "$v" "$l"; then
    echo "$v · в шаблоне новее: $l → make template-update (скилл /upgrade)"
  elif [ -n "$l" ]; then
    echo "$v · новее известных тегов шаблона нет (проверить remote — make template-update A=--remote)"
  else
    echo "$v · тегов шаблона локально нет (проверить remote — make template-update A=--remote)"
  fi
  exit 0
fi

if [ "${1:-}" = "--remote" ]; then
  v=$(version)
  if [ -n "$v" ] && canon; then
    echo "$v — канон шаблона"
    exit 0
  fi
  git remote get-url template >/dev/null 2>&1 || {
    echo "remote template не заведён — git remote add --no-tags template <url шаблона>"
    exit 1
  }
  deadline=()
  ! command -v timeout >/dev/null || deadline=(timeout 30)
  ssh_cmd=${GIT_SSH_COMMAND:-$(git config core.sshCommand || echo ssh)}
  tags=$(GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="$ssh_cmd -o BatchMode=yes -o ConnectTimeout=10" \
    "${deadline[@]}" git ls-remote --tags --refs template 'refs/tags/v*' 2>/dev/null) || {
    echo "remote template не ответил — теги шаблона не проверены"
    exit 2
  }
  l=$(sed -n 's#.*refs/tags/##p' <<<"$tags" | sort -V | tail -1)
  if [ -n "$l" ] && { [ -z "$v" ] || newer "$v" "$l"; }; then
    echo "${v:-версии обвязки нет} · в шаблоне новее: $l → make template-update"
    exit 1
  fi
  echo "${v:-—} · новее тегов шаблона нет"
  exit 0
fi

TO="" FROM="" PATHS=""
for arg; do
  case $arg in
    TO=*) TO=${arg#TO=} ;;
    FROM=*) FROM=${arg#FROM=} ;;
    PATHS=*) PATHS=${arg#PATHS=} ;;
    --) ;;
    *) fail "$arg — не TO=, FROM=, PATHS=, --status, --remote или --annotation" ;;
  esac
done

canon && fail "это канонический репозиторий шаблона — перенос запускается только в форке"
v=$(version)
git remote get-url template >/dev/null 2>&1 ||
  fail "нет remote template — git remote add --no-tags template <url шаблона>"
git fetch -q --no-tags template 'refs/tags/v*:refs/template/v*'
[ -z "$TO" ] || { [[ $TO =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] && git rev-parse -q --verify "refs/template/$TO" >/dev/null; } ||
  fail "TO=$TO — не тег шаблона vX.Y.Z (список — make template-update)"
[ -z "$TO" ] || [ -z "$v" ] || newer "$v" "$TO" ||
  fail "TO=$TO не новее версии форка $v — укажи более свежий тег (список — make template-update)"

# До первого переноса база — коммит шаблона с деревом первого коммита форка.
root=$(git rev-list --max-parents=0 HEAD | tail -1)
tag=${TO:-$(latest)}
based=""
if [ -z "$FROM" ] && [ -n "$tag" ] && [ "$(git show "$root:.template/version" 2>/dev/null || true)" = "$v" ]; then
  FROM=$(git log --format='%H %T' "refs/template/$tag" | awk -v t="$(git rev-parse "$root^{tree}")" '$2 == t && !n++ { print $1 }')
  [ -z "$FROM" ] || [ "$FROM" != "$(git rev-parse -q --verify "refs/template/$v^{commit}" || true)" ] || FROM=$v
  if [ -z "$FROM" ] && [ -n "$v" ]; then
    if [ "$tag" = "$v" ]; then
      based="база переноса: $v — коммита шаблона с деревом первого коммита форка в истории $v нет (форк создан после тега или правлен до первого коммита); другая база — FROM=<коммит шаблона>"
    else
      based="база переноса: $v — коммита шаблона с деревом первого коммита форка нет (правлен до первого коммита): сверь итог, другая база — FROM=<коммит шаблона>"
    fi
  fi
fi
FROM=${FROM:-$v}
[ -n "$FROM" ] || fail "базы нет: ни .template/version, ни коммита шаблона с деревом первого коммита форка — передай FROM=<коммит шаблона>"

from=$FROM
if [[ $FROM =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  from=refs/template/$FROM
  git rev-parse -q --verify "$from" >/dev/null || fail "FROM=$FROM: тега шаблона $FROM нет в refs/template/"
fi
git rev-parse -q --verify "$from^{commit}" >/dev/null || fail "FROM=$FROM: такой ревизии нет"

if [ -z "$TO" ]; then
  echo "обвязка форка: ${v:-—}"
  [ -z "$based" ] || echo "$based"
  if [ "$FROM" != "$v" ]; then
    echo "база переноса: $FROM — коммит шаблона, из которого создан форк"
    echo "что из аннотаций ниже уже есть в форке — git log --oneline $FROM..refs/template/<тег>"
  fi
  last=""
  for t in $(git for-each-ref --sort=v:refname --no-merged "$from" --format='%(refname:strip=2)' 'refs/template/v*'); do
    [ -z "$v" ] || newer "$v" "$t" || continue
    echo
    message "refs/template/$t" | sed 's/^/  /'
    last=$t
  done
  [ -n "$last" ] || { echo "новее тегов шаблона нет"; exit 0; }
  echo "перенос: make template-update TO=<тег> PATHS='<пути>' (или PATHS=- — без проектных путей)"
  exit 0
fi

to=refs/template/$TO
! git merge-base --is-ancestor "$to" "$from" || fail "обвязка форка уже содержит $TO (база $FROM)"
[ -z "$(git status --porcelain)" ] || fail "рабочее дерево не чистое — закоммить или спрячь правки (git stash -u)"

items=$(for t in $(git for-each-ref --sort=v:refname --merged "$to" --no-merged "$from" --format='%(refname:strip=2)' 'refs/template/v*'); do
  message "refs/template/$t" | awk -v t="$t" -v f="$fork" '
    $0 ~ ("^(" f "):[ \t]*$") { on = 1; print "  " t " " $0; next }
    /^[ \t]*$/ || /^[^ \t-]/ { on = 0 }
    on { print "    " $0 }'
done)
if [ -z "$PATHS" ] && [ -n "$items" ]; then
  { echo "пункты стека вне .template/paths до $TO (аннотации тегов):"; echo "$items"; } >&2
  fail "реши их до переноса: PATHS='<пути>' — перенести вместе с обвязкой, PATHS=- — не брать (укажи причину в коммите)"
fi
[ "$PATHS" != - ] || PATHS=""

mapfile -t paths < <({ git show "$from:.template/paths" 2>/dev/null || true; git show "$to:.template/paths"; } |
  grep -vE '^[[:space:]]*(#|$)' | sort -u)
read -r -d '' -a extra <<<"$PATHS" || true
for p in "${extra[@]}"; do
  q=${p#:(exclude)}
  git cat-file -e "$to:$q" 2>/dev/null || git cat-file -e "$from:$q" 2>/dev/null ||
    fail "PATHS: $q — нет ни в $TO, ни в базе $FROM"
  [ "$q" = "$p" ] || continue
  while IFS= read -r x; do
    if [ "$q" = "$x" ] || [[ $q == "$x"/* ]]; then
      fail "PATHS: $q исключён правилом :(exclude)$x в .template/paths — возьми вручную через git show refs/template/$TO:<путь>"
    fi
  done < <(printf '%s\n' "${paths[@]}" | sed -n 's/^:(exclude)//p')
done
paths+=(${extra[@]+"${extra[@]}"})

absent=() kept=() excludes=()
while IFS= read -r -d '' st && IFS= read -r -d '' f; do
  if [ "$st" != A ] && [ ! -e "$f" ] && [ ! -L "$f" ]; then
    excludes+=("--exclude=$(glob "$f")")
    [ "$st" = D ] || absent+=("$f")
  elif [ "$st" = D ]; then
    cur_blob=$(git --literal-pathspecs ls-files -s -- "$f" | awk '{print $2}')
    if [ -n "$cur_blob" ] && [ "$cur_blob" != "$(git rev-parse "$from:$f")" ]; then
      excludes+=("--exclude=$(glob "$f")")
      kept+=("$f")
    fi
  fi
done < <(git diff -z --no-renames --name-status "$from" "$to" -- "${paths[@]}")

patch=$(git rev-parse --git-path template-update.patch)
git diff --binary --no-renames "$from" "$to" -- "${paths[@]}" >"$patch"
if [ -s "$patch" ] && ! out=$(git apply -3 ${excludes[@]+"${excludes[@]}"} "$patch" 2>&1) &&
   [ -z "$(git diff --name-only --diff-filter=U)" ]; then
  echo "$out" >&2
  rm -f "$patch"
  fail "git apply не перенёс изменения (вывод выше), дерево не тронуто"
fi
rm -f "$patch"

# Контроль отсутствия битых симлинков в .agents/ после переноса (например, если в форке был удалён скилл).
for link in .agents/rules/* .agents/skills/*; do
  if [ -L "$link" ] && [ ! -e "$link" ]; then
    git rm -qf --ignore-unmatch "$link" 2>/dev/null || rm -f "$link"
    absent+=("$link (снят симлинк на отсутствующий в форке путь)")
  fi
done

conflicts=$(git -c core.quotePath=false diff --name-only --diff-filter=U)
echo "обвязка: $FROM → $TO, файлов в индексе: $(git diff --cached --name-only | wc -l | tr -d ' ')"
[ -z "$based" ] || echo "$based"
[ ${#extra[@]} -eq 0 ] || echo "дополнительные пути (PATHS): ${extra[*]}"
[ -z "$items" ] || { echo "пункты стека до $TO — отрази в теле коммита (перенесено / отклонено):"; echo "$items"; }
[ -z "$conflicts" ] || { echo "конфликты — разреши и выполни git add:"; sed 's/^/  /' <<<"$conflicts"; }
[ ${#absent[@]} -eq 0 ] || { echo "нет в форке — пропущены:"; printf '  %s\n' "${absent[@]}"; }
[ ${#kept[@]} -eq 0 ] || { echo "шаблон удалил, форк менял — реши вручную:"; printf '  %s\n' "${kept[@]}"; }
echo "дальше: проверь шаги аннотаций до $TO, make setup, make check, коммит"
[ -z "$conflicts" ] && [ ${#kept[@]} -eq 0 ]
