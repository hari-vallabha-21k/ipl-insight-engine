# Frontend production image.
#
# Two stages: a Node stage compiles the TypeScript and bundles the app, and a
# tiny nginx stage serves the static output. The runtime image carries no Node,
# no source, and no node_modules -- only the built assets and an nginx config.

FROM node:22-alpine AS builder
WORKDIR /app

# Install dependencies against the lockfile first so this layer caches unless
# the manifest changes.
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

# Build. tsc -b type-checks, then vite bundles to /app/dist.
COPY frontend/ ./
RUN npm run build

FROM nginx:1.27-alpine AS runtime
# SPA routing + API proxy config (see frontend/nginx.conf).
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
    CMD wget -q -O /dev/null http://localhost/ || exit 1
CMD ["nginx", "-g", "daemon off;"]
