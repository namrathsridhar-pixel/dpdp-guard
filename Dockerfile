FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
ARG GITLEAKS_VERSION=8.21.2
RUN apt-get update && apt-get install -y --no-install-recommends git curl && rm -rf /var/lib/apt/lists/* \
 && curl -sSL https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz \
    | tar -xz -C /usr/local/bin gitleaks
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY rulepack ./rulepack
# Pin Playwright to the version whose Chromium ships in the base image
RUN pip install --no-cache-dir . "playwright==1.49.0"
ENV DPDP_RULEPACK=/app/rulepack DPDP_DB=/data/dpdp-guard.db PORT=8000
EXPOSE 8000
RUN mkdir -p /data && chmod 777 /data
CMD ["sh", "-c", "uvicorn dpdp_guard.app:app --host 0.0.0.0 --port ${PORT}"]
