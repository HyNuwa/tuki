FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgomp1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir \
    "rapidocr==3.10.1" \
    "onnxruntime==1.32.0" \
    "pillow==13.0.0" \
    "opencv-python-headless==5.1.0.95" \
    "numpy==2.5.5" \
    "pyclipper==1.4.0" \
    "shapely==2.2.0" \
    "PyYAML==6.0.5" \
    "omegaconf==2.4.0" \
    "colorlog==6.12.0" \
    "tqdm==4.70.2" \
    "requests==2.34.2" \
    "six==1.17.0"

RUN useradd --create-home --shell /usr/sbin/nologin worker
WORKDIR /app

COPY --chown=worker:worker apps/ocr-worker/tuki_ocr /app/tuki_ocr
COPY --chown=worker:worker apps/ocr-worker/worker_cli.py /app/worker_cli.py

USER worker
ENV PYTHONPATH=/app

ENTRYPOINT ["python", "-B", "/app/worker_cli.py"]
