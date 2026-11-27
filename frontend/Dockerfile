# ==============================================================================
# frontend/Dockerfile
# Multi-stage build endurecido (Nginx no privilegiado en puerto interno 8080)
# ==============================================================================

# --- Etapa 1: Builder ---
FROM node:22-alpine@sha256:1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a AS builder

WORKDIR /app

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# --- Etapa 2: Servidor de Producción sin privilegios root ---
FROM nginx:alpine@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae AS runner

RUN apk upgrade --no-cache \
    && sed -i -e '/^[[:space:]]*user[[:space:]]/d' \
              -e 's,/var/run/nginx\.pid,/tmp/nginx.pid,g' \
              -e 's,/run/nginx\.pid,/tmp/nginx.pid,g' /etc/nginx/nginx.conf \
    && mkdir -p /var/cache/nginx /var/log/nginx /tmp/client_temp /tmp/proxy_temp /tmp/fastcgi_temp /tmp/uwsgi_temp /tmp/scgi_temp \
    && chown -R nginx:nginx /var/cache/nginx /var/log/nginx /etc/nginx/conf.d /usr/share/nginx/html

COPY --from=builder --chown=nginx:nginx /app/dist /usr/share/nginx/html
COPY --chown=nginx:nginx nginx.conf /etc/nginx/conf.d/default.conf

USER nginx
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/index.html"]

CMD ["nginx", "-g", "daemon off;"]
