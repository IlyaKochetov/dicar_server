FROM python:3.12.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml alembic.ini ./
COPY src src
COPY alembic alembic
RUN pip install --no-cache-dir --no-deps . && useradd --uid 10001 --create-home dicar && mkdir /data && chown dicar /data
USER dicar
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 CMD ["python", "-m", "dicar_server.healthcheck"]
CMD ["uvicorn", "dicar_server.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws-max-size", "32768", "--no-access-log", "--no-proxy-headers", "--timeout-keep-alive", "10"]
