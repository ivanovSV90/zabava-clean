#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download zabava-full.m3u, remove duplicate channels and save zabava-clean.m3u.

Priority when choosing which duplicate to keep:
  1. (Челябинская ОБЛ)
  2. (Челябинск)
  3. any other variant (first in playlist order)
"""
import re
import sys
import urllib.request
from pathlib import Path

SOURCE_URL = "https://raw.githubusercontent.com/CrocoUser/zabava-project/refs/heads/main/zabava-full.m3u"
OUT_FILE = Path(__file__).with_name("zabava-clean.m3u")
LITE_FILE = Path(__file__).with_name("zabava-lite.m3u")
LITE_GROUPS = {"Основные", "Челябинск"}
LITE_GROUP_TITLE = "ТВ"

ALIASES = {
    "первый канал": "первый",
    "пятый канал": "пятый",
    "пятница": "пятница!",
    "тв3": "тв-3",
    "матч!": "матч тв",
}


def base_key(name: str) -> str:
    b = name.strip()
    b = re.sub(r"\s*\(\+\d+\)\s*$", "", b)
    b = re.sub(r"\s*\([^()]*\)\s*$", "", b)
    b = re.sub(r"\s+HD\s*$", "", b, flags=re.IGNORECASE)
    b = re.sub(r"\s+", " ", b).strip()
    k = b.lower()
    return ALIASES.get(k, k)


def tier(name: str) -> int:
    m = re.search(r"\(([^()]*)\)\s*$", name)
    suffix = m.group(1) if m else ""
    if suffix.startswith("+"):
        suffix = ""
    if re.search(r"Челябинская\s+ОБЛ", suffix, flags=re.IGNORECASE):
        return 1
    if re.search(r"Челябинск", suffix, flags=re.IGNORECASE):
        return 2
    return 3


def parse(text: str):
    header = []
    entries = []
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
            group = m.group(1) if m else ""
            name = line.rsplit(",", 1)[-1].strip()
            cur = {"name": name, "group": group, "extinf": line, "extra": [], "url": ""}
        elif cur is not None and (line.startswith("#EXTVLCOPT") or line.startswith("#KODIPROP")):
            cur["extra"].append(line)
        elif cur is not None and re.match(r"^https?://", line):
            cur["url"] = line.strip()
            entries.append(cur)
            cur = None
    return header, entries


def main() -> int:
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "zabava-clean-updater"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        text = resp.read().decode("utf-8-sig")

    header, entries = parse(text)
    best = {}
    for idx, e in enumerate(entries):
        key = base_key(e["name"])
        rank = (tier(e["name"]), idx)
        if key not in best or rank < best[key][0]:
            best[key] = (rank, e)

    selected = sorted((e for _, e in best.values()), key=lambda e: entries.index(e))

    out = []
    out.extend(header)
    for e in selected:
        out.append(e["extinf"])
        out.extend(e["extra"])
        out.append(e["url"])
    content = "\n".join(out) + "\n"

    old = OUT_FILE.read_text(encoding="utf-8") if OUT_FILE.exists() else None
    if old != content:
        OUT_FILE.write_text(content, encoding="utf-8", newline="\n")
        print(f"Updated: {len(entries)} -> {len(selected)} channels")
    else:
        print(f"No changes: {len(entries)} -> {len(selected)} channels")

    lite_out = list(header)
    lite_count = 0
    for e in selected:
        if e["group"] not in LITE_GROUPS:
            continue
        extinf = e["extinf"]
        if re.search(r'group-title="[^"]*"', extinf):
            extinf = re.sub(r'group-title="[^"]*"', f'group-title="{LITE_GROUP_TITLE}"', extinf, count=1)
        else:
            pos = extinf.rfind(",")
            extinf = extinf[:pos] + f' group-title="{LITE_GROUP_TITLE}"' + extinf[pos:]
        lite_out.append(extinf)
        lite_out.extend(e["extra"])
        lite_out.append(e["url"])
        lite_count += 1
    lite_content = "\n".join(lite_out) + "\n"
    old_lite = LITE_FILE.read_text(encoding="utf-8") if LITE_FILE.exists() else None
    if old_lite != lite_content:
        LITE_FILE.write_text(lite_content, encoding="utf-8", newline="\n")
        print(f"Updated lite: {lite_count} channels")
    else:
        print(f"No changes lite: {lite_count} channels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
