# Stage 1: Build MkDocs static site
FROM python:3.12-slim AS builder

WORKDIR /docs

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# docs_dir=. and site_dir=/tmp/site are set in mkdocs.yml
RUN mkdocs build --strict

# Stage 2: Serve with nginx
FROM nginx:1.27-alpine

LABEL org.opencontainers.image.title="SRE Runbooks"
LABEL org.opencontainers.image.description="Kubernetes SRE Runbooks Documentation"
LABEL org.opencontainers.image.source="https://dev.azure.com/souvik01123/app-project"

# Copy built site from /tmp/site (site_dir set in mkdocs.yml)
COPY --from=builder /tmp/site /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
