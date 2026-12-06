# -*- coding: utf-8 -*-
"""מוריד שיעורי הלכה מפודקאסטים (06.12.2026) — חומר לאימון המנוע על שיעורי הלכה.

פודקאסט נועד להורדה אוטומטית, ולכן זו הדרך הנכונה (קול הלשון חוסם הורדה אוטומטית).
לכל מקור נבחרים פרקים בטווח אורך סביר, מפוזרים לאורך הסדרה, כדי לקבל גיוון בנושאים.
שיעור של מבחן ההלכה שלנו (שיעור הרב זילברמן ביורה דעה סימן צ"ג) לא יורד, כדי שהמבחן יישאר הוגן.

    python scripts/fetch_halacha_podcasts.py --out benchmark_private/halacha-train
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
HEADERS = {"User-Agent": "Mozilla/5.0 podcast-client"}
SOURCES = [
    # (שם התיקייה, כתובת, כמה פרקים, אורך מינימלי בדקות, אורך מרבי בדקות)
    ("זילברמן-הלכה-יומית", "https://dafyomi-rova.com/podcast/feed-halacha.xml", 12, 15, 45),
    ("מלכא-הלכה-למעשה", "https://rabmeireliyahu.github.io/ofirmalka/feed.xml", 5, 30, 70),
    ("פניני-הלכה", "https://files.yehudae.net/ph/rss.xml", 5, 20, 60),
    ("משנה-ברורה-מחוברים", "https://rabmeireliyahu.github.io/mishnaberura/feed.xml", 10, 9, 25),
    ("הרב-דוד-יוסף", "https://rabmeireliyahu.github.io/yechavedaat/feed.xml", 10, 7, 30),
    ("הרב-עובדיה-יוסף", "https://anchor.fm/s/e066cb4c/podcast/rss", 10, 8, 40),
]
EXCLUDE = re.compile(r"סימן\s*צ\"?ג|סימן צג|צ״ג")      # מבחן ההלכה: יורה דעה סימן צ"ג (דין כיסוי)


def seconds(value: str | None) -> int:
    if not value:
        return 0
    if re.fullmatch(r"\d+(\.\d+)?", value.strip()):
        return int(float(value))
    parts = [int(x) for x in re.findall(r"\d+", value)]
    if len(parts) >= 3:
        return parts[-3] * 3600 + parts[-2] * 60 + parts[-1]
    return parts[0] * 60 + parts[1] if len(parts) == 2 else 0


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    total_seconds = total_bytes = 0
    for folder, url, count, low, high in SOURCES:
        root = ET.fromstring(urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120).read())
        items = []
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            enclosure = item.find("enclosure")
            length = seconds(item.findtext(IT + "duration"))
            if enclosure is None or not (low * 60 <= length <= high * 60) or EXCLUDE.search(title):
                continue
            items.append({"title": title, "url": enclosure.get("url"), "seconds": length,
                          "date": item.findtext("pubDate") or ""})
        step = max(1, len(items) // count)
        # מפוזרים לאורך הסדרה, לגיוון בנושאים; קישור שבור מדולג, ובא במקומו הפרק הבא בתור
        candidates = items[::step] + [item for index, item in enumerate(items) if index % step]
        target = os.path.join(args.out, folder)
        os.makedirs(target, exist_ok=True)
        chosen = []
        for item in candidates:
            if len(chosen) == count:
                break
            path = os.path.join(target, f"{len(chosen) + 1:02d}.mp3")
            if not os.path.exists(path):
                try:
                    data = urllib.request.urlopen(urllib.request.Request(item["url"], headers=HEADERS), timeout=600).read()
                except OSError as error:
                    print(f"  דילוג על קישור שבור: {item['title'][:60]} ({error})")
                    continue
                with open(path, "wb") as handle:
                    handle.write(data)
                time.sleep(1)                    # בנחת, לא להעמיס על השרת שלהם
            item["file"] = os.path.basename(path)
            chosen.append(item)
            total_seconds += item["seconds"]
            total_bytes += os.path.getsize(path)
        with io.open(os.path.join(target, "פרקים.json"), "w", encoding="utf-8") as handle:
            json.dump({"source": url, "items": chosen}, handle, ensure_ascii=False, indent=1)
        print(f"{folder}: {len(chosen)} פרקים מתוך {len(items)} מתאימים, "
              f"{sum(i['seconds'] for i in chosen) / 3600:.1f} שעות")
    print(f"סך הכול: {total_seconds / 3600:.1f} שעות, {total_bytes / 1e9:.2f} גיגה")
    return 0


if __name__ == "__main__":
    sys.exit(main())
