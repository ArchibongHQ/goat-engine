# Defter public app for Coolify. No secrets in image. Test mode only
# until live-money gates pass. Build context is repo root.
FROM node:22-alpine
WORKDIR /srv
COPY app ./app
ENV NODE_ENV=production HOST=0.0.0.0 PORT=8788
USER node
EXPOSE 8788
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8788/health || exit 1
CMD ["node", "app/public-app/server.mjs"]
