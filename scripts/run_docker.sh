#!/usr/bin/env bash
set -euo pipefail

# Build image
docker build -t ig-saved-downloader .

# Ensure data dir exists
mkdir -p data

echo "If you haven't already, run a local login first:"
echo "    python ig_saved_downloader.py --login"
echo

# Run (headless) with volume mount
docker run --rm -it -v "$PWD/data:/app/data" ig-saved-downloader   python ig_saved_downloader.py --headless --max-posts 500 --sleep 1.5
