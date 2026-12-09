#!/bin/sh
# Container start: bring the schema up to date, then serve.
set -e
alembic upgrade head
exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
