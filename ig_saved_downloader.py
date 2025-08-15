import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Set, Dict, List, Optional
from urllib.parse import urlparse

import requests
from tqdm import tqdm
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

DEFAULT_STORAGE_STATE = "data/ig_storage_state.json"
DEFAULT_OUT_DIR = Path("data/downloads/instagram_saved")
DEFAULT_SEEN_FILE = Path("data/seen.json")
DEFAULT_CSV_INDEX = Path("data/index.csv")
DEFAULT_JSON_INDEX = Path("data/index.json")

SAVED_URLS = [
    "https://www.instagram.com/saved/",
    "https://www.instagram.com/saved/all-posts/"
]

HEADERS = {"User-Agent": "Mozilla/5.0"}


def ensure_dirs(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir.parent.mkdir(parents=True, exist_ok=True)  # ensure data/ exists
    DEFAULT_SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)


def load_seen(seen_file: Path) -> Set[str]:
    if seen_file.exists():
        try:
            return set(json.loads(seen_file.read_text()))
        except Exception:
            return set()
    return set()


def save_seen(seen: Set[str], seen_file: Path):
    seen_file.write_text(json.dumps(sorted(seen), indent=2))


def filename_from_url(url: str) -> str:
    p = urlparse(url)
    base = os.path.basename(p.path).split("?")[0]
    if not base:
        base = re.sub(r"[^a-zA-Z0-9]+", "_", p.netloc) + ".bin"
    return base


def media_type_from_filename(fn: str) -> str:
    f = fn.lower()
    if f.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return "image"
    if f.endswith((".mp4", ".mov", ".m4v", ".webm")):
        return "video"
    return "unknown"


def download(url: str, dest_dir: Path) -> Path:
    fn = filename_from_url(url)
    dest = dest_dir / fn
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    with requests.get(url, stream=True, headers=HEADERS, timeout=60) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 14):
                if chunk:
                    f.write(chunk)
    return dest


def wait_for_login(page):
    print("\nA browser window is open. Log in to Instagram (including 2FA).")
    print("I will proceed once your Saved page becomes reachable.\n")
    for _ in range(240):  # ~240 seconds
        try:
            page.goto("https://www.instagram.com/saved/", wait_until="domcontentloaded", timeout=30000)
            links = page.locator('a[href*="/p/"], a[href*="/reel/"]').count()
            if links > 0:
                return
        except PWTimeout:
            pass
        time.sleep(1)
    raise RuntimeError("Login timeout. Please rerun and try again.")


def collect_post_urls(page, max_scrolls=200, min_new_per_scroll=2) -> List[str]:
    seen = set()
    stable_loops = 0
    last_len = 0

    # hit both possible URLs
    loaded = False
    for saved_url in SAVED_URLS:
        try:
            page.goto(saved_url, wait_until="domcontentloaded", timeout=45000)
            loaded = True
            break
        except PWTimeout:
            continue
    if not loaded:
        raise RuntimeError("Could not open the Saved page. Are you logged in?")

    for _ in range(max_scrolls):
        anchors = page.locator('a[href*="/p/"], a[href*="/reel/"]')
        count = anchors.count()
        for idx in range(count):
            href = anchors.nth(idx).get_attribute("href") or ""
            if href.startswith("/"):
                href = "https://www.instagram.com" + href
            if "/p/" in href or "/reel/" in href:
                href = href.split("?")[0]
                seen.add(href)

        page.evaluate("window.scrollBy(0, document.body.scrollHeight);")
        page.wait_for_timeout(1200)

        if len(seen) - last_len < min_new_per_scroll:
            stable_loops += 1
        else:
            stable_loops = 0
        last_len = len(seen)

        if stable_loops >= 4:
            break

    return sorted(seen)


def get_og_content(page, prop):
    sel = f'meta[property="{prop}"]'
    if page.locator(sel).count() > 0:
        return page.locator(sel).first.get_attribute("content")
    return None


def try_collect_carousel_current_src(page) -> Optional[str]:
    imgs = page.locator("article img")
    if imgs.count() > 0:
        src = imgs.last.get_attribute("src")
        if src and "data:image" not in src:
            return src
    vids = page.locator("article video")
    if vids.count() > 0:
        vsrc = vids.last.get_attribute("src")
        if vsrc:
            return vsrc
    return None


def step_carousel_next(page) -> bool:
    candidates = [
        'button[aria-label="Next"]',
        'button[aria-label="Next post"]',
        'svg[aria-label="Next"]',
    ]
    for c in candidates:
        if page.locator(c).count() > 0:
            try:
                page.locator(c).first.click(timeout=1500)
                page.wait_for_timeout(700)
                return True
            except PWTimeout:
                pass
    try:
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(600)
        return True
    except Exception:
        return False


def shortcode_from_url(url: str) -> str:
    m = re.search(r"/(p|reel)/([^/?#]+)/?", url)
    return m.group(2) if m else re.sub(r"[^a-zA-Z0-9]+", "_", url)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_indexes(rows: List[Dict], csv_path: Path, json_path: Path):
    # Merge with existing
    existing_rows = []
    keyset = set()
    if json_path.exists():
        try:
            existing_rows = json.loads(json_path.read_text())
        except Exception:
            existing_rows = []
    for r in existing_rows:
        keyset.add((r.get("shortcode"), r.get("media_file")))

    new_rows = []
    for r in rows:
        key = (r.get("shortcode"), r.get("media_file"))
        if key not in keyset:
            keyset.add(key)
            new_rows.append(r)

    # Write JSON (all rows = existing + new)
    all_rows = existing_rows + new_rows
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(all_rows, indent=2))

    # Write CSV (full rewrite)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["timestamp", "shortcode", "post_url", "media_url", "media_file", "media_type"]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in all_rows:
            writer.writerow({
                "timestamp": r.get("timestamp", ""),
                "shortcode": r.get("shortcode", ""),
                "post_url": r.get("post_url", ""),
                "media_url": r.get("media_url", ""),
                "media_file": r.get("media_file", ""),
                "media_type": r.get("media_type", ""),
            })


def scrape_post(page, post_url: str, dest_dir: Path) -> List[Dict]:
    """
    Visit a post URL and download its media.
    Returns a list of index rows for downloaded files.
    """
    rows = []
    try:
        page.goto(post_url, wait_until="domcontentloaded", timeout=45000)
    except PWTimeout:
        return rows

    og_img = get_og_content(page, "og:image")
    og_vid = get_og_content(page, "og:video")
    sc = shortcode_from_url(post_url)

    seen_srcs = set()
    for src in [og_img, og_vid]:
        if src:
            try:
                dest = download(src, dest_dir)
                rows.append({
                    "timestamp": now_iso(),
                    "shortcode": sc,
                    "post_url": post_url,
                    "media_url": src,
                    "media_file": str(dest),
                    "media_type": media_type_from_filename(dest.name),
                })
                seen_srcs.add(src)
            except Exception:
                pass

    # Try carousel stepping
    for _ in range(10):
        if not step_carousel_next(page):
            break
        src = try_collect_carousel_current_src(page)
        if src and src not in seen_srcs:
            try:
                dest = download(src, dest_dir)
                rows.append({
                    "timestamp": now_iso(),
                    "shortcode": sc,
                    "post_url": post_url,
                    "media_url": src,
                    "media_file": str(dest),
                    "media_type": media_type_from_filename(dest.name),
                })
                seen_srcs.add(src)
            except Exception:
                pass

    return rows


def do_login(storage_state: Path, headless: bool):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=str(storage_state) if storage_state.exists() else None)
        page = context.new_page()
        wait_for_login(page)
        context.storage_state(path=str(storage_state))
        browser.close()
    print(f"Saved storage state to {storage_state}")


def do_list(storage_state: Path, headless: bool):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=str(storage_state) if storage_state.exists() else None)
        page = context.new_page()
        # if not logged in, wait
        try:
            page.goto("https://www.instagram.com/saved/", wait_until="domcontentloaded", timeout=30000)
        except PWTimeout:
            print("Not logged in; attempting login flow...")
            wait_for_login(page)
            context.storage_state(path=str(storage_state))

        urls = collect_post_urls(page)
        browser.close()
    print("\\nSaved post URLs:")
    for u in urls:
        print(u)
    print(f"\\nTotal: {len(urls)}")


def do_download(storage_state: Path, out_dir: Path, seen_file: Path, csv_index: Path, json_index: Path,
                headless: bool, max_posts: int, sleep_between: float, resume: bool):
    ensure_dirs(out_dir)
    seen = load_seen(seen_file) if resume else set()

    all_rows: List[Dict] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=str(storage_state) if storage_state.exists() else None)
        page = context.new_page()

        # Ensure logged in
        try:
            page.goto("https://www.instagram.com/saved/", wait_until="domcontentloaded", timeout=30000)
        except PWTimeout:
            print("Not logged in; attempting login flow...")
            wait_for_login(page)
            context.storage_state(path=str(storage_state))

        print("Collecting Saved post URLs (scrolling)…")
        urls = collect_post_urls(page)
        print(f"Found ~{len(urls)} post URLs in Saved.")

        dl_count = 0
        progress = tqdm(urls[:max_posts], desc="Downloading")
        for post_url in progress:
            sc = shortcode_from_url(post_url)
            if sc in seen:
                progress.set_postfix_str(f"skip {sc}")
                continue

            dest_dir = out_dir / sc
            dest_dir.mkdir(parents=True, exist_ok=True)

            rows = scrape_post(page, post_url, dest_dir)
            if rows:
                dl_count += len(rows)
                seen.add(sc)
                save_seen(seen, seen_file)
                all_rows.extend(rows)
                progress.set_postfix_str(f"{sc} (+{len(rows)})")
            else:
                progress.set_postfix_str(f"{sc} (0)")

            time.sleep(sleep_between)

        browser.close()

    if all_rows:
        write_indexes(all_rows, csv_index, json_index)
    print(f"\\nDone. Downloaded {dl_count} media files into {out_dir.resolve()}.")
    print(f"Indexes: {csv_index} , {json_index}")


def main():
    ap = argparse.ArgumentParser(description="Download Instagram Saved media (images/reels) with CSV/JSON index.")
    ap.add_argument("--login", action="store_true", help="Open a browser for you to log in, save session, then exit.")
    ap.add_argument("--dry-run", action="store_true", help="Only list Saved post URLs, do not download.")
    ap.add_argument("--headless", action="store_true", help="Run Chromium headless (use after session is saved).")
    ap.add_argument("--max-posts", type=int, default=5000, help="Limit number of Saved posts to process.")
    ap.add_argument("--sleep", type=float, default=0.8, help="Throttle (seconds) between posts.")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for downloads.")
    ap.add_argument("--storage-state", type=Path, default=Path(DEFAULT_STORAGE_STATE), help="Playwright storage state JSON.")
    ap.add_argument("--csv-index", type=Path, default=DEFAULT_CSV_INDEX, help="CSV index file path.")
    ap.add_argument("--json-index", type=Path, default=DEFAULT_JSON_INDEX, help="JSON index file path.")
    ap.add_argument("--no-resume", action="store_true", help="Ignore seen.json and reprocess posts.")

    args = ap.parse_args()

    if args.login:
        do_login(args.storage_state, headless=False)
        return

    if args.dry_run:
        do_list(args.storage_state, headless=args.headless)
        return

    do_download(
        storage_state=args.storage_state,
        out_dir=args.out_dir,
        seen_file=DEFAULT_SEEN_FILE,
        csv_index=args.csv_index,
        json_index=args.json_index,
        headless=args.headless,
        max_posts=args.max_posts,
        sleep_between=args.sleep,
        resume=not args.no_resume,
    )


if __name__ == "__main__":
    main()
