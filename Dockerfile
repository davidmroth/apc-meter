FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    nut-server \
    nut-client \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY src /app/src
COPY nut /app/nut
RUN pip install --no-cache-dir .

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 5001
CMD ["/entrypoint.sh"]
