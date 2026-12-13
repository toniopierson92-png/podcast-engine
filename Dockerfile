# Image du serveur de podcasts IA (phase 2).
# La clé GEMINI_API_KEY et PODCAST_ADMIN_TOKEN sont fournies à l'exécution, jamais dans l'image.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY podcast_engine ./podcast_engine
RUN pip install --no-cache-dir ".[server]"

RUN useradd --create-home podcast && mkdir /data && chown podcast /data
USER podcast
VOLUME ["/data"]
EXPOSE 8000

CMD ["python", "-m", "podcast_engine", "serve", "--host", "0.0.0.0", "--port", "8000", "--data-dir", "/data"]
