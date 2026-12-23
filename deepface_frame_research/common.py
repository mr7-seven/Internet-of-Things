from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATABASE = DATA / "database"
VIDEOS = DATA / "videos"
PEOPLE = DATA / "participants.json"
MANIFEST = DATA / "trials.csv"
MODEL = DATA / "embeddings.npz"
CONFIG = ROOT / "config.json"
KNOWN = tuple(f"K{i:02d}" for i in range(1, 6))
UNREGISTERED = tuple(f"U{i:02d}" for i in range(1, 6))
CONDITIONS = {
    "frontal": "Hadap depan, ekspresi netral",
    "rotation": "Mulai menoleh kiri, lalu kanan perlahan",
    "expression": "Ubah ekspresi: senyum, netral, senyum",
}
POSES = ["Hadap depan", "Sedikit menoleh kiri", "Sedikit menoleh kanan",
         "Sedikit mendongak / menunduk", "Variasi ekspresi alami"]
MANIFEST_FIELDS = ["trial_id", "participant_id", "group", "expected_label", "condition", "repetition", "video", "timestamps", "frames", "video_sha256"]


def load_config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_csv(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _digest(f)


def _digest(f):
    h = hashlib.sha256()
    for block in iter(lambda: f.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def open_camera(cfg):
    import cv2
    c = cfg["camera"]
    cap = cv2.VideoCapture(c["index"], cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(c["index"])
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, c["width"])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, c["height"])
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Kamera tidak dapat dibuka.")
    return cap


def panel(frame, lines, color=(0, 210, 255)):
    import cv2
    h, w = frame.shape[:2]
    bottom = min(h - 1, 15 + 27 * len(lines))
    cv2.rectangle(frame, (6, 6), (w - 7, bottom), (20, 20, 20), -1)
    cv2.rectangle(frame, (6, 6), (w - 7, bottom), color, 2)
    for i, line in enumerate(lines):
        scale = .58
        tw = cv2.getTextSize(line, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)[0][0]
        if tw > w - 32:
            scale *= (w - 32) / tw
        cv2.putText(frame, line, (15, 27 + i * 27), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)


def box(frame, face, label, known):
    import cv2
    a = face["facial_area"]
    x, y, w, h = (int(a[k]) for k in ("x", "y", "w", "h"))
    color = (0, 190, 0) if known else (0, 0, 230)
    cv2.rectangle(frame, (x, y), (x+w, y+h), color, 2)
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, .55, 1)
    top = max(0, y-th-9)
    cv2.rectangle(frame, (x, top), (x+tw+8, top+th+9), color, -1)
    cv2.putText(frame, label, (x+4, top+th+3), cv2.FONT_HERSHEY_SIMPLEX, .55, (255,255,255), 1, cv2.LINE_AA)
