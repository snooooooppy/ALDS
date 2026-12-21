FROM node:22-alpine AS frontend
WORKDIR /web
COPY package*.json ./
COPY apps/clinical/web/package.json apps/clinical/web/
COPY apps/commercial/web/package.json apps/commercial/web/
COPY apps/portal/package.json apps/portal/
COPY packages/frontend/packing/package.json packages/frontend/packing/
COPY packages/frontend/workbench/package.json packages/frontend/workbench/
COPY packages/frontend/release-notes/package.json packages/frontend/release-notes/
RUN npm ci --no-audit --no-fund
COPY web/tsconfig.react.json web/
COPY packages/frontend/ packages/frontend/
COPY apps/portal/ apps/portal/
RUN npm run build -w @alds/portal

FROM nginx:alpine
COPY --from=frontend /web/apps/portal/dist /usr/share/nginx/html/
COPY infrastructure/nginx/default.conf.template /etc/nginx/templates/
