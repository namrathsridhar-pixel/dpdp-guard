FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
ARG GITLEAKS_VERSION=8.21.2
ARG GITLEAKS_SHA256=5bc41815076e6ed6ef8fbecc9d9b75bcae31f39029ceb55da08086315316e3ba
RUN apt-get update && apt-get install -y --no-install-recommends git curl && rm -rf /var/lib/apt/lists/* \
 && curl -sSLo /tmp/gitleaks.tgz https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz \
 && echo "${GITLEAKS_SHA256}  /tmp/gitleaks.tgz" | sha256sum -c - \
 && tar -xzf /tmp/gitleaks.tgz -C /usr/local/bin gitleaks && rm /tmp/gitleaks.tgz
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY rulepack ./rulepack
# Pin Playwright to the version whose Chromium ships in the base image
RUN pip install --no-cache-dir . "playwright==1.49.0"
ENV DPDP_RULEPACK=/app/rulepack DPDP_DB=/data/dpdp-guard.db PORT=8000
EXPOSE 8000
# The app runs as an ordinary user, never as root: the pages and repositories that are scanned come from other people.
# docker-start.sh gives /data to that user and then drops its own rights.
COPY docker-start.sh /usr/local/bin/docker-start.sh
RUN mkdir -p /data /home/guard && chown 1000:1000 /data /home/guard && chmod 700 /data && chmod 755 /usr/local/bin/docker-start.sh
ENV HOME=/home/guard
ENTRYPOINT ["docker-start.sh"]
CMD ["sh", "-c", "uvicorn dpdp_guard.app:app --host 0.0.0.0 --port ${PORT}"]
