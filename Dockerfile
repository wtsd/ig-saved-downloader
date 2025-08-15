# Dockerfile for Instagram Saved Downloader
FROM python:3.11-slim

# Workdir
WORKDIR /app

# Dependencies for Playwright Chromium
RUN pip install --no-cache-dir playwright==1.46.0 &&     python -m playwright install --with-deps chromium

# Copy app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY ig_saved_downloader.py /app/ig_saved_downloader.py

# Data directory for auth & outputs
RUN mkdir -p /app/data

# Default command (adjust via docker run if desired)
CMD ["python", "ig_saved_downloader.py", "--headless", "--max-posts", "500", "--sleep", "1.5"]
