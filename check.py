#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Daily availability check for zabava-lite.m3u.

Playlist structure (always 1000 channels, in this group order):
  - «Основные» — never moved, even if a stream is unavailable;
  - thematic folders («Познавательные», «Кино и сериалы», ...,
    «Региональные») — channels keep their original folder;
  - «Дополнительные» — the rest of the channels;
  - «Временная» — unavailable channels; they stay there forever.

Each run checks every stream:
  - unavailable in any group except «Основные» -> moved to «Временная»;
  - channels in «Временная» never return, even if they become available again;
  - available channels keep their current folder;
  - «Основные» always stay in «Основные».

Also writes zabava-lite-working.m3u (all channels except «Временная»).
"""
import concurrent.futures
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
SRC = HERE / "zabava-lite.m3u"
WORKING = HERE / "zabava-lite-working.m3u"
UA = "HlsWinkPlayer"
TIMEOUT = 20
WORKERS = 16
ATTEMPTS = 4
EXPECTED_TOTAL = 1000
GROUPS = (
    "Основные",
    "Познавательные",
    "Кино и сериалы",
    "Развлекательные",
    "Детские",
    "Информационные",
    "Спортивные",
    "Rutube",
    "Региональные",
    "Дополнительные",
    "Временная",
)
RANK = {name: idx for idx, name in enumerate(GROUPS)}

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
    "CH_R03_NVC_OTT",
    "CH_R28_AOT",
    "CH_R28_GOROD24",
    "CH_R01_VOTTV",
}

# Rutube streams that work from Russian networks (verified locally with
# check-zabava.ps1) but fail from GitHub Actions runners in the US.
FORCE_KEEP_IDS = {
    "d1dff14680d4c84e27908983375f7e89",  # МузСоюз
    "60b73481dcc9880850f22690142c8d17",  # Record Megamix
    "9ae8e8a6dc58bdad66190475f9872ecd",  # Rutube TV
    "3053eeaecc60e0adef57b81d3498fdd0",  # ВЕТТА 24
}

# Known dead from Russian networks (local check-zabava.ps1): these either are
# geo-DNS-blocked in Russia (stitch.teletarget.ru) or dead only in RU, while US
# GitHub runners may still get HTTP 200. Never restore them from «Временная».
DEAD_URLS = {
    "https://stitch.teletarget.ru/api/v1/hls/504/135/index.m3u8",
    "https://stitch.teletarget.ru/vintera/terra/index.m3u8",
    "http://stitch.teletarget.ru/api/v1/hls/vintera/neplaneta/index.m3u8",
    "http://stitch.teletarget.ru/vintera/flighttv/index.m3u8",
    "http://stitch.teletarget.ru/vintera/aquatv/index.m3u8",
    "https://stitch.teletarget.ru/peerstv/joycook/index.m3u8",
    "https://stitch.teletarget.ru/vintera/kinomenu/index.m3u8",
    "https://stitch.teletarget.ru/vintera/movieseason/index.m3u8",
    "http://stitch.teletarget.ru/vintera/sovietmovie/index.m3u8",
    "https://stitch.teletarget.ru/vintera/motodrive/index.m3u8",
    "http://212.42.117.34:8080/hls/OshTV.m3u8",
    "http://141.101.205.134:8080/hls/tvaist.m3u8",
    "https://bl.rutube.ru/livestream/bed2dcda74004e4e9a61966d2848c027/index.m3u8"
    "?s=RG45Gei7gpyi4yiFbdTAVg&e=2097192852",
    "http://live-3.otcnet.ru/congresstv/index.m3u8",
    "http://109.207.243.18/2/index.m3u8",
}

# Hosts working from Russian networks (local check-zabava.ps1) but geo-blocked
# or flaky from GitHub Actions runners in the US (pool channels added in rebuild).
FORCE_KEEP_HOSTS = {
    "cdn.1tvcrimea.ru",
    "devyatka.iptv2022.com",
    "serv25.vintera.tv",
    "27trk.iptv2022.com",
    "edge-ekat1.teletarget.ru",
    "old.tomsk-time.ru",
    "utv.iptv2022.com",
    "tvtogliatti24.ru",
    "hls-shansontv.cdnvideo.ru",
    "wz-kt.ktk.kz",
    "hls-tva.cdnvideo.ru",
    "bl.webcaster.pro",
    "fontvlive.mediacdn.ru",
    "cdn-01.bonus-tv.ru",
    "flussonic.mkpnet.ru",
    "hls.tva.cdnvideo.ru",
    "shayan.bonus-tv.ru",
    "donmedia.bonus-tv.ru",
    "rpn3.bozztv.com",
    "streaming.astrakhan.ru",
    "vod.tuva.ru",
    "tass-hls.servicecdn.ru",
    "infochh.trkeurasia.ru",
    "cdn-dvr.ntv.ru",
    "live2-aisttv.cdnvideo.ru",
    "dagestan.mediacdn.ru",
    "origin5.mediacdn.ru",
    "online-video.rbc.ru",
}

EXTRA_FILE = HERE / "ngrch-extra.m3u"


def load_ngrch_urls():
    """Streams from ngrch-extra.m3u were curated and verified locally in Russia,
    but US runners geo-block or flakily drop part of them."""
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


def check_once(url):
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


def check_stream(url):
    if url in DEAD_URLS:
        return False
    if any(f"/{cid}/" in url for cid in EXCLUDED_IDS):
        return False
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host in FORCE_KEEP_HOSTS or url in NGRCH_URLS:
        return True
    if "bl.rutube.ru/" in url and any(f"/{fid}/" in url for fid in FORCE_KEEP_IDS):
        return True
    for attempt in range(ATTEMPTS):
        if check_once(url):
            return True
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


def with_group(extinf, title):
    if re.search(r'group-title="[^"]*"', extinf):
        return re.sub(r'group-title="[^"]*"', f'group-title="{title}"', extinf, count=1)
    pos = extinf.rfind(",")
    if pos < 0:
        return extinf
    return extinf[:pos] + f' group-title="{title}"' + extinf[pos:]


def render(header, entries):
    out = list(header or ["#EXTM3U"])
    for e in entries:
        out.append(e["extinf"])
        out.extend(e["extra"])
        out.append(e["url"])
    return "\n".join(out) + "\n"


def write_if_changed(path, content):
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old != content:
        path.write_text(content, encoding="utf-8", newline="\n")
        return True
    return False


def main():
    if not SRC.exists():
        print(f"ERROR: {SRC.name} not found")
        return 1
    header, entries = parse(SRC.read_text(encoding="utf-8-sig"))
    urls = sorted({e["url"] for e in entries})
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(check_stream, urls))
    ok_by_url = dict(zip(urls, results))

    moved_to_tmp = 0
    tmp_alive_kept = 0
    main_failed = 0
    new_entries = []
    for idx, e in enumerate(entries):
        ok = ok_by_url.get(e["url"], False)
        group = e["group"]
        if group == "Основные":
            new_group = "Основные"
            if not ok:
                main_failed += 1
        elif group == "Временная":
            new_group = "Временная"
            if ok:
                tmp_alive_kept += 1
        elif ok:
            new_group = group
        else:
            new_group = "Временная"
            moved_to_tmp += 1
        new_entries.append({
            "name": e["name"],
            "group": new_group,
            "extinf": with_group(e["extinf"], new_group),
            "extra": e["extra"],
            "url": e["url"],
            "_idx": idx,
        })

    new_entries.sort(key=lambda e: (RANK.get(e["group"], len(GROUPS)), e["_idx"]))
    for e in new_entries:
        e.pop("_idx", None)

    counts = {}
    for e in new_entries:
        counts[e["group"]] = counts.get(e["group"], 0) + 1
    summary = ", ".join(f"{g}: {counts.get(g, 0)}" for g in GROUPS)

    master_changed = write_if_changed(SRC, render(header, new_entries))
    working_entries = [e for e in new_entries if e["group"] != "Временная"]
    working_changed = write_if_changed(WORKING, render(header, working_entries))

    print(
        f"{SRC.name}: {len(entries)} checked, {summary}; "
        f"moved to Временная: {moved_to_tmp}, "
        f"Временная still alive (kept forever): {tmp_alive_kept}, "
        f"main unavailable: {main_failed}"
        + (" (updated)" if master_changed else " (no changes)")
    )
    print(
        f"{WORKING.name}: {len(working_entries)} channels"
        + (" (updated)" if working_changed else " (no changes)")
    )
    if len(new_entries) != EXPECTED_TOTAL:
        print(f"WARNING: expected {EXPECTED_TOTAL} channels, got {len(new_entries)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
