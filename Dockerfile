FROM node:22-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMBA_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home app
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/data/raw/Steel_industry_data.csv ./data/raw/Steel_industry_data.csv
COPY backend/data/carbontrace_template.csv backend/data/sample_diesel_log.csv backend/data/sample_production_sheet.csv backend/data/tonnetrace_sample_upload.csv ./data/
# Train during the image build, not on a free instance's cold start.
RUN python -c "from app.ml import load_or_train_demo; load_or_train_demo()"
COPY --from=frontend /build/frontend/dist /app/frontend/dist
RUN chown -R app:app /app
USER app
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.deploy:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --limit-concurrency 8 --proxy-headers"]
