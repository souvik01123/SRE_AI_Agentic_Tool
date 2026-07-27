# Stage 1: Build MkDocs static site
FROM python:3.12-slim AS builder

# Install dependencies first (layer cache)
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy repo content into /build/docs/ so mkdocs.yml sits at /build
# and docs_dir (./docs) is a proper child directory of the config file.
COPY . /build/docs/
# Move mkdocs.yml up one level — it must be a sibling of docs/, not inside it
RUN mv /build/docs/mkdocs.yml /build/mkdocs.yml
# Move docs_overrides up alongside mkdocs.yml so custom_dir resolves correctly
RUN mv /build/docs/docs_overrides /build/docs_overrides

RUN mkdocs build --strict --config-file /build/mkdocs.yml

# Stage 2: Serve with nginx
FROM nginx:1.27-alpine

LABEL org.opencontainers.image.title="SRE Runbooks"
LABEL org.opencontainers.image.description="Kubernetes SRE Runbooks Documentation"
LABEL org.opencontainers.image.source="https://dev.azure.com/souvik01123/app-project"

COPY --from=builder /build/site /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
