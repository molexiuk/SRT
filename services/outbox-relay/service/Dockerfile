FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app:/common
COPY services/outbox-relay/service/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY services/_common/srt_common /common/srt_common
COPY services/outbox-relay/service/app /app/app
USER 10001:10001
CMD ["python", "-m", "app.main"]
