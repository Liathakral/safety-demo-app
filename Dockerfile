FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/model-cache

WORKDIR /srv

# CPU-only PyTorch keeps the image independent of NVIDIA/CUDA host drivers.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision

# Install application dependencies separately so model runtime changes are cached.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY samples ./samples

# The model cache is mounted at runtime; keep the image runnable as a non-root user.
RUN useradd --create-home appuser && mkdir -p /model-cache && chown -R appuser /srv /model-cache
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
