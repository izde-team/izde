# IZDE — сервер + сайт в одном контейнере.
# Подходит для Hugging Face Spaces (Docker), Railway, любого VPS.
FROM python:3.11-slim

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface DATA_DIR=/home/user/data
WORKDIR /home/user/app

# torch без CUDA — образ в разы меньше
RUN pip install --no-cache-dir --user torch --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir --user fastapi "uvicorn[standard]" python-multipart \
        pillow numpy requests sentence-transformers

# скачать модели CLIP на этапе сборки, чтобы старт был быстрым
RUN python -c "from sentence_transformers import SentenceTransformer as S; \
S('clip-ViT-B-32'); S('sentence-transformers/clip-ViT-B-32-multilingual-v1')"

COPY --chown=user . ./
EXPOSE 7860
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
