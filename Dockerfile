# Ratchet in a container. Offline by default (scripted model); pass API keys with --env-file.
#   docker build -t ratchet .
#   docker run --rm ratchet demo
#   docker run --rm --env-file .env -v "$PWD/.ratchet:/work/.ratchet" ratchet eval --provider anthropic --max-cost 1
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
RUN uv build --wheel --out-dir /dist

FROM python:3.12-slim
COPY --from=build /dist /dist
RUN pip install --no-cache-dir "$(ls /dist/*.whl)[all]" && rm -rf /dist \
    && useradd --create-home ratchet
USER ratchet
WORKDIR /work
ENV RATCHET_HOME=/work/.ratchet
ENTRYPOINT ["ratchet"]
CMD ["--help"]
