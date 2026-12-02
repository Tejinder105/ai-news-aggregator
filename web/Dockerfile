# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.11.23 AS uv
FROM node:22-bookworm-slim AS web-build
WORKDIR /workspace/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY app/subscription_contract.json /workspace/app/subscription_contract.json
COPY web/ ./
RUN PORTAL_STANDALONE=1 NEXT_TELEMETRY_DISABLED=1 npm run build

FROM python:3.12-slim-bookworm AS migration-deps
WORKDIR /workspace
COPY pyproject.toml uv.lock README.md ./
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    uv export --frozen --no-dev --no-install-project --no-hashes --output-file /tmp/constraints.txt \
    && uv venv /opt/migrate \
    && uv pip install --python /opt/migrate/bin/python --constraint /tmp/constraints.txt \
       sqlalchemy psycopg2-binary python-dotenv

FROM python:3.12-slim-bookworm AS runtime
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOSTNAME=0.0.0.0 \
    PORT=10000
WORKDIR /workspace
RUN useradd --create-home --uid 10001 aggregator
COPY --from=web-build /usr/local/bin/node /usr/local/bin/node
COPY --from=migration-deps /opt/migrate /opt/migrate
COPY app/ ./app/
COPY --from=web-build --chown=aggregator:aggregator /workspace/web/.next/standalone/ ./
COPY --from=web-build --chown=aggregator:aggregator /workspace/web/.next/static/ ./web/.next/static/
USER aggregator
EXPOSE 10000
# Free web services use the image command to apply migrations before serving traffic.
CMD ["/bin/sh", "-ec", ": \"${DATABASE_URL:?Set DATABASE_URL for the reader portal}\"; /opt/migrate/bin/python -m app.database.create_tables; exec node web/server.js"]
