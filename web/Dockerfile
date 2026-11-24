# The web app (Next.js standalone server). /api/* is proxied to the API container.
# Next bakes the rewrite target in at build time, so pass the API's address as a build arg.
FROM node:22-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci
COPY . .
ARG MTGSIM_API_URL=http://api:8000
ENV MTGSIM_API_URL=$MTGSIM_API_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-slim
WORKDIR /web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /web/.next/standalone ./
COPY --from=build /web/.next/static ./.next/static
COPY --from=build /web/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
