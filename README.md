# Instagram Saved Downloader (Playwright, Docker, CSV/JSON Index)

> **Heads up:** Instagram has no official API to bulk-download your **Saved** posts. Automated scraping may violate Instagram’s Terms of Use and could risk your account. Use for personal/offline purposes only and respect copyrights.

This tool lets **you** log in interactively in a real browser (no passwords handled by the script), then downloads images/videos from your **Saved → All posts** feed. It saves media into a structured folder and writes both **CSV** and **JSON** indexes. It can run **locally** or inside **Docker** (after you export an authenticated session).

## Features

- ✅ Interactive login (local run) — you authenticate yourself in a real Chromium window
- ✅ Downloads images & reels (video) from your *Saved* feed
- ✅ CSV (`data/index.csv`) & JSON (`data/index.json`) indexes
- ✅ Resumable via `data/seen.json` (tracks processed posts by shortcode)
- ✅ CLI flags to control max posts, throttling, headless mode, and paths
- ✅ Dockerized for consistent runs (reuses an auth session file you created locally)

---

## Quick start (local)

1) **Python env**

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
```

2) **Install deps**

```bash
pip install -r requirements.txt
python -m playwright install
```

3) **Login (one time)**

```bash
python ig_saved_downloader.py --login
```

A Chromium window opens, and the script navigates to **instagram.com/saved**. Log in (including 2FA). Once the Saved page loads, the session is saved to `data/ig_storage_state.json` and the app exits.

4) **Download**

```bash
python ig_saved_downloader.py --max-posts 200 --sleep 1.2
```

Media will be stored in `data/downloads/instagram_saved/<shortcode>/`.
Indexes will be written to `data/index.csv` and `data/index.json`.

> Tip: Run `python ig_saved_downloader.py --help` to see all options.

---

## Docker usage

Docker is great for repeatable, unattended runs. Because Docker usually can’t show a GUI on your machine, do a **local login first** to create the session file:

```bash
# one-time local login to create the storage state file
python ig_saved_downloader.py --login
```

Now build and run the container, **mounting the `./data` directory** so the container can reuse your auth and store outputs:

```bash
# build
docker build -t ig-saved-downloader .

# run (headless), mounting ./data to /app/data
docker run --rm -it -v "$PWD/data:/app/data" ig-saved-downloader   python ig_saved_downloader.py --headless --max-posts 500 --sleep 1.5
```

If you prefer `docker compose`, a sample `docker-compose.yml` is provided:

```bash
docker compose up --build
```

This mounts `./data` into the container and runs the downloader. Adjust the command in the compose file if you like.

---

## CLI options

```text
usage: ig_saved_downloader.py [-h] [--login] [--dry-run] [--headless]
                              [--max-posts N] [--sleep SECONDS]
                              [--out-dir PATH] [--storage-state PATH]
                              [--csv-index PATH] [--json-index PATH]
                              [--no-resume]

optional arguments:
  --login               Open a browser for you to log in, save session, then exit.
  --dry-run             Only list Saved post URLs, do not download.
  --headless            Run Chromium headless (use only after you have a saved session).
  --max-posts N         Limit number of Saved posts to process. Default: 5000.
  --sleep SECONDS       Throttle between posts. Default: 0.8
  --out-dir PATH        Output directory (default: data/downloads/instagram_saved).
  --storage-state PATH  Playwright storage state JSON (default: data/ig_storage_state.json).
  --csv-index PATH      CSV index file (default: data/index.csv).
  --json-index PATH     JSON index file (default: data/index.json).
  --no-resume           Ignore data/seen.json and reprocess posts.
```

---

## Notes & Caveats

- **Terms & Risk**: Automated scraping can violate Instagram’s Terms of Use. You assume all risk.
- **Carousels**: The script reliably grabs the first `og:image`/`og:video`. It also attempts to step through carousels to capture additional slides.
- **Reels**: Prefer `og:video` downloads.
- **Throttling**: If you get rate-limited, raise `--sleep` to `2–3` seconds.
- **Private accounts**: Only downloads from posts you can view.
- **Session**: The session is stored at `data/ig_storage_state.json`. Delete it if you need to re-authenticate.

---

## Repository layout

```
ig-saved-downloader/
├─ ig_saved_downloader.py     # main script (CLI)
├─ requirements.txt
├─ docker-compose.yml
├─ Dockerfile
├─ scripts/
│  ├─ run_local.sh            # convenience: activate venv, run
│  └─ run_docker.sh           # convenience: build & run with volume mount
├─ data/                      # auto-created
│  ├─ ig_storage_state.json   # your auth session (created by --login)
│  ├─ seen.json               # processed shortcodes
│  ├─ index.csv               # CSV index
│  └─ index.json              # JSON index
└─ README.md
```

---

## Troubleshooting

- **Login loops or timeout**: Re-run `--login`, ensure you reach the Saved page after authenticating.
- **Nothing downloads**: Make sure you actually have items in **Saved → All posts**. Also try both `/saved` and `/saved/all-posts` URLs.
- **Docker can’t see your Saved**: Ensure `data/ig_storage_state.json` exists and is mounted into the container at `/app/data/ig_storage_state.json`.
- **Carousel misses slides**: This can happen when selectors change. It will still download the primary media via OpenGraph tags.
