FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 TZ=Europe/Oslo
WORKDIR /app
COPY requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt
COPY radgiver radgiver
CMD ["python", "-m", "radgiver", "--server", "--data", "/data"]
