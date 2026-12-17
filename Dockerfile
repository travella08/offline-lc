# Offline LeetCode: build this while you have internet. After that it runs with no network.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir sortedcontainers

WORKDIR /app

# Problems: clone doocs/leetcode and keep only what the app needs (statements, Python solutions, images).
RUN git clone --depth 1 https://github.com/doocs/leetcode.git /app/leetcode \
    && cd /app/leetcode \
    && find . -mindepth 1 -maxdepth 1 ! -name solution -exec rm -rf {} + \
    && find solution -type f ! -name README_EN.md ! -name Solution.py ! -path "*/images/*" -delete

COPY lcparse.py runner.py indexer.py server.py /app/
COPY static /app/static

# Parse every problem and check the grader against each one (a few minutes).
RUN python indexer.py /app/leetcode /app/data/index.json

ENV LC_HOST=0.0.0.0 LC_PORT=8080 LC_REPO=/app/leetcode LC_DATA=/app/data LC_USER=/app/user
VOLUME /app/user
EXPOSE 8080
CMD ["python", "-u", "server.py"]
