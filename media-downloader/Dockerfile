FROM python:3.11-slim

WORKDIR /app

# Installiere FFmpeg fuer saubere MP3-Extraktion und Video-Remuxing
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Cache-Bust: aendert sich YTDLP_REFRESH (Datum), wird yt-dlp neu installiert.
# Ohne das bliebe yt-dlp im Docker-Cache auf altem Stand und Downloads brechen irgendwann.
ARG YTDLP_REFRESH=0
RUN echo "yt-dlp refresh: ${YTDLP_REFRESH}" && pip install --no-cache-dir -U yt-dlp

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
