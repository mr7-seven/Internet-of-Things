"""CPU inference, same detector and matching rule as the practical project."""
import os
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ["TF_USE_LEGACY_KERAS"] = "1"
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import numpy as np
import cv2
from deepface import DeepFace
from decision import UNKNOWN


def detect(frame, cfg):
    try:
        faces = DeepFace.extract_faces(img_path=frame, detector_backend=cfg["model"]["detector"], enforce_detection=True, align=True)
    except ValueError as exc:
        if "face could not be detected" in str(exc).lower():
            return []
        raise
    return faces


def valid_size(face, cfg):
    a = face["facial_area"]
    return min(a["w"], a["h"]) >= cfg["model"]["min_face_size"]


def crop_bgr(face):
    # extract_faces default returns RGB in [0,1]. Use the same BGR path
    # for stored enrollment crops and every independent test embedding.
    rgb = np.asarray(face["face"])
    if rgb.max() <= 1.0:
        rgb = rgb * 255.0
    return cv2.cvtColor(np.clip(np.rint(rgb), 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


def represent(crop, cfg):
    result = DeepFace.represent(img_path=crop, model_name=cfg["model"]["name"], detector_backend="skip", enforce_detection=False, align=False, normalization="base")
    vec = np.asarray(result[0]["embedding"], dtype=np.float32)
    norm = np.linalg.norm(vec)
    if vec.shape != (512,) or not np.isfinite(vec).all() or norm <= 0:
        raise RuntimeError("Embedding Facenet512 tidak valid")
    return vec / norm


def identify(crop, cfg, embeddings, labels):
    probe = represent(crop, cfg)
    distances = np.clip(1.0 - embeddings @ probe, 0, 2)
    scores = [(float(np.median(np.sort(distances[labels == name])[:3])), str(name)) for name in np.unique(labels)]
    distance, name = min(scores)
    return (name if distance <= cfg["model"]["cosine_threshold"] else UNKNOWN), distance
