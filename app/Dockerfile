FROM python:3.12.7-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# default command = web dashboard; the "ml" service overrides it
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "web.app:app"]
