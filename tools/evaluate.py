"""
Метрики matching для слайда: Recall@1 и Recall@5.

Подготовьте CSV (eval.csv) с колонками:
    found_image,description,location
    photos/термос_1.jpg,"синий термос с наклейкой",аудитория 204
Одна строка = одна вещь: фото находки + заявка «потерял», написанная ДРУГИМ человеком.

    python evaluate.py eval.csv --api http://localhost:8000
Скрипт сбрасывает базу, загружает все находки, отправляет заявки и считает,
на каком месте оказалась правильная вещь.
"""
import csv
import argparse
import requests

p = argparse.ArgumentParser()
p.add_argument("csv")
p.add_argument("--api", default="http://localhost:8000")
a = p.parse_args()

rows = list(csv.DictReader(open(a.csv, encoding="utf-8")))
requests.delete(f"{a.api}/api/reset")

id_of = {}
for r in rows:
    with open(r["found_image"], "rb") as fh:
        j = requests.post(f"{a.api}/api/found", data={"location": r.get("location", "")},
                          files={"image": fh}).json()
    id_of[r["found_image"]] = j["id"]

hits1 = hits5 = 0
for r in rows:
    j = requests.post(f"{a.api}/api/lost",
                      data={"description": r["description"], "location": r.get("location", "")}).json()
    ids = [m["id"] for m in j["matches"]]
    true_id = id_of[r["found_image"]]
    hits1 += ids[:1] == [true_id]
    hits5 += true_id in ids[:5]
    print(f"{'✓' if true_id in ids[:5] else '✗'} {r['description'][:50]}")

n = len(rows)
print(f"\nRecall@1 = {hits1 / n:.0%}   Recall@5 = {hits5 / n:.0%}   (n={n})")
