FROM node:20-alpine AS base
RUN apk add --no-cache libc6-compat
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 PORT=3000
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
EXPOSE 3000

# Development: reloads when a file changes
FROM base AS dev
CMD ["npm", "run", "dev"]

# Production: Caddy serves the built files and passes the rest on to the services.
# "/" makes the app send its requests to the site's own address.
FROM base AS build
ENV NEXT_PUBLIC_API_URL=/ NEXT_PUBLIC_WS_URL=/
RUN npm run build

FROM caddy:2-alpine AS prod
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/out /srv
