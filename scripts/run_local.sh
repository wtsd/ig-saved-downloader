#!/usr/bin/env bash
set -euo pipefail

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
python -m playwright install

mkdir -p data

echo "Choose a mode:"
select opt in "Login (interactive)" "Download (headless, requires saved session)" "Dry run (list URLs)" "Quit"; do
  case $REPLY in
    1) python ig_saved_downloader.py --login; break;;
    2) python ig_saved_downloader.py --headless --max-posts 500 --sleep 1.5; break;;
    3) python ig_saved_downloader.py --dry-run; break;;
    4) exit 0;;
    *) echo "Invalid";;
  esac
done
