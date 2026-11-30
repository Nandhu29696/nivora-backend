FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

RUN useradd --create-home nivora
USER nivora

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# Run `alembic upgrade head` as a separate, controlled deployment step.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
