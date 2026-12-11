FROM node:22-bookworm-slim AS dashboard
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY benchmarks benchmarks
COPY --from=dashboard /app/frontend/dist frontend/dist
RUN useradd --uid 10001 --create-home agentforge && mkdir /app/data && chown agentforge /app/data
USER agentforge
CMD ["uvicorn", "backend.app.main:api", "--host", "0.0.0.0", "--port", "8000"]
