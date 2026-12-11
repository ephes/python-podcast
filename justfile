# Justfile for python-podcast project development

# ========= Deploy Config (override via .envrc or environment) =========
# Path to your local ops-control clone
OPS_CONTROL := env_var_or_default("OPS_CONTROL", "/Users/jochen/projects/ops-control")
PROJECTS_ROOT := env_var_or_default("PROJECTS_ROOT", parent_directory(justfile_directory()))
SOPS_AGE_KEY_FILE := env_var_or_default("SOPS_AGE_KEY_FILE", env_var("HOME") + "/.config/sops/age/keys.txt")

# Default recipe - show available commands
default:
    @just --list

# Preflight in the same .env context as the Procfile.
check-services:
    @uvx honcho run just _check-services

[private]
_check-services:
    #!/usr/bin/env sh
    set -eu
    if lsof -n -P -iTCP:8000 -sTCP:LISTEN > /dev/null 2>&1; then
        echo "Port 8000 already in use (Django). Stop its listener and retry." >&2
        exit 1
    fi
    port=$(just _postgres-port)
    if lsof -n -P "-iTCP:$port" -sTCP:LISTEN > /dev/null 2>&1; then
        echo "Port $port already in use (PostgreSQL). Stop its listener or configure a free PostgreSQL port and retry." >&2
        exit 1
    fi

[private]
_postgres-port:
    @if [ -f databases/postgres/postgresql.conf ] && [ -s databases/postgres/global/pg_control ]; then \
        postgres -D databases/postgres -C port; \
    else \
        printf '%s\n' "${PGPORT:-5432}"; \
    fi

# Stop development services started from this checkout
cleanup:
    @python3 scripts/dev_services.py stop

# Start development server with logging (postgres + django only)
dev: check-services
    @python3 scripts/dev_services.py start postgres django

# Start all services from Procfile
dev-all: check-services
    @python3 scripts/dev_services.py start

# Stop this checkout's services and start again with the usual checks
dev-force: cleanup
    @just dev

# Initialize the local PostgreSQL data directory if it does not exist yet
db-init:
    @python3 scripts/init_dev_db.py

# Start individual services
postgres: db-init
    @echo "Starting PostgreSQL..."
    exec postgres -D databases/postgres

django:
    @echo "Starting Django development server..."
    PYTHONUNBUFFERED=true uv run python manage.py runserver 0.0.0.0:8000

jupyter:
    @echo "Starting JupyterLab..."
    uv run python commands.py jupyterlab

# View logs
[positional-arguments]
logs *ARGS:
    @exec python3 view_logs.py "$@"

# Follow logs in real-time
[positional-arguments]
logs-follow *ARGS:
    @exec just logs -f "$@"

# Filter logs
[positional-arguments]
logs-grep PATTERN:
    @exec just logs --grep="$1"

# Run Django management commands
manage *ARGS:
    uv run python manage.py {{ARGS}}

# Run tests
test *ARGS:
    uv run python commands.py test {{ARGS}}

# Run the browser-level e2e tests (Playwright + ffmpeg + built Vite manifests).
# Uses config.settings.e2e and real migrations; `-m e2e` overrides the default
# deselection. Requires a local PostgreSQL (just postgres) and an installed
# django-cast carrying the custom-player Vite assets.
test-e2e *ARGS:
    DJANGO_ALLOW_ASYNC_UNSAFE=1 DJANGO_SETTINGS_MODULE=config.settings.e2e \
        uv run pytest tests/e2e -m e2e --migrations {{ARGS}}

# Bounded synthetic media gate (Chromium, ffmpeg/ffprobe, PostgreSQL).
test-core-media:
    uv run --locked python scripts/check_core_media.py

# Run coverage
coverage:
    uv run python commands.py coverage

# Database operations
db-migrate:
    @just manage makemigrations
    @just manage migrate

db-shell:
    @just manage dbshell

# Shell access
shell:
    @just manage shell_plus

# Install dependencies
install:
    uv sync

# Update prek hook revisions
update-hooks:
    env -u VIRTUAL_ENV uv run prek auto-update

# Regenerate the committed minified persistent-player assets
minify-static:
    uv run python scripts/minify_static.py

# Build documentation
docs:
    uv run python commands.py docs

# Dispatch through ops-control so metadata selects the engine and host guards.
deploy-staging:
    cd "{{OPS_CONTROL}}" && PROJECTS_ROOT="{{PROJECTS_ROOT}}" SOPS_AGE_KEY_FILE="{{SOPS_AGE_KEY_FILE}}" just deploy-one python_podcast staging

deploy-production:
    cd "{{OPS_CONTROL}}" && PROJECTS_ROOT="{{PROJECTS_ROOT}}" SOPS_AGE_KEY_FILE="{{SOPS_AGE_KEY_FILE}}" just deploy-one python_podcast production

# Check a deployed host's public pages (staging or production) under the site's own name.
# The SSH host names (staging.wersdoerfer.de, wersdoerfer.de) are not the site names.
smoke $host:
    #!/usr/bin/env bash
    set -uo pipefail
    case "$host" in
        staging) base=https://python-podcast.staging.django-cast.com ;;
        production) base=https://python-podcast.de ;;
        *) echo "smoke: host must be staging or production" >&2; exit 2 ;;
    esac
    failed=0
    for path in /show/ /show/feed/podcast/mp3/rss.xml /accounts/login/ /robots.txt /sitemap.xml; do
        code=$(curl -q -sS -o /dev/null -w '%{http_code}' --max-time 20 "$base$path") || code=000
        echo "$code $base$path"
        [ "$code" = 200 ] || failed=1
    done
    exit "$failed"

# Help for common issues
troubleshoot:
    @echo "Common issues and solutions:"
    @echo ""
    @echo "1. Port already in use:"
    @echo "   just cleanup  # Stop this checkout's development services"
    @echo "   just dev      # Try again"
    @echo ""
    @echo "2. Force restart everything:"
    @echo "   just dev-force"
    @echo ""
    @echo "3. Check what's using a port:"
    @echo "   lsof -i :8000  # Django"
    @echo "   lsof -i :5432  # PostgreSQL"
    @echo ""
    @echo "4. View logs:"
    @echo "   just logs          # Last 50 lines"
    @echo "   just logs-follow   # Real-time"
    @echo "   just logs-grep ERROR"
