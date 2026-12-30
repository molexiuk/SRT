FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/common
COPY services/workflow-task-service/service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY services/_common/srt_common /common/srt_common
COPY services/workflow-task-service/service/app /app/app
COPY services/workflow-task-service/db/alembic.ini /app/alembic.ini
COPY services/workflow-task-service/db/migrations /app/migrations
USER 10001:10001
EXPOSE 8105
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8105"]
