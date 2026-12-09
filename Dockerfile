# ForestWatch Orbital — one image, two roles (web app / background worker); see docker-compose.yml.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FORESTWATCH_HOME=/data/workspace \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
WORKDIR /app

COPY requirements-deploy.txt .
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-deploy.txt

COPY app.py config.yaml ./
COPY components components
COPY ui ui
COPY pipeline pipeline
COPY models/__init__.py models/unet.py models/
COPY src src
COPY tools tools

# The trained checkpoint is mounted at /app/models/checkpoint (not baked into the image),
# and saved forests live on the /data volume.
RUN useradd --create-home --uid 1000 forest && mkdir -p /data/workspace && chown -R forest /data
USER forest
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
