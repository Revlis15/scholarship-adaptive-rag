# ScholarLens web (Next.js) image for Cloud Run. Build from the REPOSITORY ROOT so the deploy gate
# can read scripts/check_repo_hygiene.py and docs/decisions/ (web/Dockerfile.dockerignore applies):
#
#   docker build -f web/Dockerfile -t scholarlens-web:dev .                     # dev image
#   docker build -f web/Dockerfile --build-arg SARAG_DEPLOY_CONTEXT=production \
#                -t scholarlens-web:<sha> .                                     # production image
#
# A production image runs the same gates as a Netlify deploy (CONTEXT marks a deploy build): the
# R3 metadata deploy gate and the publication gate, which refuses a manifest that is not
# OWNER_APPROVED. A dev image skips the build-time deploy gate, but at run time Cloud Run sets
# K_SERVICE and the app still serves no public HUST projection until the manifest is approved.
# No secret is passed at build time; everything sensitive arrives at run time from Secret Manager.
#
# Phase 7: SARAG_CONTENT_PROFILE fixes the content at build time (scripts/select-content-profile.mjs):
#   hust (default)   the HUST snapshot; the synthetic dataset and the chat test double are removed
#   dev-synthetic    the SYNTHETIC dev dataset and test double; the HUST snapshot is removed.
#                    Refused together with SARAG_DEPLOY_CONTEXT (no synthetic production image).
#   docker build -f web/Dockerfile --build-arg SARAG_CONTENT_PROFILE=dev-synthetic -t scholarlens-web:synthetic .

ARG NODE_IMAGE=node:22-bookworm-slim

FROM ${NODE_IMAGE} AS build
ARG SARAG_DEPLOY_CONTEXT=
ARG SARAG_CONTENT_PROFILE=hust
ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_OUTPUT_STANDALONE=1 \
    SARAG_CONTENT_PROFILE=${SARAG_CONTENT_PROFILE}
RUN if [ -n "$SARAG_DEPLOY_CONTEXT" ]; then \
      apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*; \
    fi
WORKDIR /src
COPY scripts/check_repo_hygiene.py scripts/check_repo_hygiene.py
COPY docs/decisions docs/decisions
COPY web/package.json web/package-lock.json web/
RUN cd web && npm ci --no-audit --no-fund
COPY web web
RUN cd web \
    && SARAG_DEPLOY_CONTEXT="$SARAG_DEPLOY_CONTEXT" node scripts/select-content-profile.mjs "$SARAG_CONTENT_PROFILE" \
    && if [ -n "$SARAG_DEPLOY_CONTEXT" ]; then CONTEXT="$SARAG_DEPLOY_CONTEXT" npm run build; else npm run build; fi \
    && npm prune --omit=dev --no-audit --no-fund \
    && node scripts/ops-modules.mjs /ops \
    && rm -rf .next/cache

FROM ${NODE_IMAGE} AS runtime
ARG SARAG_CONTENT_PROFILE=hust
LABEL org.scholarlens.content-profile=${SARAG_CONTENT_PROFILE}
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=8080
WORKDIR /app
# Phase 9: Next.js standalone output (server.js + the traced node_modules subset; no build-only
# packages such as the SWC compilers). Static assets are served by the same server.
COPY --from=build /src/web/.next/standalone ./
COPY --from=build /src/web/.next/static ./.next/static
COPY --from=build /src/web/public ./public
# The migration job runs this image with: node scripts/migrate.mjs
COPY --from=build /src/web/netlify/database/migrations ./netlify/database/migrations
# Operator scripts (migrate, gcp-llm-smoke; the Phase 7 functional test in the synthetic profile
# only) and the modules they import, as select-content-profile.mjs left them for this profile.
# The server bundles their packages (pg, next-auth, @google/genai) into its chunks, so these are
# added from the lockfile install with their dependency closure (scripts/ops-modules.mjs).
COPY --from=build /ops/node_modules ./node_modules
COPY --from=build /src/web/scripts ./scripts
COPY --from=build /src/web/lib/chat ./lib/chat
COPY --from=build /src/web/lib/assertion.mjs ./lib/
COPY --from=build /src/web/lib/server/dispatch.mjs /src/web/lib/server/ratelimit.mjs /src/web/lib/server/gcp-id-token.mjs ./lib/server/
USER node
EXPOSE 8080
CMD ["node", "server.js"]
