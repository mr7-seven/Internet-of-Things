"""Enroll 5 known participants, then automatically offer independent test recording."""
import argparse
import time
from pathlib import Path

from common import DATABASE, PEOPLE, KNOWN, POSES, load_config, read_json, save_json, open_camera, panel, box


def collect(pid, name, cfg):
    import cv2
    from vision import detect, crop_bgr, valid_size

    # Store only enrollment crops; test videos are never used here.
    output = DATABASE / name
    if output.exists() and any(output.iterdir()):
        raise RuntimeError(f"Dataset {output} sudah ada. Pindahkan secara manual bila ingin mengulang.")
    output.mkdir(parents=True, exist_ok=True)
    per_pose = int(cfg["enrollment"]["images_per_pose"])
    target = len(POSES) * per_pose
    saved, last = 0, 0.0
    cap = open_camera(cfg)
    last = time.monotonic() + 3.0
    try:
        while saved < target:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Frame kamera gagal dibaca")
            stage = saved // per_pose
            faces = detect(frame, cfg)
            info = "Pastikan hanya satu wajah di kamera"
            color = (0, 200, 255)
            if len(faces) == 1 and valid_size(faces[0], cfg):
                crop = crop_bgr(faces[0])
                sharp = cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
                valid = sharp >= cfg["enrollment"]["blur_threshold"]
                box(frame, faces[0], name if valid else "Blur", valid)
                color = (0, 190, 0) if valid else (0, 0, 230)
                remaining = last + cfg["enrollment"]["interval_s"] - time.monotonic()
                info = (f"Bersiap {remaining:.1f} s" if remaining > 0.5 else "Tahan posisi") if valid else "Gambar blur, tahan posisi"
                if valid and time.monotonic() - last >= cfg["enrollment"]["interval_s"]:
                    path = output / f"{pid}_{saved+1:03d}.png"
                    if not cv2.imwrite(str(path), crop):
                        raise IOError(f"Gagal menyimpan {path}")
                    saved += 1
                    last = time.monotonic()
                    if saved % per_pose == 0 and saved != target:
                        # Give participant time to change pose before next stage.
                        last += 1.5
            panel(frame, [f"PENDAFTARAN {pid} | {name}", f"Posisi: {POSES[stage]}", f"{info} | {saved}/{target} | Q: keluar"], color)
            cv2.imshow("Dataset wajah", frame)
            if cv2.waitKey(1) & 0xff in (ord("q"), ord("Q")):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
    if saved != target:
        raise RuntimeError(f"Dataset belum lengkap ({saved}/{target}). Pindahkan folder parsial sebelum mencoba lagi.")
    return saved


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", choices=KNOWN, required=True)
    parser.add_argument("--name", required=True, help="Nama unik pengguna atau pseudonim")
    parser.add_argument("--no-video", action="store_true")
    args = parser.parse_args()
    name = args.name.strip()
    if not name or name.upper() == "UNKNOWN" or name in (".", "..") or any(c in name for c in '<>:"/\\|?*') or name.endswith(".") or Path(name).name != name:
        parser.error("Nama folder tidak valid; gunakan nama unik sederhana.")
    cfg = load_config()
    people = read_json(PEOPLE, {})
    if args.id in people or name.casefold() in {str(p["name"]).casefold() for p in people.values()}:
        parser.error("ID atau nama sudah terdaftar.")
    count = collect(args.id, name, cfg)
    people[args.id] = {"name": name, "images": count}
    save_json(PEOPLE, people)
    print(f"[OK] {name}: {count} gambar referensi.")
    if not args.no_video:
        from record_trials import record_participant
        print("Sesi dataset selesai. Video UJI baru dimulai otomatis setelah hitung mundur; reposisi wajah.")
        record_participant(args.id, cfg)


if __name__ == "__main__":
    main()
