FROM python:3.12-slim
WORKDIR /service
RUN pip install --no-cache-dir uv==0.14.0
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY app/ app/
EXPOSE 8080
CMD [".venv/bin/granian", "--interface", "asgi", "--host", "0.0.0.0", "--port", "8080", "app.main:app"]
