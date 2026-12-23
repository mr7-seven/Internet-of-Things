"""One inference pass per video. Apply three rules to exactly the same observations."""
import argparse
import json
import random
import time
from contextlib import nullcontext
from datetime import datetime
from importlib.metadata import version

import numpy as np
from common import ROOT, DATA, PEOPLE, MANIFEST, MODEL, KNOWN, UNREGISTERED, CONDITIONS, load_config, read_json, read_csv, write_csv, save_json, sha256, panel, box
from decision import Observation, first_decisions, outcome, UNKNOWN

FIELDS = ["trial_id", "participant_id", "group", "condition", "repetition", "expected_label", "rule_frames", "predicted_label", "outcome", "decision_frame", "decision_time_s", "video_confirmation_s", "mqtt_event_id", "mqtt_status", "rtt_ms"]


def validate_manifest(rows, people, cfg):
    repetitions = int(cfg["experiment"]["repetitions"])
    expected = {(p, c, str(r)) for p in KNOWN+UNREGISTERED for c in CONDITIONS for r in range(1, repetitions+1)}
    actual = [(r["participant_id"], r["condition"], str(r["repetition"])) for r in rows]
    if set(people) != set(KNOWN) or set(actual) != expected or len(actual) != len(expected) or len({r["trial_id"] for r in rows}) != len(rows):
        raise RuntimeError("Dataset uji tidak lengkap/seimbang atau trial duplikat. Lengkapi seluruh K01-K05 dan U01-U05.")
    seen_videos = set()
    target = round(cfg["experiment"]["fps"] * cfg["experiment"]["duration_s"])
    for r in rows:
        p = r["participant_id"]
        known = p in KNOWN
        if r["expected_label"] != (people[p]["name"] if known else UNKNOWN) or r["group"] != ("known" if known else "unknown") or int(r["frames"]) != target:
            raise RuntimeError(f"Ground truth/durasi tidak konsisten: {r['trial_id']}")
        path = ROOT / r["video"]
        if not path.is_file() or sha256(path) != r["video_sha256"] or r["video_sha256"] in seen_videos:
            raise RuntimeError(f"Video hilang, berubah atau duplikat: {r['trial_id']}")
        seen_videos.add(r["video_sha256"])


def infer_trial(row, cfg, embeddings, labels, show):
    import cv2
    from vision import detect, valid_size, crop_bgr, identify
    stamps = read_csv(ROOT / row["timestamps"])
    if len(stamps) != int(row["frames"]) or [int(s["frame_index"]) for s in stamps] != list(range(len(stamps))):
        raise RuntimeError("Timestamp/nomor frame tidak lengkap")
    seconds = [float(s["capture_s"]) for s in stamps]
    if not np.isfinite(seconds).all() or any(b <= a for a,b in zip(seconds, seconds[1:])):
        raise RuntimeError("Timestamp tidak monoton")
    cap = cv2.VideoCapture(str(ROOT / row["video"]))
    if not cap.isOpened():
        cap.release()
        raise RuntimeError("Video gagal dibuka")
    observations = []
    elapsed = 0.0
    try:
        for i, seconds_i in enumerate(seconds):
            started = time.perf_counter()
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f"Video terpotong pada frame {i}")
            faces = detect(frame, cfg)
            label = None
            if len(faces) == 1 and valid_size(faces[0], cfg):
                label, _ = identify(crop_bgr(faces[0]), cfg, embeddings, labels)
            # Cumulative wall time of decoding + CPU inference only. GUI, MQTT,
            # disk log, recorded-video pacing and model warm-up are excluded.
            elapsed += time.perf_counter() - started
            observations.append(Observation(i, seconds_i-seconds[0], elapsed, label))
            if show:
                if label is not None:
                    box(frame, faces[0], label, label != UNKNOWN)
                panel(frame, [row["trial_id"], f"Frame {i+1}/{len(stamps)} | {label or 'NO OBSERVATION'}"])
                cv2.imshow("Evaluasi DeepFace", frame)
                if cv2.waitKey(1) & 0xff in (ord("q"), ord("Q")):
                    raise KeyboardInterrupt
        if cap.read()[0]:
            raise RuntimeError("Jumlah frame video melebihi manifest")
    finally:
        cap.release()
        if show:
            cv2.destroyAllWindows()
    return observations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-esp32", action="store_true", help="Evaluasi offline saja; RTT kosong")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    cfg = load_config()
    people = read_json(PEOPLE, {})
    rows = read_csv(MANIFEST)
    validate_manifest(rows, people, cfg)
    if read_json(DATA / "recording_settings.json") != {"camera": cfg["camera"], "experiment": cfg["experiment"]}:
        raise RuntimeError("Konfigurasi evaluasi berbeda dari konfigurasi rekaman")
    with np.load(MODEL, allow_pickle=False) as gallery:
        embeddings, labels = gallery["embeddings"], gallery["labels"]
        if json.loads(str(gallery["model_config"])) != cfg["model"] or json.loads(str(gallery["participants"])) != people:
            raise RuntimeError("Konfigurasi/pendaftaran berubah, bangun embedding ulang")
    if set(labels.tolist()) != {p["name"] for p in people.values()} or embeddings.shape != (len(labels), 512) or not np.isfinite(embeddings).all():
        raise RuntimeError("Galeri embedding tidak valid")
    # Warm-up on enrollment data only, never on a test clip.
    import cv2
    from common import DATABASE
    from vision import detect, identify
    warm = cv2.imread(str(next((DATABASE / people[KNOWN[0]]["name"]).glob("*.png"))))
    if warm is None:
        raise RuntimeError("Gambar warm-up gagal dibaca")
    detect(warm, cfg)
    identify(warm, cfg, embeddings, labels)
    out = ROOT / "results" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out.mkdir(parents=True)
    save_json(out / "run.json", {"config": {**cfg, "mqtt": {k:v for k,v in cfg["mqtt"].items() if k != "password"}}, "gallery_sha256": sha256(MODEL), "manifest_sha256": sha256(MANIFEST), "versions": {p: version(p) for p in ("deepface", "numpy", "tensorflow", "opencv-python", "paho-mqtt")}, "expected_trials": len(rows), "complete": False, "timing": "cumulative decode+inference wall time; video timestamps separately"})
    random.Random(cfg["experiment"]["seed"]).shuffle(rows)
    results = []
    if args.no_esp32:
        module = nullcontext(None)
    else:
        from mqtt_rtt import Indicator
        module = Indicator(cfg)
    with module as indicator:
        if indicator:
            _, status, _ = indicator.send("idle")
            if status != "ack":
                raise RuntimeError("ESP32 tidak memberikan ACK awal. Periksa firmware/topik.")
        for i, row in enumerate(rows, 1):
            obs = infer_trial(row, cfg, embeddings, labels, args.show)
            decisions = first_decisions(obs)
            # Replay final decisions to hardware after inference, one event per
            # trial/rule. Never block or influence the face decision timing.
            order = list(decisions)
            random.Random(f"{cfg['experiment']['seed']}-{row['trial_id']}").shuffle(order)
            for rule in order:
                d = decisions[rule]
                event, status, rtt = "", "disabled", None
                if indicator and d is not None:
                    indicator.send("idle")  # not included in RTT sample
                    state = "unknown" if d.label == UNKNOWN else "recognized"
                    event, status, rtt = indicator.send(state)
                elif indicator:
                    indicator.send("idle")
                    status = "no_decision"
                results.append({**{k:row[k] for k in ("trial_id", "participant_id", "group", "condition", "repetition", "expected_label")}, "rule_frames": rule,
                                "predicted_label": d.label if d else "", "outcome": outcome(row["expected_label"], d), "decision_frame": d.frame_index+1 if d else "", "decision_time_s": f"{d.elapsed_s:.6f}" if d else "", "video_confirmation_s": f"{d.video_s:.6f}" if d else "", "mqtt_event_id": event, "mqtt_status": status, "rtt_ms": f"{rtt:.3f}" if rtt is not None else ""})
            write_csv(out / "decisions.csv", FIELDS, results)
            print(f"[{i}/{len(rows)}] {row['trial_id']} | " + " | ".join(f"{n}: {outcome(row['expected_label'], decisions[n])}" for n in sorted(decisions)))
        if indicator:
            indicator.send("idle")
    meta = read_json(out / "run.json")
    meta["complete"] = True
    save_json(out / "run.json", meta)
    print(f"[OK] {len(results)} keputusan: {out}")


if __name__ == "__main__":
    main()
