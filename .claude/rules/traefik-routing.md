---
name: traefik-routing
description: "Инварианты маршрутизации Traefik — сабдомены <name>.${DOMAIN} (исключения: корень/www для сайта и /api на домене кабинета), crowdsec@file первым на всех публичных роутах, закрытый dashboard, JSON-журнал доступа для CrowdSec. Грузится при правке configs/traefik/ и compose/*.yml."
paths:
  - "compose/*.yml"
  - "docker-compose.yml"
  - "configs/traefik/**"
---

# Маршрутизация Traefik и защита edge

## Канон сабдоменов

Публичные сервисы размещаются на собственных сабдоменах `<name>.${DOMAIN}` (не path-based, чтобы не
ломать редиректы и область видимости cookie). В стандарте задокументированы ровно два исключения:
- корневой `${DOMAIN}` и `www.${DOMAIN}` занимает индексируемый сайт (`compose/site.yml`; до его
  выкатки сертификат корня держит заглушка `landing`);
- путь `/api` на адресе кабинета `app.${DOMAIN}` ведёт на сервис `backend` (один origin: host-only
  cookie сессии без CORS).

Стандартные адреса: `${DOMAIN}` и `www` — сайт; `app` — кабинет (следующая кабинетная поверхность —
свой сабдомен); `api` — внешний API бэкенда; `s3` и `minio` — S3 API и консоль Silo. Перед
добавлением нового сабдомена проверь отсутствие коллизий: ``grep -r 'Host(`<sub>' compose/``.

## Сайт на корневом домене (`compose/site.yml`)

| Роутер | Правило | Цепочка middleware |
|---|---|---|
| `site` | `Host(${DOMAIN})`, `GET` / `HEAD` | `crowdsec@file,rate-limit@file,secure-headers@file,compress@file,retry@file` (+ `,staging@file` при непустом `STAGING_BASIC_AUTH_USERS`) |
| `site-form` | `POST /api/contact`, `priority: 100` | `crowdsec@file,form-rate-limit@file,form-body-limit@file,secure-headers@file` (+ `,staging@file`), без `retry` и `compress` |
| `site-image` | `/_image` и подпути, `priority: 1000` | `crowdsec@file,deny-all@file` (403 на edge до контейнера) |
| `site-www` | `Host(www.${DOMAIN})` | `crowdsec@file,www-to-apex@file`, сервис `noop@internal` (301 на корень без проксирования) |

Заглушка `landing` имеет `priority: 1` и уступает роутеру `site`; при наличии сайта в проекте её
удаляет `/de-template`.

## Кабинет и один origin (`compose/frontend.yml`)

| Роутер | Правило | Цепочка middleware |
|---|---|---|
| `frontend` | `Host(app.${DOMAIN})`, `GET` / `HEAD` | `crowdsec@file,rate-limit@file,secure-headers@file,retry@file` (без `compress` — ассеты сжаты в образе) |
| `frontend-api` | `Host(app.${DOMAIN})` + `/api` и `/api/*`, `priority: 1000`, сервис `backend` | `crowdsec@file,secure-headers@file,rate-limit@file` |

- Адрес `app.${DOMAIN}` обязан совпадать в роутерах `frontend`, `frontend-api` и в
  `HTTP_CORS_ORIGINS` бэкенда (`https://app.${DOMAIN}`); совпадение контролирует `make validate`
  (`cabinet origin`).
- Заголовок `Content-Security-Policy` отдаёт сам образ кабинета (и сайта), остальные четыре
  заголовка безопасности (`HSTS`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`) ставит
  `secure-headers@file`. Если отдельному сервису нужны камера, микрофон или геолокация — создай для
  него собственный middleware заголовков, не ослабляя общий `secure-headers`.

## Обязательные инварианты безопасности (`edge defaults` в `make validate`)

- Цепочка каждого публичного роутера начинается с `crowdsec@file`, а правило содержит `Host(...)`.
- Роутер только для редиректа указывает `service: noop@internal`. Внутренние сервисы не имеют
  Traefik-меток.
- Контейнер с Traefik-роутером не публикует `ports:` и не использует `network_mode: host`. Сокет
  `docker.sock` монтируется только в `traefik` (`:ro`), а наружу у `traefik` открыты только `80` и
  `443` (`api.insecure: false`, роутеров на `api@internal` нет, `sanitizePath` включён по умолчанию).
- `providers.docker.allowEmptyServices: true` удерживает роутеры нездорового контейнера на ответе
  `5xx`, не проваливая трафик в заглушку `landing` с ложным `200`.
- Плагин bouncer CrowdSec обязателен при старте (`experimental.abortOnPluginFailure: true`): без
  него edge не откроется без WAF.
- Журнал доступа `/var/log/traefik/access.log` (каталог хоста `700`) пишет JSON каждого ответа с
  заголовками `User-Agent` и `X-Request-Id` (режим `headers.defaultMode: keep` запрещён, чтобы в лог
  не попадали `Authorization` и `Cookie`); ротацию ведёт `configs/crowdsec/crontab`. Отрендеренные
  файлы из `*.tpl` обязаны быть покрыты `.gitignore`.
