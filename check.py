#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Filter playlist keeping only working HLS streams.

Input:  zabava-clean.m3u, zabava-lite.m3u (Челябинск, Федеральные, Доп. федеральные,
        тематические группы, Rutube, Региональные)
Output: zabava-clean-working.m3u, zabava-lite-working.m3u (порядок и группы сохраняются)

A stream is considered working if:
  - playlist URL returns HTTP 200 and starts with #EXTM3U
  - if it is a master playlist, first variant playlist also returns #EXTM3U with #EXTINF
  - first media segment is reachable (HTTP 200/206, non-empty)
  - it is not in EXCLUDED_IDS (streams that return 404 from Russian networks,
    but sometimes HTTP 200 from GitHub's US runners)
  - streams in FORCE_KEEP_IDS and all URLs from ngrch-extra.m3u are kept
    (geo-blocked or flaky from GitHub's US runners, but they work from Russian
    networks and were verified locally)
"""
import concurrent.futures
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
JOBS = [
    ("zabava-clean.m3u", "zabava-clean-working.m3u"),
    ("zabava-lite.m3u", "zabava-lite-working.m3u"),
]
UA = "HlsWinkPlayer"
TIMEOUT = 15
WORKERS = 16

# Dead from Russian networks (confirmed locally with check-zabava.ps1), although
# GitHub Actions runners in the US sometimes receive HTTP 200 for these paths.
EXCLUDED_IDS = {
    "CH_STV24HD",
    "CH_KRYM1",
    "CH_MILLET",
    "CH_PERVIJSEVASTOPOL",
    "CH_NTSHD",
    "CH_STVHD",
    "CH_EVPATORIATVHD",
    "CH_TRK555HD",
    "CH_R01_1GORODSKOY",
    "CH_R04_OTT_ARKTIKA24_URAL_YNF",
    "CH_R05_KAMINTV",
    "CH_R01_ULPRAVDA",
}

# Rutube streams that work from Russian networks (verified locally with
# check-zabava.ps1) but fail from GitHub Actions runners in the US.
FORCE_KEEP_IDS = {
    "d1dff14680d4c84e27908983375f7e89",  # МузСоюз
    "60b73481dcc9880850f22690142c8d17",  # Record Megamix
    "9ae8e8a6dc58bdad66190475f9872ecd",  # Rutube TV
}

EXTRA_FILE = HERE / "ngrch-extra.m3u"


def load_ngrch_urls():
    """All ngrch-extra.m3u streams are curated and verified locally in Russia
    (check-zabava.ps1), but US runners geo-block or flakily drop part of them."""
    if not EXTRA_FILE.exists():
        return set()
    urls = set()
    for raw in EXTRA_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line.startswith(("http://", "https://")):
            urls.add(line)
    return urls


NGRCH_URLS = load_ngrch_urls()


def http_get(url, headers=None, timeout=TIMEOUT, limit=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = resp.status
        data = resp.read(limit if limit else 1024 * 1024)
        return status, data


def first_uri(text):
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        return line
    return None


def check_stream(url):
    if any(f"/{cid}/" in url for cid in EXCLUDED_IDS):
        return False
    if "bl.rutube.ru/" in url and any(f"/{fid}/" in url for fid in FORCE_KEEP_IDS):
        return True
    if url in NGRCH_URLS:
        return True
    try:
        status, data = http_get(url)
        if status != 200:
            return False
        body = data.decode("utf-8", "replace").lstrip("\ufeff \t\r\n")
        if not body.startswith("#EXTM3U"):
            return False
        playlist_url = url
        if "#EXTINF" not in body:
            variant = first_uri(body)
            if not variant:
                return False
            playlist_url = urllib.parse.urljoin(url, variant)
            status, data = http_get(playlist_url)
            if status != 200:
                return False
            body = data.decode("utf-8", "replace").lstrip("\ufeff \t\r\n")
            if not body.startswith("#EXTM3U") or "#EXTINF" not in body:
                return False
        segment = first_uri(body)
        if not segment:
            return False
        seg_url = urllib.parse.urljoin(playlist_url, segment)
        status, data = http_get(seg_url, headers={"Range": "bytes=0-2047"}, timeout=TIMEOUT)
        return status in (200, 206) and len(data) > 0
    except Exception:
        return False


def parse(text):
    header, entries = [], []
    cur = None
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if line.startswith("#EXTM3U"):
            header.append(line)
        elif line.startswith("#EXTINF"):
            if cur is not None:
                cur["extra"].append(line)
                continue
            m = re.search(r'group-title="([^"]*)"', line)
            cur = {
                "name": line.rsplit(",", 1)[-1].strip(),
                "group": m.group(1) if m else "",
                "extinf": line,
                "extra": [],
                "url": "",
            }
        elif cur is not None and (line.startswith("#EXTVLCOPT") or line.startswith("#KODIPROP")):
            cur["extra"].append(line)
        elif cur is not None and re.match(r"^https?://", line):
            cur["url"] = line.strip()
            entries.append(cur)
            cur = None
    return header, entries


def process(src_name, dst_name):
    src = HERE / src_name
    dst = HERE / dst_name
    if not src.exists():
        print(f"skip {src_name}: not found")
        return
    header, entries = parse(src.read_text(encoding="utf-8-sig"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(check_stream, [e["url"] for e in entries]))
    kept = [e for e, ok in zip(entries, results) if ok]
    out = list(header)
    for e in kept:
        out.append(e["extinf"])
        out.extend(e["extra"])
        out.append(e["url"])
    content = "\n".join(out) + "\n"
    old = dst.read_text(encoding="utf-8") if dst.exists() else None
    changed = old != content
    if changed:
        dst.write_text(content, encoding="utf-8", newline="\n")
    print(f"{src_name}: {len(entries)} checked, {len(kept)} working, {len(entries) - len(kept)} failed"
          + (" (updated)" if changed else " (no changes)"))


def main():
    for src, dst in JOBS:
        process(src, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
