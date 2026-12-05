# grokmap MCP server in a container. Build it, then mount the repository you want to inspect:
#   docker build -t grokmap-mcp .
#   docker run -i --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" grokmap-mcp
# --user runs it as you, so the blame cache it keeps in /repo/.git/grokmap stays yours. The base
# image is pinned by digest (the multi-arch index of python:3.12-slim); Dependabot (docker
# ecosystem) bumps tag and digest together.
FROM python:3.15-slim@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory /repo \
    && useradd --create-home --uid 10001 grokmap
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[mcp]"
USER grokmap
WORKDIR /repo
ENTRYPOINT ["grokmap-mcp"]
