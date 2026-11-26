FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    nut-server \
    nut-client \
    curl \
    && rm -rf /var/lib/apt/lists/*

ENV TZ=UTC

WORKDIR /app
# "energy-cost" is a named build context; docker-compose.yml points it at ../energy-cost.
COPY --from=energy-cost pyproject.toml /opt/energy-cost/pyproject.toml
COPY --from=energy-cost src /opt/energy-cost/src
COPY pyproject.toml /app/pyproject.toml
COPY src /app/src
COPY nut /app/nut
RUN pip install --no-cache-dir /opt/energy-cost .

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

VOLUME ["/data"]
EXPOSE 5001
CMD ["/entrypoint.sh"]
