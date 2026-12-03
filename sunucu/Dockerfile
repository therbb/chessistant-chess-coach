# Satranç Koçluk Defteri: "Yeni oyunları çek" servisi (server.py) + Stockfish
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends stockfish \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir chess==1.11.2
ENV STOCKFISH_PATH=/usr/games/stockfish PYTHONUNBUFFERED=1
WORKDIR /app
CMD ["python", "server.py"]
