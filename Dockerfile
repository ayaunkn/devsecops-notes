# Images de base épinglées par digest (immuable). Dependabot propose les mises à jour.
# --- Étape 1 : construction des dépendances ---
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# --- Étape 2 : image finale minimale, sans outils de build ---
FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 appuser
WORKDIR /home/appuser
COPY --from=builder /install /usr/local
COPY --chown=appuser:appuser app/ ./app/
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"]
# --preload : l'app (et la création des tables) est chargée une seule fois, avant les workers
CMD ["gunicorn", "--preload", "--bind", "0.0.0.0:8000", "--workers", "2", "app.main:app"]
