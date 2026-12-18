# Defter public app for Coolify. No secrets in image. Build context
# is repo root. GOAT_ENV defaults to staging on purpose: production
# mode fails closed until every live vendor slot is set, and the
# first deploy runs test payments only. Flip GOAT_ENV to production
# in Coolify only when the live-money gates pass (entity, counsel,
# Paystack compliance). Never bake that flip into the image.
FROM node:22-alpine
WORKDIR /srv
COPY app ./app
ENV GOAT_ENV=staging HOST=0.0.0.0 PORT=8788 \
    GOAT_LOCAL_DB=/data/local-db.json \
    GOAT_PAYMENTS_STORE_PATH=/data/payments.json \
    GOAT_BOARD_DIR=/data/board \
    GOAT_RUNS_DIR=/data/runs
# Named volume inherits this ownership on first mount, so the
# non-root user can write state and board files under /data.
RUN mkdir -p /data/board /data/runs && chown -R node:node /data
USER node
EXPOSE 8788
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8788/health || exit 1
CMD ["node", "app/public-app/server.mjs"]
