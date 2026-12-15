FROM node:22-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DEMO_BIND=0.0.0.0 PORT=8200
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY alembic.ini ./
COPY desk/ ./desk/
COPY migrations/ ./migrations/
COPY phase0/ ./phase0/
COPY phase10/ ./phase10/
COPY --from=ui /build/dist/ ./frontend/dist/

# Public visits and the AI call budget belong to one server process.
USER 10001:10001
EXPOSE 8200
CMD ["python", "-m", "phase10.public"]
