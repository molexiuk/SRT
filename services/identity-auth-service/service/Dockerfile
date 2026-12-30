FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/common
COPY services/identity-auth-service/service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY services/_common/srt_common /common/srt_common
COPY services/identity-auth-service/service/app /app/app
COPY services/identity-auth-service/db/alembic.ini /app/alembic.ini
COPY services/identity-auth-service/db/migrations /app/migrations
USER 10001:10001
EXPOSE 8101
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8101"]
