ARG LIBRARY_REGISTRY=docker.io
FROM ${LIBRARY_REGISTRY}/library/node:26-alpine@sha256:df75aada7d777a1df91caffb68473c444bd6c9704280d878e6d66b4f638a58d3 AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM ${LIBRARY_REGISTRY}/library/node:26-alpine@sha256:df75aada7d777a1df91caffb68473c444bd6c9704280d878e6d66b4f638a58d3 AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN node -e "require('fs').writeFileSync('public/engram-version.json', JSON.stringify({version:require('./package.json').version}))" \
    && npm run build

FROM ${LIBRARY_REGISTRY}/library/node:26-alpine@sha256:df75aada7d777a1df91caffb68473c444bd6c9704280d878e6d66b4f638a58d3 AS runner
WORKDIR /app
ENV NODE_ENV=production
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
EXPOSE 3000
CMD ["npm", "start"]
