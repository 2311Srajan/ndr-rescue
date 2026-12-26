FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV EVAL_HOOKS=1 DB_PATH=/data/ndr.db
# Desk password for the public demo, printed in the README on purpose. For real use, set your own OPS_TOKEN.
ENV OPS_TOKEN=rescue-desk-2026
RUN mkdir -p /data
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
