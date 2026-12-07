---
name: upgrade
description: "Обновить обвязку форка <org>/infra из шаблона project-infra-template-compose через make template-update (.template/version и .template/paths, теги шаблона в refs/template/v*). Используй, когда просят подтянуть улучшения шаблона, когда make status (== Template ==) или make template-update A=--remote показал новый тег шаблона, или у старого форка ещё нет .template/version."
---

# Skill: upgrade

Обновления из шаблона `project-infra-template-compose` приходят в форк `<org>/infra` через
трёхстороннее слияние путей обвязки (`.template/paths`) от текущей версии форка
(`.template/version`) до нового тега шаблона (`refs/template/vX.Y.Z`) командой `make template-update`.

Проектная конфигурация форка (`compose/`, `configs/`, `containers/`, `ansible/`, `docker-compose.yml`,
`docs/project/` кроме `README.md` и `_templates`, `CLAUDE.md`, `README.md`, `.env.example`,
`.claude/plans/`) и одноразовые скиллы онбординга (`init-project`, `de-template`) в `.template/paths`
не входят и при обновлении не затираются и не воскрешаются. Важные фиксы безопасности и платформы в
проектных файлах автор шаблона перечисляет в разделах `Безопасность:` и `Платформа:` аннотации тега —
форк осознанно забирает их тем же переносом через `PATHS='<пути>'` либо отклоняет (`PATHS=-`) с
фиксацией причины в теле коммита.

## Когда применять

- Запрос оператора или шаг программы хаба: «подтяни обвязку шаблона инфры».
- `make status` (`== Template ==`) или `make template-update A=--remote` показывает более свежий тег шаблона.
- Старый форк без `.template/version` переводится на версионируемую обвязку.

Перенос затрагивает `Makefile`, `scripts/` и `.claude/settings.json` — запускай по прямой просьбе
оператора или шагу утверждённого плана.

## Когда НЕ применять

- В каноническом репозитории `stit-core/project-infra-template-compose` (`== Template ==` пишет
  «канон шаблона»): движок `template-update.sh` откажется запускать перенос на каноне.

## Порядок обновления

1. **Проверить remote `template`** (без авто-фетча тегов в `refs/tags/` и с закрытым push):
   ```bash
   git remote get-url template >/dev/null 2>&1 || \
     git remote add --no-tags template git@git.stit.tech:stit-core/project-infra-template-compose.git
   git remote set-url --push template no_push
   ```
2. **Посмотреть доступные теги и аннотации** (рабочее дерево не меняется, теги шаблона фетчатся в `refs/template/v*`):
   ```bash
   make template-update
   ```
3. **Решить судьбу пунктов `Безопасность` и `Платформа`** всех тегов до целевого `TO`:
   - нужные пути стека передай в `PATHS='compose/crowdsec.yml configs/traefik/dynamic/middlewares.yml.tpl'`
     (принимаются файлы, каталоги и `:(exclude)<путь>`);
   - если проектные пути трогать не нужно — передай `PATHS=-` (без явного решения при наличии таких
     разделов в аннотациях движок остановится).
4. **Выполнить перенос на чистом дереве:**
   ```bash
   make template-update TO=vX.Y.Z PATHS=-
   ```
   Первый перенос идёт от коммита шаблона, из которого создан форк (по дереву первого коммита форка),
   последующие — от `.template/version`. Изменения кладутся в индекс (`git diff --cached`),
   `.template/version` сдвигается на `TO`:
   - **конфликты (`UU`, `AA` в `git status`)** — сведи правки шаблона и форка вручную и выполни `git add`;
   - **«нет в форке — пропущены»** — файлы, удалённые в форке; если файл нужен, достань через
     `git show refs/template/vX.Y.Z:<путь>`;
   - **«шаблон удалил, форк менял»** — удали через `git rm` или оставь как проектный файл.
5. **Обновить хуки и прогнать полный гейт (дотошная самопроверка):**
   ```bash
   make setup
   make check
   ```
   Убедись, что не появилось битых симлинков в `.agents/`, не нарушены `mem_limit` и `edge defaults`,
   а ручные шаги из разделов `Breaking:` и `Как обновиться:` аннотаций тегов выполнены.
6. **Закоммитить результат:**
   `chore(template): обвязка vX.Y.Z` — в теле перечисли ручные правки и решение по каждому пункту
   `Безопасность` / `Платформа` (`перенесено: …` или `отклонено: … — причина`).

Чтобы отменить незакоммиченный перенос, выполни `git restore --source=HEAD --staged --worktree -- .`
(`git reset --hard` и `git clean -f` заблокированы в `settings.json`).

## Первый перенос в старый форк без `.template/`

Если форк создан до появления `.template/version` и `scripts/tools/template-update.sh`:

```bash
git remote get-url template >/dev/null 2>&1 || \
  git remote add --no-tags template git@git.stit.tech:stit-core/project-infra-template-compose.git
git remote set-url --push template no_push
git fetch --no-tags template 'refs/tags/v*:refs/template/v*'
bash <(git show refs/template/vX.Y.Z:scripts/tools/template-update.sh) TO=vX.Y.Z PATHS=-
```

Если первый коммит форка уже содержал ручные правки поверх шаблона и база по дереву не нашлась,
передай коммит шаблона явно: `FROM=<sha>`.

## Anti-patterns

- `git fetch template --tags` или добавление `template` без `--no-tags` — теги шаблона `v*` смешаются с тегами форка.
- Ручное копирование файлов шаблона поверх форка вместо трёхстороннего `make template-update`.
- Коммит с неразрешёнными маркерами конфликта, битыми симлинками `.agents/` или без зелёного `make check`.
