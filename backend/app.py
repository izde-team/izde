"""
IZDE — сервер MVP.
FastAPI + SQLite + CLIP-эмбеддинги (мультиязычный текст, в т.ч. русский).

Запуск:
    cd backend
    uvicorn app:app --host 0.0.0.0 --port 8000 --reload
Без интернета / для быстрой проверки логики:
    EMBED_BACKEND=dummy uvicorn app:app --port 8000
"""
import os
import io
import math
import uuid
import sqlite3
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Optional

import numpy as np
from PIL import Image, ImageOps
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.getenv("DATA_DIR", os.path.join(BASE, "data"))
UPLOADS = os.path.join(DATA, "uploads")
DB_PATH = os.path.join(DATA, "app.db")
os.makedirs(UPLOADS, exist_ok=True)

TZ = timezone(timedelta(hours=6))  # Бишкек

# Веса итогового скоринга — подбираются на своих данных
W_VISUAL, W_PLACE, W_TIME = 0.6, 0.2, 0.2
STATUSES = ["detected", "confirmed", "stored", "matched", "returned"]


# ---------------------------------------------------------------- эмбеддинги
class Embedder:
    """CLIP: картинки и текст в одном векторном пространстве.
    Изображения: clip-ViT-B-32. Текст: мультиязычная версия, выровненная с ним
    (понимает русский и ещё 50+ языков)."""

    def __init__(self):
        self.mode = os.getenv("EMBED_BACKEND", "clip")
        if self.mode == "clip":
            from sentence_transformers import SentenceTransformer
            print("Загружаю CLIP-модели (первый раз скачиваются ~1 ГБ)...")
            self.img_model = SentenceTransformer("clip-ViT-B-32")
            self.txt_model = SentenceTransformer(
                "sentence-transformers/clip-ViT-B-32-multilingual-v1")
            print("Модели готовы.")
        else:
            print("EMBED_BACKEND=dummy: случайные векторы, только для проверки логики")

    def image(self, img: Image.Image) -> np.ndarray:
        if self.mode != "clip":
            return self._dummy(img.resize((32, 32)).tobytes())
        v = self.img_model.encode([img], normalize_embeddings=True)[0]
        return v.astype(np.float32)

    def text(self, s: str) -> np.ndarray:
        if self.mode != "clip":
            return self._dummy(s.lower().encode())
        v = self.txt_model.encode([s], normalize_embeddings=True)[0]
        return v.astype(np.float32)

    @staticmethod
    def _dummy(b: bytes) -> np.ndarray:
        seed = int(hashlib.md5(b).hexdigest()[:8], 16)
        v = np.random.default_rng(seed).standard_normal(512).astype(np.float32)
        return v / np.linalg.norm(v)


EMB = Embedder()


# ---------------------------------------------------------------- база
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,              -- found | lost
            source TEXT,                     -- device | user
            device_id TEXT,
            description TEXT,
            location TEXT,
            ts TEXT,                         -- когда потеряли/нашли (ISO)
            image TEXT,                      -- имя файла в uploads
            emb_img BLOB,
            emb_txt BLOB,
            contact TEXT,                    -- контакт владельца (для lost)
            status TEXT,
            created TEXT
        )""")


init_db()


def to_blob(v: Optional[np.ndarray]):
    return None if v is None else v.astype(np.float32).tobytes()


def from_blob(b):
    return None if b is None else np.frombuffer(b, dtype=np.float32)


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def parse_ts(s: Optional[str]):
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s)
        return t if t.tzinfo else t.replace(tzinfo=TZ)
    except ValueError:
        return None


async def save_image(file: UploadFile):
    raw = await file.read()
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:
        raise HTTPException(400, "Не удалось прочитать изображение")
    img.thumbnail((1024, 1024))
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(os.path.join(UPLOADS, name), "JPEG", quality=88)
    return name, img


def public(row) -> dict:
    d = {k: row[k] for k in row.keys() if not k.startswith("emb_")}
    d["image_url"] = f"/uploads/{row['image']}" if row["image"] else None
    return d


# ---------------------------------------------------------------- скоринг
def visual_score(lost, found) -> float:
    """0..1. Текст→фото у CLIP даёт косинус ~0.15–0.35, фото→фото ~0.5–0.95,
    поэтому растягиваем каждый в свой диапазон и берём лучший."""
    f_img = from_blob(found["emb_img"])
    if f_img is None:
        return 0.0
    best = 0.0
    l_txt, l_img = from_blob(lost["emb_txt"]), from_blob(lost["emb_img"])
    if l_txt is not None:
        s = float(l_txt @ f_img)
        best = max(best, (s - 0.12) / (0.32 - 0.12))
    if l_img is not None:
        s = float(l_img @ f_img)
        best = max(best, (s - 0.50) / (0.92 - 0.50))
    return float(min(max(best, 0.0), 1.0))


def place_score(a: Optional[str], b: Optional[str]) -> float:
    if not a or not b:
        return 0.5  # неизвестно — нейтрально
    a, b = a.lower().strip(), b.lower().strip()
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.8
    ta, tb = set(a.replace(",", " ").split()), set(b.replace(",", " ").split())
    return 0.6 if ta & tb else 0.0  # общий токен: «110», «204»...


def time_score(a: Optional[str], b: Optional[str]) -> float:
    ta, tb = parse_ts(a), parse_ts(b)
    if not ta or not tb:
        return 0.5
    hours = abs((ta - tb).total_seconds()) / 3600
    return math.exp(-hours / 24)  # сутки разницы → 0.37


def rank(lost_row, top_k=5):
    with db() as con:
        found = con.execute(
            "SELECT * FROM items WHERE kind='found' AND status!='returned'").fetchall()
    out = []
    for f in found:
        v = visual_score(lost_row, f)
        p = place_score(lost_row["location"], f["location"])
        t = time_score(lost_row["ts"], f["ts"])
        score = W_VISUAL * v + W_PLACE * p + W_TIME * t
        item = public(f)
        item.update(score=round(score * 100), visual=round(v * 100),
                    place=round(p * 100), time=round(t * 100))
        out.append(item)
    out.sort(key=lambda x: x["score"], reverse=True)
    return out[:top_k]


# ---------------------------------------------------------------- API
app = FastAPI(title="IZDE API")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])
app.mount("/uploads", StaticFiles(directory=UPLOADS), name="uploads")


@app.post("/api/found")
async def add_found(
    image: UploadFile = File(...),
    location: str = Form(""),
    ts: str = Form(""),
    source: str = Form("user"),
    device_id: str = Form(""),
    description: str = Form(""),
):
    """Находка: с устройства (камеры) или от человека."""
    name, img = await save_image(image)
    item_id = "f_" + uuid.uuid4().hex[:8]
    with db() as con:
        con.execute(
            "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (item_id, "found", source, device_id, description, location,
             ts or now_iso(), name, to_blob(EMB.image(img)), None, None,
             "detected", now_iso()))
        row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return public(row)


@app.post("/api/lost")
async def add_lost(
    description: str = Form(""),
    location: str = Form(""),
    ts: str = Form(""),
    contact: str = Form(""),
    image: Optional[UploadFile] = File(None),
):
    """Заявка «потерял»: текст и/или фото. Сразу возвращает топ-5 совпадений."""
    if not description.strip() and not (image and image.filename):
        raise HTTPException(400, "Нужно описание или фото")
    name, emb_img = None, None
    if image and image.filename:
        name, img = await save_image(image)
        emb_img = EMB.image(img)
    emb_txt = EMB.text(description) if description.strip() else None
    item_id = "l_" + uuid.uuid4().hex[:8]
    with db() as con:
        con.execute(
            "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (item_id, "lost", "user", None, description, location,
             ts or now_iso(), name, to_blob(emb_img), to_blob(emb_txt),
             contact, "open", now_iso()))
        row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    return {"lost": public(row), "matches": rank(row)}


@app.get("/api/matches/{lost_id}")
def matches(lost_id: str, top_k: int = 5):
    with db() as con:
        row = con.execute("SELECT * FROM items WHERE id=? AND kind='lost'",
                          (lost_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Заявка не найдена")
    return {"lost": public(row), "matches": rank(row, top_k)}


@app.get("/api/items")
def items(kind: str = "found", limit: int = 100):
    with db() as con:
        rows = con.execute(
            "SELECT * FROM items WHERE kind=? ORDER BY created DESC LIMIT ?",
            (kind, limit)).fetchall()
    return [public(r) for r in rows]


@app.post("/api/items/{item_id}/status")
def set_status(item_id: str, status: str = Form(...)):
    if status not in STATUSES:
        raise HTTPException(400, f"Статус должен быть одним из {STATUSES}")
    with db() as con:
        n = con.execute("UPDATE items SET status=? WHERE id=?",
                        (status, item_id)).rowcount
    if not n:
        raise HTTPException(404, "Не найдено")
    return {"id": item_id, "status": status}


@app.delete("/api/reset")
def reset():
    """Очистить всё перед демо."""
    with db() as con:
        con.execute("DELETE FROM items")
    for f in os.listdir(UPLOADS):
        os.remove(os.path.join(UPLOADS, f))
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(os.path.join(BASE, "static", "index.html"))
