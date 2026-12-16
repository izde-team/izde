"""
Залить папку с фото как находки — чтобы на демо лента не была пустой.

    python seed.py ./photos --api http://localhost:8000

Место берётся из имени подпапки: photos/маршрутка 110/*.jpg, photos/аудитория 204/*.jpg
Время — случайное за последние 2 дня.
"""
import os
import sys
import random
import argparse
from datetime import datetime, timedelta, timezone

import requests

TZ = timezone(timedelta(hours=6))
EXT = (".jpg", ".jpeg", ".png", ".webp")

p = argparse.ArgumentParser()
p.add_argument("folder")
p.add_argument("--api", default="http://localhost:8000")
a = p.parse_args()

n = 0
for root, _, files in os.walk(a.folder):
    loc = os.path.basename(root) if root != a.folder else ""
    for f in files:
        if not f.lower().endswith(EXT):
            continue
        ts = datetime.now(TZ) - timedelta(minutes=random.randint(10, 48 * 60))
        with open(os.path.join(root, f), "rb") as fh:
            r = requests.post(f"{a.api}/api/found",
                              data={"location": loc, "ts": ts.isoformat(timespec="seconds"),
                                    "source": random.choice(["device", "user"])},
                              files={"image": (f, fh)})
        n += r.ok
        print(("OK  " if r.ok else "ERR ") + os.path.join(root, f))
print(f"Загружено: {n}")
sys.exit(0)
