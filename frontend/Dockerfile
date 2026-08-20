# MediaFlow AI frontend.
#
# Multi-stage: dependencies, build, then a runtime image carrying only what
# `next start` needs — production node_modules, .next, public and the configs.

# --- dependencies -----------------------------------------------------------
FROM node:24-slim AS deps

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# --- build ------------------------------------------------------------------
FROM node:24-slim AS builder

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=deps /app/node_modules ./node_modules
COPY . .

# public/ is empty and therefore untracked by git, so a fresh clone has no
# such directory. Create it here rather than letting the runtime COPY fail.
RUN mkdir -p public

# Baked into the bundle at build time. Nothing secret belongs in a
# NEXT_PUBLIC_ variable; BACKEND_URL and INTERNAL_API_SECRET are read at
# runtime, on the server, and never reach the browser.
ARG NEXT_PUBLIC_APP_NAME="MediaFlow AI"
ENV NEXT_PUBLIC_APP_NAME=${NEXT_PUBLIC_APP_NAME}

RUN npm run build

# Drop development dependencies before they are copied into the runtime image.
#
# TypeScript is the one exception: `next start` compiles next.config.ts on
# boot, and without it Next tries to yarn-install TypeScript at runtime, which
# needs network access and delays startup past the health check. The version
# is read back from package.json so it cannot drift from the project.
RUN TS_VERSION="$(node -p "require('./package.json').devDependencies.typescript")" \
    && npm prune --omit=dev \
    && npm install --no-save --no-audit --no-fund "typescript@${TS_VERSION}"

# --- runtime ----------------------------------------------------------------
FROM node:24-slim AS runtime

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000

COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/next.config.ts ./next.config.ts

# node:slim images already provide an unprivileged `node` user.
RUN chown -R node:node /app
USER node

EXPOSE 3000

# Node 24 has global fetch, so the check needs no extra tooling. "/" always
# answers 200: an unreachable backend renders an error state, not a crash.
HEALTHCHECK --interval=15s --timeout=10s --start-period=40s --retries=3 \
    CMD node -e "fetch('http://127.0.0.1:3000/').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"

# Deliberately not `npm start`: that script binds 127.0.0.1, which nginx could
# never reach from another container. Everything else matches it.
CMD ["npx", "next", "start", "-H", "0.0.0.0", "-p", "3000"]
