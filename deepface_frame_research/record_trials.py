"""Record six independent test clips per participant; no detection gating."""
import argparse
import random
import time

from common import (ROOT, DATA, VIDEOS, PEOPLE, MANIFEST, MANIFEST_FIELDS, KNOWN, UNREGISTERED, CONDITIONS,
                    load_config, read_json, save_json, read_csv, write_csv, sha256, open_camera, panel)
from decision import UNKNOWN


def cue(condition, elapsed, duration):
    phase = min(2, int(3 * elapsed / duration))
    if condition == "rotation":
        return ("Tahan sedikit menoleh kiri", "Menoleh kanan perlahan", "Tahan sedikit menoleh kanan")[phase]
    if condition == "expression":
        return ("Senyum alami", "Kembali netral", "Senyum alami")[phase]
    return "Hadap depan - ekspresi netral"


def record_clip(pid, condition, trial, cfg):
    import cv2
    fps = int(cfg["experiment"]["fps"])
    target = round(fps * float(cfg["experiment"]["duration_s"]))
    if fps <= 0 or target < 5:
        raise ValueError("FPS/durasi tidak valid")
    path = VIDEOS / pid / f"{trial}.avi"
    stamp_path = path.with_suffix(".csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or stamp_path.exists():
        raise RuntimeError(f"File uji sudah ada: {path}. Periksa sebelum mengulang.")
    cap = open_camera(cfg)
    writer = None
    stamps = []
    finished = False
    try:
        ready_start = time.perf_counter()
        countdown = 5.0
        while True:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Frame kamera gagal dibaca")
            shown = frame.copy()
            remaining = max(0, countdown - (time.perf_counter() - ready_start))
            panel(shown, [f"BERSIAP | {trial}", f"Posisi awal: {cue(condition, 0, target/fps)}", f"Mulai otomatis dalam {remaining:.1f} s | Q: batal"])
            cv2.imshow("Rekam video uji", shown)
            key = cv2.waitKey(1) & 0xff
            if key in (ord("q"), ord("Q")):
                return None
            if remaining <= 0:
                break
        h, w = frame.shape[:2]
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
        if not writer.isOpened():
            raise RuntimeError("VideoWriter MJPG gagal dibuka")
        start = time.perf_counter()
        for i in range(target):
            due = start + i / fps
            while True:
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("Frame kamera gagal dibaca saat merekam")
                now = time.perf_counter()
                if now >= due:
                    break
                if cv2.waitKey(1) & 0xff in (ord("q"), ord("Q")):
                    return None
            if now - due > 1 / fps:
                raise RuntimeError("Kamera terlalu lambat untuk FPS uji. Turunkan FPS sebelum seluruh eksperimen.")
            if frame.shape[:2] != (h, w):
                raise RuntimeError("Resolusi kamera berubah")
            writer.write(frame)  # raw, no overlay; no recognition or detection selection
            stamps.append({"frame_index": i, "capture_s": f"{now-start:.6f}"})
            shown = frame.copy()
            panel(shown, [f"REC | {trial} | {i+1}/{target}", f"GERAKAN: {cue(condition, i/fps, target/fps)}", f"Sisa {max(0,(target-i-1)/fps):.1f} s | Q: batal"], (0,0,230))
            cv2.rectangle(shown, (12,h-18), (w-12,h-8), (60,60,60), -1)
            cv2.rectangle(shown, (12,h-18), (12+int((w-24)*(i+1)/target),h-8), (0,190,0), -1)
            cv2.imshow("Rekam video uji", shown)
            if cv2.waitKey(1) & 0xff in (ord("q"), ord("Q")):
                return None
        finished = True
    finally:
        if writer is not None:
            writer.release()
        cap.release()
        cv2.destroyAllWindows()
        if not finished and path.exists():
            path.unlink()  # remove incomplete video created by this attempt only
    write_csv(stamp_path, ["frame_index", "capture_s"], stamps)
    return path, stamp_path, len(stamps)


def record_participant(pid, cfg):
    people = read_json(PEOPLE, {})
    known = pid in KNOWN
    if known and pid not in people:
        raise RuntimeError("Peserta dikenal belum didaftarkan")
    expected = people[pid]["name"] if known else UNKNOWN
    settings_path = DATA / "recording_settings.json"
    settings = {"camera": cfg["camera"], "experiment": cfg["experiment"]}
    previous = read_json(settings_path)
    if previous is not None and previous != settings:
        raise RuntimeError("Konfigurasi perekaman berubah. Gunakan konfigurasi awal agar pengujian konsisten.")
    save_json(settings_path, settings)
    repetitions = int(cfg["experiment"]["repetitions"])
    if repetitions < 1:
        raise ValueError("Repetitions harus positif")
    plan = [(condition, rep) for condition in CONDITIONS for rep in range(1, repetitions+1)]
    random.Random(f"{cfg['experiment']['seed']}-{pid}").shuffle(plan)
    rows = read_csv(MANIFEST)
    completed = {r["trial_id"] for r in rows}
    for condition, rep in plan:
        trial = f"{pid}_{condition}_{rep:02d}"
        if trial in completed:
            continue
        print(f"[UJI] {trial}: {CONDITIONS[condition]}")
        result = record_clip(pid, condition, trial, cfg)
        if result is None:
            print("Dihentikan. Jalankan ulang untuk melanjutkan.")
            return
        path, timestamps, n = result
        rows.append(dict(trial_id=trial, participant_id=pid, group="known" if known else "unknown", expected_label=expected,
                         condition=condition, repetition=rep, video=path.relative_to(ROOT).as_posix(), timestamps=timestamps.relative_to(ROOT).as_posix(), frames=n, video_sha256=sha256(path)))
        write_csv(MANIFEST, MANIFEST_FIELDS, rows)
        print(f"[OK] {trial}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", choices=KNOWN+UNREGISTERED, required=True)
    args = parser.parse_args()
    record_participant(args.id, load_config())
