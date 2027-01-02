# For hosting RepoRound online (Render, Railway...). On your laptop you don't need this.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY reporound/ reporound/
RUN pip install --no-cache-dir ".[pdf]"
ENV REPOROUND_PUBLIC=1 HOST=0.0.0.0 PORT=8090 REPOROUND_DATA=/app/data
EXPOSE 8090
CMD ["reporound", "web", "--no-browser"]
