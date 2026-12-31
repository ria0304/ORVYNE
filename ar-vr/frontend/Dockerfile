FROM node:22-alpine AS build

# Build context is ar-vr/ (not just frontend/): the frontend imports the
# shared catalogue at ar-vr/shared/mall_products.json, which must be inside
# the context for the image build to resolve it.
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ .
# Resolves `/shared/mall_products.json` from /app/src/lib/mallCatalog.ts
# (../../../shared), matching the local dev layout.
COPY shared /shared
ARG VITE_API_URL=""
ENV VITE_API_URL=${VITE_API_URL}
ARG VITE_TRYON_FRONTEND_URL="http://localhost:3002"
ENV VITE_TRYON_FRONTEND_URL=${VITE_TRYON_FRONTEND_URL}
RUN npm run build

FROM nginx:1.27-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
