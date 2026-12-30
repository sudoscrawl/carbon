# syntax=docker/dockerfile:1.22
# -- Build Stage --
FROM ghcr.io/astral-sh/uv:python3.14-alpine AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /carbon

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN .venv/bin/pybabel compile -d locales

# -- Final Stage --
FROM python:3.14-alpine AS final

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/carbon/.venv/bin:$PATH"

WORKDIR /carbon

RUN addgroup -S app && adduser -S -D -H -G app carbon

COPY --from=builder /carbon/.venv ./.venv
COPY --from=builder /carbon/locales ./locales
COPY --from=builder /carbon/migrations ./migrations
COPY --from=builder /carbon/app ./app
COPY --from=builder /carbon/alembic.ini /carbon/main.py ./

USER carbon

CMD ["sh", "-c", "alembic upgrade head && exec python main.py"]
