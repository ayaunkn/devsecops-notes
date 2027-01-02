# Images de base épinglées par digest (immuable). Dependabot propose les mises à jour.
# --- Étape 1 : construction des dépendances ---
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# --- Étape 2 : image finale minimale, sans outils de build ---
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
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
