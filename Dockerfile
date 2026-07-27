# Stage 1: Build React frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app
COPY frontend/package.json .
RUN npm install
COPY frontend/ .
RUN npm run build

# Stage 2: Serve with nginx (static files + reverse-proxy /api to backend)
FROM nginx:1.27-alpine

LABEL org.opencontainers.image.title="SRE Runbook Chatbot"
LABEL org.opencontainers.image.description="Kubernetes SRE Runbook Assistant — React chatbot frontend"
LABEL org.opencontainers.image.source="https://dev.azure.com/souvik01123/app-project"

COPY --from=frontend-builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
