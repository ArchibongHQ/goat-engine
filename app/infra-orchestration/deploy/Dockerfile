# Placeholder image for the decided deploy target. Not built or pushed.
FROM node:22-alpine
WORKDIR /app
COPY . .
ENV GOAT_ENV=production PORT=8789
EXPOSE 8789
HEALTHCHECK CMD wget -qO- http://127.0.0.1:8789/health || exit 1
CMD ["node", "server.mjs"]
