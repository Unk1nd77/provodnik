---
id: docker
вид: основа
применяется: files=Dockerfile,Dockerfile.*,*.Dockerfile,.dockerignore,compose.yaml,compose.yml,docker-compose.yml,docker-compose.yaml,Containerfile; code=(?ms)^FROM\s+\S+.*^RUN\s|(?ms)^FROM\s+\S+.*^CMD\s|(?ms)^FROM\s+\S+.*^ENTRYPOINT\s
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (HTTP API на Python, SQLite, Docker, CI) — docs/runs/craft/2026-12-13-A.md
источники: https://docs.docker.com/build/building/best-practices/ https://docs.docker.com/build/building/secrets/ https://docs.docker.com/reference/dockerfile/ https://docs.docker.com/reference/compose-file/version-and-name/ https://docs.docker.com/compose/intro/compose-application-model/ https://docs.docker.com/reference/compose-file/services/ https://docs.docker.com/reference/cli/docker/compose/config/
проверки: ! grep -rInE "^FROM[[:space:]]+(--platform=[^[:space:]]+[[:space:]]+)?[^[:space:]]+:latest([[:space:]@]|$)" --include=Dockerfile --include=Dockerfile.* --include=*.Dockerfile --exclude-dir=node_modules --exclude-dir=.git . || test -z "$(grep -rLiE '^USER[[:space:]]+[^[:space:]]' --include=Dockerfile --include=Dockerfile.* --include=*.Dockerfile --exclude=*.dockerignore --exclude-dir=node_modules --exclude-dir=.git .)" || test -z "$(grep -rlE '^FROM' --include=Dockerfile --include=Dockerfile.* --include=*.Dockerfile --exclude=*.dockerignore --exclude-dir=node_modules --exclude-dir=.git . | xargs -r awk 'toupper($1)=="FROM"{i=2; if($2 ~ /^--/) i=3; if(tolower($(i+1))=="as") st[$(i+2)]=1; if($i !~ /[:@$]/ && $i != "scratch" && !($i in st)) print FILENAME": "$0}')" || test ! -f Dockerfile -o -f .dockerignore || if command -v docker >/dev/null && test -n "$(ls compose.yaml compose.yml docker-compose.yaml docker-compose.yml 2>/dev/null)"; then docker compose config -q; fi
---
# Основа: образ Docker и compose

## Коротко

- Многоступенчатая сборка: стадия `build` с инструментами, финальная — минимальный образ (`-slim`, distroless), в неё `COPY --from=build` только результат.
- Базовый образ — с точным тегом (`python:3.13-slim`), лучше ещё digest (`@sha256:…`), обновлять Dependabot'ом. `:latest` и образ без тега — нельзя.
- `.dockerignore`: `.git`, `node_modules`, `.venv`, `.env`. Слои: сначала манифесты и установка зависимостей, потом `COPY` кода.
- Не root: пользователь с явным UID и `USER`. `CMD`/`ENTRYPOINT` — exec-форма `["prog", "arg"]`, иначе SIGTERM не дойдёт.
- Секреты — не в `ARG`/`ENV`/`COPY`: при сборке `RUN --mount=type=secret`, при запуске — окружение.
- Compose: `compose.yaml` без `version:`; значения из `.env` (не в гите, в гите `.env.example`); данные — в именованных томах.
- Готово, когда: нет `:latest`, в каждом Dockerfile есть `USER`, есть `.dockerignore`, `docker compose config -q` чисто, `docker stop` гасит контейнер за секунды.

## Устройство

```dockerfile
# syntax=docker/dockerfile:1
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build && npm prune --omit=dev

FROM node:22-slim
WORKDIR /app
RUN groupadd -r -g 10001 app && useradd --no-log-init -r -u 10001 -g app app
COPY --from=build --chown=app:app /app/dist ./dist
COPY --from=build --chown=app:app /app/node_modules ./node_modules
USER app
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=3s CMD ["node", "dist/healthcheck.js"]
CMD ["node", "dist/server.js"]
```

- Один контейнер — одна задача: приложение, база, кэш — разные сервисы.
- `apt-get update && apt-get install -y --no-install-recommends …` — в одном `RUN`, в конце `rm -rf /var/lib/apt/lists/*`. Труба в `RUN` — с `set -o pipefail &&`.
- `ADD` — для загрузки по URL (с `--checksum=sha256:…`) или распаковки архива; иначе `COPY`.
- Секрет сборки: `RUN --mount=type=secret,id=npmrc,target=/root/.npmrc npm ci` + `docker build --secret id=npmrc,src=$HOME/.npmrc .` — в слоях не остаётся.
- Python + uv: в `build` — uv (`COPY --from=ghcr.io/astral-sh/uv:<версия> /uv /bin/` или `pip install uv==<версия>`), `ENV UV_PYTHON_DOWNLOADS=0`, `uv sync --locked --no-dev --no-install-project`, потом `COPY src` и `uv sync --locked --no-dev --no-editable`; в финал — `COPY --from=build /app/.venv`, `ENV PATH=/app/.venv/bin:$PATH`. Базовый образ обеих стадий один: `.venv` ссылается на его Python.
- `HEALTHCHECK` — командой, которая есть в образе (в distroless и `-slim` нет `curl`: `python -c "import urllib.request…"`); в compose — `healthcheck:` + `condition: service_healthy`.

```yaml
# compose.yaml
services:
  app:
    build: .
    environment: {DATABASE_URL: "${DATABASE_URL}"}
    ports: ["127.0.0.1:3000:3000"]
    depends_on: {db: {condition: service_healthy}}
  db:
    image: postgres:17
    environment: {POSTGRES_PASSWORD: "${POSTGRES_PASSWORD}"}  # из .env
    volumes: [db-data:/var/lib/postgresql/data]
    healthcheck: {test: ["CMD-SHELL", "pg_isready -U postgres"]}
volumes: {db-data: {}}
```

## Запрещено

- `FROM …:latest`, `FROM <образ>` без тега, `version:` в compose-файле.
- Секреты в `ARG`, `ENV`, `COPY .env`, открытым текстом в `compose.yaml`; `.env` в гите.
- Root без строки в `route/craft-deviations.md`; `sudo` в образе (нужен — `gosu`).
- Shell-форма `CMD npm start`: процесс не PID 1, `docker stop` ждёт и убивает.

## Частые ошибки

- `COPY . .` до установки зависимостей — кэш сбрасывается при каждой правке.
- `USER` есть, а файлы от root — приложение не пишет в свою папку: `COPY --chown`.
- Именованный том на папку, которой нет в образе, создаётся от root — приложение под `USER` не пишет (`unable to open database file`): `mkdir -p /app/data && chown app:app /app/data` в образе.
- Порт базы опубликован наружу — публикуй только нужное, на `127.0.0.1`; в контейнере слушать `0.0.0.0`.

## Готово, когда

- `docker build .` проходит, в финальном образе нет компиляторов, `git` и dev-зависимостей, `docker run --rm <образ> id -u` ≠ 0;
- `docker compose up` поднимает всё, сервисы `healthy`;
- данные переживают `docker compose down` (без `-v`);
- проверки из заголовка проходят (в т.ч. нет `FROM` без тега).
