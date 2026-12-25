#!/bin/sh
# Production start command.
set -e

if [ -n "$DATABASE_URL" ]; then
  python manage.py createcachetable
fi

# One process, so its threads share the in-memory weather cache and its quota savings.
exec gunicorn config.wsgi --workers 1 --threads 8 --timeout 90 --bind "0.0.0.0:${PORT:-8000}"
