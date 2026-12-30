FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/common
COPY services/catalog-config-service/service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY services/_common/srt_common /common/srt_common
COPY services/catalog-config-service/service/app /app/app
COPY services/catalog-config-service/db/alembic.ini /app/alembic.ini
COPY services/catalog-config-service/db/migrations /app/migrations
COPY contracts/schemas/examples /contracts/schemas/examples
USER 10001:10001
EXPOSE 8103
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8103"]
