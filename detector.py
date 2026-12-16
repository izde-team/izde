"""
IZDE — устройство: детектор забытых вещей.

Логика:
  1. Запоминаем эталон ПУСТОЙ сцены (без людей и вещей).
  2. YOLO следит за людьми. Пока люди есть — ничего не сравниваем.
  3. Люди ушли и их нет дольше --empty-sec секунд → сравниваем кадр с эталоном.
  4. Если в зоне интереса держится новый объект --persist кадров → тревога:
     зуммер/звук, фото в Telegram, карточка находки уходит на сервер.

Запуск (ноутбук или Raspberry Pi):
    python detector.py --api http://localhost:8000 --location "аудитория 204" --device-id room_204

Клавиши в окне:  r — снять новый эталон пустой сцены,  t — тестовая тревога,  q — выход.
Перед стартом сцена должна быть пустой (или нажмите r, когда она пустая).
"""
import os
import time
import argparse
from datetime import datetime, timezone, timedelta

import cv2
import numpy as np
import requests

TZ = timezone(timedelta(hours=6))


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--source", default="0", help="индекс камеры или путь к видео")
    p.add_argument("--location", default="аудитория 204")
    p.add_argument("--device-id", default="room_204")
    p.add_argument("--empty-sec", type=float, default=4.0, help="сколько секунд без людей ждать")
    p.add_argument("--persist", type=int, default=12, help="сколько кадров подряд объект должен держаться")
    p.add_argument("--min-area", type=int, default=1200, help="мин. площадь объекта в пикселях")
    p.add_argument("--diff-thr", type=int, default=30, help="порог разницы цвета (0-255)")
    p.add_argument("--roi", default="", help="зона интереса x,y,w,h (пусто = весь кадр)")
    p.add_argument("--yolo", default="yolo11n.pt")
    p.add_argument("--no-window", action="store_true", help="без окна (на Pi без экрана)")
    return p.parse_args()


# ----------------------------------------------------------------- сигналы
class Buzzer:
    """На Raspberry Pi — зуммер на GPIO17 и LED на GPIO27. На ноутбуке — системный звук."""

    def __init__(self):
        self.buz = self.led = None
        try:
            from gpiozero import Buzzer as GBuzzer, LED
            self.buz, self.led = GBuzzer(17), LED(27)
        except Exception:
            pass

    def alarm(self):
        if self.buz:
            self.led.on()
            for _ in range(3):
                self.buz.on(); time.sleep(0.2); self.buz.off(); time.sleep(0.15)
        else:
            print("\a", end="", flush=True)

    def clear(self):
        if self.led:
            self.led.off()


def send_telegram(jpg: bytes, caption: str):
    token, chat = os.getenv("TG_TOKEN"), os.getenv("TG_CHAT")
    if not token or not chat:
        return
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                      data={"chat_id": chat, "caption": caption},
                      files={"photo": ("item.jpg", jpg, "image/jpeg")}, timeout=10)
    except Exception as e:
        print("Telegram не отправлен:", e)


def send_to_server(api: str, jpg: bytes, args):
    try:
        r = requests.post(f"{api}/api/found",
                          data={"location": args.location, "source": "device",
                                "device_id": args.device_id,
                                "ts": datetime.now(TZ).isoformat(timespec="seconds")},
                          files={"image": ("item.jpg", jpg, "image/jpeg")}, timeout=30)
        print("Карточка создана:", r.json().get("id"))
    except Exception as e:
        print("Сервер недоступен, сохраняю локально:", e)
        os.makedirs("offline", exist_ok=True)
        with open(f"offline/{int(time.time())}.jpg", "wb") as f:
            f.write(jpg)


# ----------------------------------------------------------------- зрение
def prep(frame):
    # цветной кадр с размытием: в ч/б красная вещь на сером фоне почти не видна
    return cv2.GaussianBlur(frame, (21, 21), 0)


def find_leftovers(ref, frame, roi_mask, args):
    """Возвращает список bbox объектов, которых нет на эталоне пустой сцены."""
    diff = cv2.absdiff(ref, prep(frame)).max(axis=2)  # макс. разница по каналам B,G,R
    _, th = cv2.threshold(diff, args.diff_thr, 255, cv2.THRESH_BINARY)
    th = cv2.bitwise_and(th, roi_mask)
    th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    th = cv2.dilate(th, np.ones((9, 9), np.uint8), iterations=2)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return [cv2.boundingRect(c) for c in cnts if cv2.contourArea(c) >= args.min_area]


def crop_union(frame, boxes, pad=25):
    h, w = frame.shape[:2]
    x1 = max(min(b[0] for b in boxes) - pad, 0)
    y1 = max(min(b[1] for b in boxes) - pad, 0)
    x2 = min(max(b[0] + b[2] for b in boxes) + pad, w)
    y2 = min(max(b[1] + b[3] for b in boxes) + pad, h)
    return frame[y1:y2, x1:x2]


def main():
    args = parse_args()
    from ultralytics import YOLO
    model = YOLO(args.yolo)
    buzzer = Buzzer()

    src = int(args.source) if args.source.isdigit() else args.source
    cap = cv2.VideoCapture(src)
    ok, frame = cap.read()
    if not ok:
        raise SystemExit("Камера не открылась")
    H, W = frame.shape[:2]

    roi_mask = np.zeros((H, W), np.uint8)
    if args.roi:
        x, y, w, h = map(int, args.roi.split(","))
        roi_mask[y:y + h, x:x + w] = 255
    else:
        roi_mask[:] = 255

    ref = prep(frame)              # эталон пустой сцены
    last_person = 0.0              # когда последний раз видели человека
    someone_was_here = False       # тревогу даём только после того, как кто-то был
    alerted = False
    streak = 0
    persons, frame_i = [], 0
    print("Эталон снят. Жду людей...")

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame_i += 1
        now = time.time()

        # детектор людей — каждый 3-й кадр, этого хватает и разгружает Pi
        if frame_i % 3 == 0:
            res = model(frame, classes=[0], conf=0.45, imgsz=416, verbose=False)[0]
            persons = [tuple(map(int, b)) for b in res.boxes.xyxy.tolist()]
        if persons:
            last_person = now
            someone_was_here = True
            alerted, streak = False, 0
            buzzer.clear()

        empty_for = now - last_person
        boxes = []
        state = "people in scene" if persons else f"empty {empty_for:.0f}s"

        if not persons and empty_for >= args.empty_sec:
            boxes = find_leftovers(ref, frame, roi_mask, args)
            if boxes:
                streak += 1
                state = f"possible item {streak}/{args.persist}"
                if streak >= args.persist and someone_was_here and not alerted:
                    alerted = True
                    state = "ALERT: item left behind"
                    print(f"[{datetime.now(TZ):%H:%M:%S}] Забытая вещь! объектов: {len(boxes)}")
                    jpg = cv2.imencode(".jpg", crop_union(frame, boxes))[1].tobytes()
                    buzzer.alarm()
                    send_telegram(jpg, f"Забытая вещь: {args.location}, {datetime.now(TZ):%H:%M}")
                    send_to_server(args.api, jpg, args)
            else:
                streak = 0
                if alerted:                      # вещь забрали
                    alerted, someone_was_here = False, False
                    buzzer.clear()
                # сцена пустая и чистая → медленно подстраиваем эталон под свет
                ref = cv2.addWeighted(ref, 0.97, prep(frame), 0.03, 0)

        if not args.no_window:
            vis = frame.copy()
            if args.roi:
                x, y, w, h = map(int, args.roi.split(","))
                cv2.rectangle(vis, (x, y), (x + w, y + h), (200, 200, 200), 1)
            for (x1, y1, x2, y2) in persons:
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 0), 2)
            for (x, y, w, h) in boxes:
                cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 0, 255) if alerted else (0, 165, 255), 2)
            cv2.putText(vis, state, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 255) if alerted else (255, 255, 255), 2)
            cv2.imshow("IZDE edge", vis)
            k = cv2.waitKey(1) & 0xFF
            if k == ord("q"):
                break
            if k == ord("r"):
                ref, alerted, someone_was_here, streak = prep(frame), False, False, 0
                print("Новый эталон пустой сцены")
            if k == ord("t"):
                jpg = cv2.imencode(".jpg", frame)[1].tobytes()
                buzzer.alarm(); send_to_server(args.api, jpg, args)

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
