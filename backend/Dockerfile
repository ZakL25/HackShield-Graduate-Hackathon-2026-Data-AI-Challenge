FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CLAIMLENS_STATE_DIR=/var/lib/claimlens
WORKDIR /app

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    && groupadd --system claimlens \
    && useradd --system --gid claimlens claimlens \
    && install -d -o claimlens -g claimlens /var/lib/claimlens

COPY backend/app backend/app
COPY backend/claimlens backend/claimlens
COPY backend/config.yaml backend/config.yaml
COPY contracts/evidence-store.schema.json contracts/evidence-store.schema.json
COPY data/sample-claim data/sample-claim
COPY data/synthetic-dataset/claims.json data/synthetic-dataset/policies.json data/synthetic-dataset/
COPY data/synthetic-dataset/contracts data/synthetic-dataset/contracts
COPY results/metrics.json results/metrics.json

USER claimlens
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
