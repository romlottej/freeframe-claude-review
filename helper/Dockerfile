FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg openssh-client && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir fastapi==0.168.3 uvicorn==0.58.0 httpx==0.29.0 pillow==13.0.0 \
 && useradd -u 1000 -m app
WORKDIR /app
COPY helper/*.py ./
COPY cli/ffclient.py cli/links.py ./
USER app
ENV HOME=/home/app
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
