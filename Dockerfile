# Everything in one container, for hosts that run only one, such as Render.
# docker-compose.yml uses the Dockerfile in each service's folder instead.
FROM node:20-alpine AS frontend
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_API_URL=/ NEXT_PUBLIC_WS_URL=/
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend .
RUN npm run build

FROM caddy:2-alpine AS caddy
RUN cp /usr/bin/caddy /caddy # the copy may run without extra privileges

FROM python:3.11-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir $(printf -- '-r %s ' */requirements.txt)
COPY --from=caddy /caddy /usr/local/bin/caddy
COPY --from=frontend /app/out /srv
# All data goes to /data, where the host attaches its disk
RUN ln -sT /data/uploads document-service/uploads \
 && ln -sT /data/uploads storage-service/uploads \
 && ln -sT /data/storage storage-service/data \
 && ln -sT /data/settings settings-service/data
# The last three keep memory use low enough for a small server
ENV PYTHONUNBUFFERED=1 MALLOC_ARENA_MAX=2 MAX_PARSE_PROCESSES=1 INDEX_CACHE_SIZE=1
# Limits for a public site: questions per user, and dollars for everyone together
ENV DAILY_QUESTIONS=20 DAILY_BUDGET=0.5
CMD ["python", "start.py"]
