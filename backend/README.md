# backend — AI-сопоставление находок и заявок

FastAPI + SQLite + CLIP (картинки и русский текст в одном векторном пространстве).
Итог: `score = 0.6·вид + 0.2·место + 0.2·время`.

```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000     # http://localhost:8000/docs
EMBED_BACKEND=dummy uvicorn app:app --port 8000  # без модели, для проверки
```
Эндпоинты: `POST /api/found`, `POST /api/lost`, `GET /api/matches/{id}`, `GET /api/items`, `POST /api/items/{id}/status`.
