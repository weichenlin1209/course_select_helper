# --- frontend build ---
FROM node:22-alpine AS frontend
WORKDIR /web
RUN corepack enable && corepack prepare pnpm@9.15.4 --activate
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

# --- backend runtime ---
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# system deps kept minimal (pg_isready not needed in app; psycopg not used)
COPY backend/pyproject.toml /app/backend/pyproject.toml
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir \
       "fastapi>=0.115" "uvicorn[standard]>=0.30" \
       "sqlalchemy[asyncio]>=2.0.30" "asyncpg>=0.29" \
       "alembic>=1.13" "pydantic>=2.7" "pydantic-settings>=2.3"
COPY backend/ /app/backend/
COPY seeds/ /app/seeds/
COPY --from=frontend /web/dist /app/backend/static/
WORKDIR /app/backend
EXPOSE 8000
# Run migrations, idempotent seed, then serve API + built frontend.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
