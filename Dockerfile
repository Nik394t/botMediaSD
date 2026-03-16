# Python 3.11 slim base
FROM python:3.11-slim

# Better runtime defaults
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Workdir
WORKDIR /app

# Optional: timezone data (so TZ=Europe/Moscow works system-wide if needed)
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy project files
COPY . .

# Ensure data/config dirs exist (even if mounted by volumes)
RUN mkdir -p /app/data /app/config

# Run bot (unbuffered logs)
CMD ["python", "-u", "bot.py"]