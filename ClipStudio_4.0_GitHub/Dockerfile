FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CLIP_HOST=0.0.0.0 \
    CLIP_PORT=8765 \
    CLIP_NO_BROWSER=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libglib2.0-0 libgl1 libgomp1 ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*

# Deno permite a yt-dlp ejecutar el JavaScript que YouTube necesita.
RUN curl -fsSL https://deno.land/install.sh | sh
ENV PATH="/root/.deno/bin:${PATH}"

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --upgrade pip && pip install -r requirements.txt
COPY . .

RUN mkdir -p /app/jobs
EXPOSE 8765
CMD ["python", "app.py"]
