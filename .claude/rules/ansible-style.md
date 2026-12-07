---
name: ansible-style
description: "Инварианты ansible-bootstrap нового VPS — идемпотентность задач, одна зона ответственности на роль (base со стандартом памяти zram zstd, ssh-hardening, docker, stit-onboard), assert обязательных переменных, секреты вне плейбука, fail-fast до отключения паролей SSH и запрет ручного дрейфа мимо Git. Грузится при работе с ansible/."
paths:
  - "ansible/**"
---

# Стиль и инварианты Ansible

## Идемпотентность и отсутствие ручного дрейфа

Все задачи обязаны быть идемпотентными (повторный запуск на настроенном хосте не меняет состояние и
не ломает работающий стек). Установка пакетов — через `ansible.builtin.apt`, запись файлов — через
`copy`/`template` с явными правами и проверкой содержимого. Системные настройки VPS живут в ролях
`ansible/`, а не правятся руками по SSH мимо репозитория.

## Границы ролей

| Роль | Зона ответственности (`tags`) |
|---|---|
| `base` (`base`) | SSH-ключ оператора, базовые утилиты (`jq`, `gettext-base`, `chrony`, `make`), сжатый swap **`zram` (`zstd`)** через `zram-tools` (с резервным `/swapfile`, если ядро виртуализации без модуля `zram`), лимиты `journald`, тюнинг `sysctl` |
| `ssh-hardening` (`ssh`) | отключение входа по паролю, root только по ключу, защита `:22` (`fail2ban`) |
| `docker` (`docker`) | Docker Engine ≥ 25 + `docker-compose-plugin`, ротация логов контейнеров в `daemon.json` |
| `stit-onboard` (`onboard`) | каталог `/opt/<project>-infra`, генерация ed25519 deploy-key (печать `.pub`), клон `<org>/infra` и установка git-хуков |

Правило: одна зона ответственности = одна роль. Настройки демона Docker не кладутся в `base`,
сетевые лимиты ОС — не в `stit-onboard`.

## Обязательные переменные и fail-fast защита

- **`pre_tasks` в `bootstrap.yml`** проверяет `ansible.builtin.assert` на `project_name` и
  `project_repo_url` до старта ролей, чтобы плейбук не останавливался на полпути с пустыми путями.
- **`ssh-hardening` обязана проверить `/root/.ssh/authorized_keys`** (`exists` и `size > 0`) **до**
  отключения парольной аутентификации — иначе оператор потеряет доступ к серверу. Аналогично любая
  настройка межсетевого экрана не закрывает порт SSH без подтверждения рабочего доступа.
- **Секреты приложения в Ansible не хранятся:** плейбук готовит только ОС, Docker и клон репозитория,
  а `.env` создаётся на VPS через `make new-env` и заполняется оператором по `.env.example`.
- **Единый путь на хосте:** рабочая копия всегда размещается в `/opt/<project>-infra` (`project_root`).

## Проверка после правок

- Синтаксис: `ansible-playbook --syntax-check ansible/bootstrap.yml`.
- Сухой прогон: `ansible-playbook --check -i ansible/inventory.ini ansible/bootstrap.yml`.
- Живая проверка — на чистом или тестовом VPS (включая проверку `swapon --show` на активный `zram`
  с алгоритмом `zstd` и отсутствие ошибок в `journalctl -u zramswap -u docker`).
