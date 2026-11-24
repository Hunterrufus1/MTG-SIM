# One image for the API and the workers: Python backend plus the Forge engine bridge.
# Build: docker build -t mtgsim .      (the Forge stage takes ~10 minutes the first time, then it's cached)

FROM maven:3.9-eclipse-temurin-17 AS engine
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY forge forge
COPY scripts/build-forge.sh scripts/build-forge.sh
RUN scripts/build-forge.sh /src/.forge
COPY engine-bridge engine-bridge
RUN cd engine-bridge && mvn -q -B -DskipTests package

FROM eclipse-temurin:17-jre-noble
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/pyproject.toml backend/alembic.ini ./
COPY backend/app app
COPY backend/alembic alembic
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir .
COPY data /data
COPY --from=engine /src/engine-bridge/target/engine-bridge.jar /opt/mtgsim/engine-bridge.jar
COPY --from=engine /src/.forge/forge-gui/res /opt/forge-gui/res
ENV PATH=/venv/bin:$PATH \
    MTGSIM_BRIDGE_JAR=/opt/mtgsim/engine-bridge.jar \
    MTGSIM_FORGE_ASSETS=/opt/forge-gui \
    MTGSIM_STORAGE_DIR=/storage
VOLUME /storage
EXPOSE 8000
CMD ["mtgsim", "api", "--host", "0.0.0.0", "--port", "8000"]
