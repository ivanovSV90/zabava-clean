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
RUTUBE_FILE = Path(__file__).with_name("gitverse-rutube.m3u")
EXTRA_FILE = Path(__file__).with_name("ngrch-extra.m3u")
LITE_GROUPS = {"Основные", "Челябинск"}

# Groups and order inside zabava-lite.m3u:
# 1) local Chelyabinsk channels,
# 2) federal channels in standard button order (Chelyabinsk/region variants),
# 3) additional federal channels from "Основные" (replaced by Chelyabinsk +2 streams),
# 4) thematic groups from ngrch-extra.m3u,
# 5) Rutube: gitverse-rutube.m3u + new Rutube streams from ngrch-extra.m3u,
# 6) Региональные: all other channels of the cleaned playlist + new regional channels.
CHEL_GROUP_TITLE = "Челябинск"
FED_GROUP_TITLE = "Федеральные"
EXTRA_GROUP_TITLE = "Доп. федеральные"
RUTUBE_GROUP_TITLE = "Rutube"
REST_GROUP_TITLE = "Региональные"

THEMATIC_GROUP_TITLES = [
    "Познавательные",
    "Кино и сериалы",
    "Развлекательные",
    "Детские",
    "Информационные",
    "Спортивные",
]
REPLACEMENT_GROUP_TITLE = "Доп. федеральные +2"

CHELYABINSK_ORDER = [
    "31 канал", "отв", "ктрк", "ural1", "восточный экспресс", "злат-тв",
    "инсит-тв", "бст", "тв-ин",
]
FEDERAL_ORDER = [
    "первый", "россия 1", "матч тв", "нтв", "пятый", "россия к", "карусель",
    "тв центр", "домашний", "тв-3", "звезда", "тнт", "муз-тв", "россия 24",
    "отр", "рен тв", "стс", "пятница!", "мир", "спас", "тнв планета",
]
EXTRA_FEDERAL_ORDER = [
    "2x2", "стс love", "солнце", "суббота", "тнт4", "че!", "ю", "всё тв",
    "москва 24",
]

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


def deep_base_key(name: str) -> str:
    """Strip all trailing parenthetical groups (including (+2) (Абакан)) and HD."""
    b = name.strip()
    while True:
        nb = re.sub(r"\s*\([^()]*\)\s*$", "", b)
        if nb == b:
            break
        b = nb
    b = re.sub(r"\s+HD\s*$", "", b, flags=re.IGNORECASE)
    b = re.sub(r"\s+", " ", b).strip()
    k = b.lower()
    return ALIASES.get(k, k)


def extra_federal_key(name: str) -> str:
    """Key for matching '+2' replacement names against EXTRA_FEDERAL_ORDER."""
    b = name.strip()
    b = re.sub(r"\s*\(\+\d+\)\s*$", "", b)
    b = re.sub(r"\s+\+\d+\s*$", "", b)
    b = re.sub(r"\s+HD\s*$", "", b, flags=re.IGNORECASE)
    b = re.sub(r"\s+", " ", b).strip()
    return b.lower()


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

    def with_group(extinf: str, title: str) -> str:
        if re.search(r'group-title="[^"]*"', extinf):
            return re.sub(r'group-title="[^"]*"', f'group-title="{title}"', extinf, count=1)
        pos = extinf.rfind(",")
        return extinf[:pos] + f' group-title="{title}"' + extinf[pos:]

    lite_by_key = {base_key(e["name"]): e for e in selected if e["group"] in LITE_GROUPS}
    known_keys = set(CHELYABINSK_ORDER) | set(FEDERAL_ORDER) | set(EXTRA_FEDERAL_ORDER)
    unknown = [e["name"] for k, e in lite_by_key.items() if k not in known_keys]
    if unknown:
        print("WARNING: lite channels not in order lists (appended to extra federal): " + "; ".join(unknown))

    def pick(order):
        return [lite_by_key[k] for k in order if k in lite_by_key]

    extra_entries = []
    if EXTRA_FILE.exists():
        _, extra_entries = parse(EXTRA_FILE.read_text(encoding="utf-8-sig"))
    else:
        print(f"WARNING: {EXTRA_FILE.name} not found, ngrch sections skipped")

    extra_by_group = {}
    for e in extra_entries:
        extra_by_group.setdefault(e["group"], []).append(e)

    replacements = {}
    for e in extra_by_group.get(REPLACEMENT_GROUP_TITLE, []):
        replacements[extra_federal_key(e["name"])] = e

    extra_federal_selected = pick(EXTRA_FEDERAL_ORDER)
    extra_federal_keys = {deep_base_key(e["name"]) for e in extra_federal_selected}
    for k in lite_by_key:
        if k not in known_keys:
            extra_federal_selected.append(lite_by_key[k])
            extra_federal_keys.add(deep_base_key(lite_by_key[k]["name"]))

    ordered = (
        [(CHEL_GROUP_TITLE, e) for e in pick(CHELYABINSK_ORDER)]
        + [(FED_GROUP_TITLE, e) for e in pick(FEDERAL_ORDER)]
    )
    for e in extra_federal_selected:
        k = extra_federal_key(e["name"])
        ordered.append((EXTRA_GROUP_TITLE, replacements.get(k, e)))

    for title in THEMATIC_GROUP_TITLES:
        for e in extra_by_group.get(title, []):
            ordered.append((title, e))

    rutube_entries = []
    if RUTUBE_FILE.exists():
        _, rutube_entries = parse(RUTUBE_FILE.read_text(encoding="utf-8-sig"))
    else:
        print(f"WARNING: {RUTUBE_FILE.name} not found, Rutube section skipped")
    ordered.extend((RUTUBE_GROUP_TITLE, e) for e in rutube_entries)
    ordered.extend((RUTUBE_GROUP_TITLE, e) for e in extra_by_group.get(RUTUBE_GROUP_TITLE, []))

    rest_entries = [
        e for e in selected
        if e["group"] not in LITE_GROUPS and deep_base_key(e["name"]) not in extra_federal_keys
    ]
    ordered.extend((REST_GROUP_TITLE, e) for e in rest_entries)
    ordered.extend((REST_GROUP_TITLE, e) for e in extra_by_group.get(REST_GROUP_TITLE, []))

    lite_out = list(header)
    counts = {}
    for title, e in ordered:
        lite_out.append(with_group(e["extinf"], title))
        lite_out.extend(e["extra"])
        lite_out.append(e["url"])
        counts[title] = counts.get(title, 0) + 1
    lite_content = "\n".join(lite_out) + "\n"
    summary = ", ".join(f"{k}: {v}" for k, v in counts.items())
    old_lite = LITE_FILE.read_text(encoding="utf-8") if LITE_FILE.exists() else None
    if old_lite != lite_content:
        LITE_FILE.write_text(lite_content, encoding="utf-8", newline="\n")
        print(f"Updated lite: {len(ordered)} channels ({summary})")
    else:
        print(f"No changes lite: {len(ordered)} channels ({summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
