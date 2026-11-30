postgres: just postgres
django: port=$(just _postgres-port) && PGPORT="$port" PYTHONUNBUFFERED=true exec uv run python manage.py runserver 0.0.0.0:8000
jupyterlab: uv run python commands.py jupyterlab
